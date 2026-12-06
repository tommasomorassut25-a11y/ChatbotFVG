# Test dell'interfaccia di prova da terminale (cli.main) con input, output e rispondi finti.
from app.agent.cli import main


def risposta(content="Ciao!", sources=None, tool_calls=None, error=None, riassunto=None, messaggi_riassunti=0):
    # Ritorno di rispondi() nel formato del contratto
    return {"content": content, "sources": sources or [], "tool_calls": tool_calls or [], "error": error,
            "riassunto": riassunto, "messaggi_riassunti": messaggi_riassunti}


class RispondiFinto:
    # rispondi_fn finto: registra le chiamate e restituisce le risposte preparate
    def __init__(self, risposte):
        self.risposte = list(risposte)
        self.chiamate = []

    def __call__(self, messaggi, riassunto=None, messaggi_riassunti=0):
        self.chiamate.append({"messaggi": [dict(m) for m in messaggi], "riassunto": riassunto,
                              "messaggi_riassunti": messaggi_riassunti})
        return self.risposte.pop(0)


def esegui(righe, rispondi_fn):
    # Esegue la CLI con le righe di input date e restituisce tutto l'output come testo
    ingresso, uscita = iter(righe), []
    main(input_fn=lambda prompt="": (uscita.append(prompt), next(ingresso))[1],
         output_fn=lambda *a: uscita.append(" ".join(str(x) for x in a)), rispondi_fn=rispondi_fn)
    return "\n".join(uscita)


def test_risposta_stampata():
    # Domanda e "esci": prompt, indicatore di attesa e risposta dell'assistente
    testo = esegui(["ciao", "esci"], RispondiFinto([risposta("Ciao! Come posso aiutarti?")]))
    assert "Tu: " in testo
    assert "(sto pensando...)" in testo
    assert "Assistente: Ciao! Come posso aiutarti?" in testo


def test_fonti_e_strumenti():
    # Fonti e strumenti usati stampati sotto la risposta
    r = risposta("Il Tempietto.",
                 sources=[{"documento": "Cividale del Friuli", "sezione": "Cosa vedere",
                           "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli"}],
                 tool_calls=[{"nome": "cerca_luoghi", "argomenti": {}, "esito": "ok", "durata_ms": 12}])
    testo = esegui(["cosa vedere a Cividale?", "esci"], RispondiFinto([r]))
    assert "- Cividale del Friuli, Cosa vedere: https://it.wikivoyage.org/wiki/Cividale_del_Friuli" in testo
    assert "- cerca_luoghi → ok (12 ms)" in testo


def test_errore_e_ciclo_continua():
    # Errore: messaggio stampato, poi il ciclo continua al prompt successivo
    rispondi_fn = RispondiFinto([risposta("LM Studio non raggiungibile.", error="LM Studio non raggiungibile."),
                                 risposta("Ora funziona.")])
    testo = esegui(["ciao", "riprovo", "esci"], rispondi_fn)
    assert "LM Studio non raggiungibile." in testo
    assert "Assistente: Ora funziona." in testo
    assert len(rispondi_fn.chiamate) == 2


def test_cronologia_e_riassunto_in_memoria():
    # La seconda chiamata riceve user, assistant, user e il riassunto restituito dalla prima
    rispondi_fn = RispondiFinto([risposta("A Udine pioggia.", riassunto="Meteo Udine: pioggia", messaggi_riassunti=0),
                                 risposta("Domani sole.")])
    esegui(["meteo a Udine?", "e domani?", "esci"], rispondi_fn)
    seconda = rispondi_fn.chiamate[1]
    assert [m["role"] for m in seconda["messaggi"]] == ["user", "assistant", "user"]
    assert seconda["messaggi"][1]["content"] == "A Udine pioggia."
    assert seconda["riassunto"] == "Meteo Udine: pioggia"


def test_errore_non_entra_nella_cronologia():
    # Un turno in errore non lascia la domanda senza risposta nella cronologia
    rispondi_fn = RispondiFinto([risposta("Errore.", error="Errore."), risposta("Ok.")])
    esegui(["prima", "seconda", "esci"], rispondi_fn)
    assert [m["content"] for m in rispondi_fn.chiamate[1]["messaggi"]] == ["seconda"]


def test_riga_vuota_ignorata_e_fine_input():
    # Riga vuota ignorata; fine dell'input (Ctrl+Z / Ctrl+D) chiude senza errori
    rispondi_fn = RispondiFinto([])
    ingresso = iter([""])

    def input_fn(prompt=""):
        try:
            return next(ingresso)
        except StopIteration:
            raise EOFError
    main(input_fn=input_fn, output_fn=lambda *a: None, rispondi_fn=rispondi_fn)
    assert rispondi_fn.chiamate == []


def test_mostra_server_mcp(monkeypatch):
    # All'avvio la CLI mostra il server MCP usato
    monkeypatch.setenv("MCP_SERVER_URL", "http://localhost:8001/mcp")
    testo = esegui(["esci"], RispondiFinto([]))
    assert "Server MCP: http://localhost:8001/mcp" in testo


def test_avviso_server_mcp_di_docker(monkeypatch):
    # Indirizzo del compose (mcp_server) usato in locale: avviso con il valore da usare
    monkeypatch.setenv("MCP_SERVER_URL", "http://mcp_server:8001/mcp")
    testo = esegui(["esci"], RispondiFinto([]))
    assert "$env:MCP_SERVER_URL" in testo and "http://localhost:8001/mcp" in testo
