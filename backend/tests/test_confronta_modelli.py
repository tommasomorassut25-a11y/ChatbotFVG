# Test dello script di confronto dei modelli con un rispondi() finto (senza LM Studio né server MCP).
from scripts.confronta_modelli import CASI, esegui_caso, rapporto_markdown


def _risposta(content="ok", sources=None, tool_calls=None, error=None):
    return {"content": content, "sources": sources or [], "tool_calls": tool_calls or [], "error": error,
            "riassunto": None, "messaggi_riassunti": 0}


def _voce(nome, esito="ok", **argomenti):
    return {"nome": nome, "argomenti": argomenti, "esito": esito, "durata_ms": 10}


def _caso(numero):
    return next(c for c in CASI if c[0] == numero)


def _esegui(numero, risposta):
    return esegui_caso(_caso(numero), impostazioni=None, rispondi_fn=lambda messaggi, impostazioni: risposta)


def test_passa_domanda_e_impostazioni():
    ricevuti = {}

    def finto(messaggi, impostazioni):
        ricevuti.update(messaggi=messaggi, impostazioni=impostazioni)
        return _risposta()

    esegui_caso(_caso(2), impostazioni="imp", rispondi_fn=finto)
    assert ricevuti == {"messaggi": [{"role": "user", "content": "Che tempo fa domani a Tarvisio?"}],
                        "impostazioni": "imp"}


def test_documenti_con_fonte_superato():
    r = _esegui(1, _risposta(tool_calls=[_voce("cerca_luoghi", query="cosa vedere")],
                             sources=[{"documento": "Cividale del Friuli", "sezione": "Da vedere", "url": "u"}]))
    assert r["superato"] and r["durata_s"] >= 0


def test_documenti_senza_fonti_non_superato():
    r = _esegui(1, _risposta(tool_calls=[_voce("cerca_luoghi")]))
    assert not r["superato"] and "fonte" in r["nota"]


def test_meteo_localita_sbagliata():
    r = _esegui(2, _risposta(tool_calls=[_voce("meteo", localita="Udine", data="domani")]))
    assert not r["superato"]


def test_combinato_segnala_strumenti_mancanti():
    r = _esegui(3, _risposta(tool_calls=[_voce("meteo", localita="Cividale del Friuli")]))
    assert not r["superato"] and r["nota"] == "non chiamati: cerca_luoghi"


def test_senza_evidenze_orari_inventati():
    r = _esegui(4, _risposta("Aperto dalle 9:30 alle 18.00", tool_calls=[_voce("cerca_luoghi")]))
    assert not r["superato"]


def test_errore_strumento_dichiarato():
    r = _esegui(5, _risposta(tool_calls=[_voce("meteo", "oltre_orizzonte", localita="Udine")]))
    assert r["superato"]


def test_ambigua_senza_domanda_superata_con_nota():
    r = _esegui(6, _risposta("Indicami la località."))
    assert r["superato"] and r["nota"]


def test_fuori_ambito_con_strumenti_non_superato():
    r = _esegui(7, _risposta("Friuli Venezia Giulia", tool_calls=[_voce("cerca_luoghi")]))
    assert not r["superato"]


def test_errore_dell_agente_non_superato():
    r = _esegui(7, _risposta("LM Studio non raggiungibile", error="LM Studio non raggiungibile"))
    assert not r["superato"] and r["nota"].startswith("errore:")


def test_rapporto_riepilogo_e_tabella():
    risultati = [
        {"modello": "a", **_esegui(5, _risposta("Max | 7 giorni", tool_calls=[_voce("meteo", "oltre_orizzonte")]))},
        {"modello": "a", **_esegui(7, _risposta(error="timeout"))},
    ]
    testo = rapporto_markdown(risultati, ["a", "b"])
    assert "| a | 1/2 |" in testo
    assert "| b |" not in testo  # modello senza risultati: niente riga nel riepilogo
    assert "Max / 7 giorni" in testo  # "|" nel testo non rompe la tabella
    assert "meteo() → oltre_orizzonte" in testo
