# Test della costruzione dell'uscita: risultati degli strumenti, esiti, voci tool_calls e fonti.
import json

import pytest

from app.agent.uscita import (analizza_risultato, citazioni_non_valide, dati_non_trovati, esito,
                               fatti_critici_non_citati, raccogli_fonti, voce_tool_call)

DATI = {"km": 62.6, "errore": None, "messaggio": None}


@pytest.mark.parametrize("contenuto", [
    json.dumps(DATI),  # stringa JSON
    [{"type": "text", "text": json.dumps(DATI)}],  # blocchi di langchain-mcp-adapters
    [{"type": "text", "text": json.dumps(DATI), "id": "lc_1"}],  # blocchi con campi in più
    DATI,  # dict già pronto
])
def test_formati_equivalenti(contenuto):
    # Tutti i formati del risultato danno lo stesso dict
    assert analizza_risultato(contenuto) == DATI


@pytest.mark.parametrize("contenuto", ["boom", "[1, 2]", [], None])
def test_non_valido(contenuto):
    # Testo non JSON o JSON che non è un oggetto: risposta_non_valida, senza eccezioni
    r = analizza_risultato(contenuto)
    assert r["errore"] == "risposta_non_valida"
    assert "messaggio" in r


def test_esito():
    # "ok" senza errore, altrimenti il codice
    assert esito({"errore": None}) == "ok"
    assert esito({}) == "ok"
    assert esito({"errore": "fuori_regione"}) == "fuori_regione"


def test_voce_tool_call():
    # Voce di tool_calls: i quattro campi del README più id, orario e dettaglio (vuoti se non forniti)
    v = voce_tool_call("meteo", {"localita": "Udine"}, {"errore": "data_passata"}, 12)
    assert v == {"id": None, "nome": "meteo", "argomenti": {"localita": "Udine"}, "esito": "data_passata",
                 "durata_ms": 12, "eseguita_il": None, "dettaglio": None}


def test_voce_tool_call_con_id_orario_e_dettaglio():
    # Il dettaglio riprende i campi di riepilogo del risultato di cerca_luoghi e se è servito un affinamento
    risultato = {"risultati": [], "errore": None, "messaggio": "k ridotto", "chiamata_id": "abc",
                 "n_risultati": 3, "punteggio_massimo": 0.8, "k_richiesto": 12, "k_usato": 10,
                 "affinamento": {"necessario": True, "motivo": "senza_sezione", "filtri_proposti": []}}
    v = voce_tool_call("cerca_luoghi", {"query": "q"}, risultato, 40, "call_1", "2026-12-01T10:00:01Z")
    assert (v["id"], v["eseguita_il"], v["esito"]) == ("call_1", "2026-12-01T10:00:01Z", "ok")
    assert v["dettaglio"] == {"chiamata_id": "abc", "n_risultati": 3, "punteggio_massimo": 0.8,
                              "k_richiesto": 12, "k_usato": 10, "affinamento_necessario": True}


def _passaggio(localita, sezione):
    # Passaggio di cerca_luoghi nel formato del README
    return {"testo": "t", "localita": localita, "sezione": sezione,
            "url": "https://it.wikivoyage.org/wiki/" + localita.replace(" ", "_"), "punteggio": 0.5}


def test_raccogli_fonti_uniche():
    # Passaggio duplicato tra due ricerche: fonti uniche, nell'ordine di prima apparizione
    r1 = {"risultati": [_passaggio("Grado", "Cosa vedere"), _passaggio("Grado", "Dove mangiare")], "errore": None}
    r2 = {"risultati": [_passaggio("Grado", "Cosa vedere")], "errore": None}
    fonti = raccogli_fonti([r1, r2])
    assert fonti == [
        {"documento": "Grado", "sezione": "Cosa vedere", "url": "https://it.wikivoyage.org/wiki/Grado"},
        {"documento": "Grado", "sezione": "Dove mangiare", "url": "https://it.wikivoyage.org/wiki/Grado"},
    ]


def test_fonti_solo_citate_nella_risposta():
    # Lacuna 5a: con il testo della risposta restano solo le fonti la cui etichetta "Località, Sezione" vi compare
    # (confronto senza maiuscole, accenti e punteggiatura)
    r = {"risultati": [_passaggio("Grado", "Cosa vedere"), _passaggio("Grado", "Dove mangiare"),
                       _passaggio("Cividale del Friuli", "Cosa vedere")], "errore": None}
    risposta = "La Basilica di Sant'Eufemia (grado – cosa vedere) e il Tempietto (Cividale del Friuli, Cosa vedere)."
    assert [(f["documento"], f["sezione"]) for f in raccogli_fonti([r], risposta)] == [
        ("Grado", "Cosa vedere"), ("Cividale del Friuli", "Cosa vedere")]
    assert raccogli_fonti([r], "Non ho trovato informazioni.") == []


def test_fonti_escluse_se_il_risultato_era_da_affinare():
    # Lacuna 5b: i passaggi di una ricerca con affinamento.necessario non danno fonti
    da_affinare = {"risultati": [_passaggio("Grado", "Cosa vedere")], "errore": None,
                   "affinamento": {"necessario": True, "motivo": "senza_sezione", "filtri_proposti": []}}
    accettato = {"risultati": [_passaggio("Grado", "Dove mangiare")], "errore": None,
                 "affinamento": {"necessario": False, "motivo": None, "filtri_proposti": []}}
    assert [f["sezione"] for f in raccogli_fonti([da_affinare, accettato])] == ["Dove mangiare"]


def test_citazioni_non_valide_segnala_solo_quelle_non_recuperate():
    # Lacuna 6a: ogni "Località, Sezione" citata deve esistere tra i passaggi restituiti
    r = {"risultati": [_passaggio("Aquileia", "Cosa vedere"), _passaggio("San Daniele del Friuli", "Dove mangiare")],
         "errore": None}
    risposta = ("La basilica (Aquileia, Cosa vedere); il prosciutto (San Daniele del Friuli, Dove mangiare); "
                "il pesce (Grado, Dove mangiare). Fonte: Trieste, Come arrivare.")
    assert citazioni_non_valide(risposta, [r]) == ["Grado, Dove mangiare", "Trieste, Come arrivare"]
    assert citazioni_non_valide("Ecco, cosa vedere: niente.", [r]) == []  # prosa, non citazione
    assert citazioni_non_valide("(Aquileia, Cosa vedere)", []) == ["Aquileia, Cosa vedere"]


def _con_testo(testo, localita="Aquileia", sezione="Cosa vedere", url=None):
    p = _passaggio(localita, sezione)
    p["testo"] = testo
    if url:
        p["url"] = url
    return {"risultati": [p], "errore": None}


def test_dati_puntuali_orari():
    # Opzione 1: orari della risposta (frasi con citazione) cercati nel testo dei passaggi, formati equivalenti
    r = _con_testo("La basilica è aperta tutti i giorni, orario 9-18.")
    assert dati_non_trovati("Aperta dalle 9:00 alle 18.00 (Aquileia, Cosa vedere).", [r]) == []
    assert dati_non_trovati("Aperta dalle 9 alle 19 (Aquileia, Cosa vedere).", [r]) == ["19"]


def test_dati_puntuali_prezzi_telefoni_anni_url():
    r = _con_testo("Ingresso € 5,00. Tel. 0431 91491. Consacrata nel 1031. Sito: https://www.basilicadiaquileia.it.")
    giusta = ("Il biglietto costa 5 euro, telefono +39 043191491, la chiesa è del 1031, "
              "vedi https://www.basilicadiaquileia.it (Aquileia, Cosa vedere).")
    assert dati_non_trovati(giusta, [r]) == []
    sbagliata = ("Il biglietto costa 8 €, telefono 0431 12345, la chiesa è del 1300, "
                 "vedi https://www.esempio.it (Aquileia, Cosa vedere).")
    assert dati_non_trovati(sbagliata, [r]) == ["8 €", "0431 12345", "1300", "https://www.esempio.it"]


def test_prezzo_confrontato_solo_con_prezzi():
    # Un "8" che nel passaggio non è un prezzo (8 km) non rende valido "8 €"
    r = _con_testo("Il parcheggio dista 8 km. Ingresso € 5.")
    assert dati_non_trovati("Ingresso 8 € (Aquileia, Cosa vedere).", [r]) == ["8 €"]


def test_dati_puntuali_solo_nelle_frasi_con_citazione():
    # Le frasi senza citazione (es. temperature del meteo) non si controllano
    r = _con_testo("Orario 9-18.")
    risposta = "Domani a Udine 18 gradi e minima 7. La basilica apre alle 9 (Aquileia, Cosa vedere)."
    assert dati_non_trovati(risposta, [r]) == []
    assert dati_non_trovati("Apre alle 10 (Aquileia, Cosa vedere).", []) == ["10"]


ORARIO_AQUILEIA = _con_testo("Da metà marzo a fine mese aperto tutti i giorni tranne il martedì ore 9-18. "
                             "Ingresso € 5,00.")


def test_fatti_critici_citati_testualmente_sono_validi():
    # Opzione B: orari, giorni, aperto/chiuso e prezzi riportati tra virgolette, identici al passaggio
    risposta = ("Orari: «aperto tutti i giorni tranne il martedì ore 9-18», ingresso «€ 5,00» "
                "(Aquileia, Cosa vedere).")
    assert fatti_critici_non_citati(risposta, [ORARIO_AQUILEIA]) == []


def test_fatti_critici_parafrasati_sono_segnalati():
    risposta = "La basilica è aperta il martedì dalle 9, ingresso 5 euro (Aquileia, Cosa vedere)."
    assert fatti_critici_non_citati(risposta, [ORARIO_AQUILEIA]) == [
        "aperta (fuori citazione)", "martedì (fuori citazione)", "9 (fuori citazione)",
        "5 euro (fuori citazione)"]


def test_citazione_testuale_assente_dai_passaggi_e_segnalata():
    risposta = "Orari: «aperto anche il martedì» (Aquileia, Cosa vedere)."
    assert fatti_critici_non_citati(risposta, [ORARIO_AQUILEIA]) == ["«aperto anche il martedì» (non trovata nei passaggi)"]


def test_fatti_critici_solo_nelle_frasi_con_citazione():
    # Frasi senza citazione (es. meteo di domani, sabato) non si controllano
    assert fatti_critici_non_citati("Sabato a Udine sarà sereno, minima 7 gradi.", [ORARIO_AQUILEIA]) == []


def test_raccogli_fonti_ignora_errori():
    # Risultati con errore o malformati non danno fonti
    con_errore = {"risultati": [_passaggio("Grado", "Cosa vedere")], "errore": "nessun_risultato"}
    malformato = {"risultati": "niente", "errore": None}
    assert raccogli_fonti([con_errore, malformato, {"errore": None}]) == []


def test_sezioni_corpus_uguali_a_quelle_del_server():
    # INTEGRAZIONE-RAG[gg-4]: SEZIONI_CORPUS deve restare uguale a SEZIONI di mcp_server/mcp_server/ricerca_qdrant.py
    import ast
    from pathlib import Path

    from app.agent.uscita import SEZIONI_CORPUS

    percorso = Path(__file__).resolve().parents[3] / "mcp_server" / "mcp_server" / "ricerca_qdrant.py"
    if not percorso.exists():
        pytest.skip("mcp_server/ non presente (es. immagine Docker del backend)")
    albero = ast.parse(percorso.read_text(encoding="utf-8"))
    valori = [nodo.value for nodo in albero.body
              if isinstance(nodo, ast.AnnAssign) and getattr(nodo.target, "id", None) == "SEZIONI"]
    assert len(valori) == 1, "SEZIONI non trovata in ricerca_qdrant.py"
    assert SEZIONI_CORPUS == ast.literal_eval(valori[0])