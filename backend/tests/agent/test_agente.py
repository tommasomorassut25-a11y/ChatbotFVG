# Test della funzione d'ingresso rispondi(): formato del ritorno, cronologia, errori di LM Studio e MCP.
import asyncio
import dataclasses
import time

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agent.agente import rispondi
from app.agent.config import carica_impostazioni
from app.agent.graph import TESTO_SERVIZI_NON_DISPONIBILI, DecisioneRouter
from tests.agent.conftest import ModelloFinto

IMPOSTAZIONI = carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "0", "RIASSUNTO_ATTIVO": "0"})
CHIAVI = {"content", "sources", "tool_calls", "error", "riassunto", "messaggi_riassunti", "citazioni_non_valide",
          "dati_non_trovati", "fatti_critici_non_citati", "filtri_proposti"}


class Fabbrica:
    # llm_factory finta: il modello principale risponde con `risposte`, il router dice sempre "luoghi"
    def __init__(self, risposte):
        self.principale = ModelloFinto(risposte)
        self.router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="luoghi")] * 5)

    def __call__(self, impostazioni, temperatura=None, max_tokens=8192, http_async_client=None):
        # temperatura 0 = router o revisore; altrimenti modello principale (o riassunto)
        return self.router if temperatura == 0 else self.principale


def caricatore(strumenti):
    # caricatore_strumenti finto e asincrono che restituisce `strumenti`
    async def _carica(url):
        return strumenti
    return _carica


def chiama(messaggi, fabbrica, strumenti, impostazioni=IMPOSTAZIONI, **kw):
    # rispondi() con impostazioni, fabbrica e caricatore finti
    return rispondi(messaggi, impostazioni=impostazioni, llm_factory=fabbrica,
                    caricatore_strumenti=caricatore(strumenti), **kw)


def test_rispondi_formato(strumenti_finti):
    # Ritorno completo: content, fonti da cerca_luoghi, strumenti con durata, nessun errore
    fabbrica = Fabbrica([AIMessage("", tool_calls=[{"name": "cerca_luoghi", "args": {"query": "cosa vedere"},
                                                    "id": "c1"}]),
                         AIMessage("Il Tempietto Longobardo (Cividale del Friuli, Cosa vedere).")])
    r = chiama([{"role": "user", "content": "Cosa vedere a Cividale?"}], fabbrica, strumenti_finti.lista)
    assert set(r) == CHIAVI
    assert r["content"] == "Il Tempietto Longobardo (Cividale del Friuli, Cosa vedere)."
    assert r["sources"] == [{"documento": "Cividale del Friuli", "sezione": "Cosa vedere",
                             "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli"}]
    assert r["tool_calls"][0]["nome"] == "cerca_luoghi" and r["tool_calls"][0]["durata_ms"] >= 0
    assert r["error"] is None
    assert (r["riassunto"], r["messaggi_riassunti"]) == (None, 0)
    assert r["citazioni_non_valide"] == [] and r["dati_non_trovati"] == [] and r["fatti_critici_non_citati"] == []


def test_rispondi_segnala_citazioni_inventate_e_toglie_fonti_non_citate(strumenti_finti):
    # Lacune 5a e 6a: fonti solo se citate; citazioni senza passaggio restituito nel campo diagnostico
    fabbrica = Fabbrica([AIMessage("", tool_calls=[{"name": "cerca_luoghi", "args": {"query": "cosa vedere"},
                                                    "id": "c1"}]),
                         AIMessage("Il castello (Gorizia, Cosa vedere).")])
    r = chiama([{"role": "user", "content": "Cosa vedere a Gorizia?"}], fabbrica, strumenti_finti.lista)
    assert r["sources"] == []
    assert r["citazioni_non_valide"] == ["Gorizia, Cosa vedere"]


def test_messaggi_riassunti_scartati(strumenti_finti):
    # Riassunto ricevuto: i primi messaggi_riassunti vengono scartati, il riassunto va nel system prompt
    fabbrica = Fabbrica([AIMessage("Ok.")])
    messaggi = [{"role": "user", "content": "vecchia domanda"}, {"role": "assistant", "content": "vecchia risposta"},
                {"role": "user", "content": "nuova domanda"}]
    r = chiama(messaggi, fabbrica, strumenti_finti.lista, riassunto="x", messaggi_riassunti=2)
    ricevuti = fabbrica.principale.chiamate[0]
    assert isinstance(ricevuti[0], SystemMessage) and "x" in ricevuti[0].content
    assert [m.content for m in ricevuti[1:]] == ["nuova domanda"]
    assert (r["riassunto"], r["messaggi_riassunti"]) == ("x", 2)


def test_lm_studio_spento(strumenti_finti):
    # LM Studio non raggiungibile: error leggibile, nessuna eccezione
    fabbrica = Fabbrica([openai.APIConnectionError(request=httpx.Request("POST", "http://x"))])
    r = chiama([{"role": "user", "content": "Ciao"}], fabbrica, strumenti_finti.lista)
    assert "LM Studio non raggiungibile" in r["error"]
    assert r["content"] == r["error"]
    assert set(r) == CHIAVI


def test_timeout(strumenti_finti):
    # Timeout del modello
    fabbrica = Fabbrica([openai.APITimeoutError(request=httpx.Request("POST", "http://x"))])
    r = chiama([{"role": "user", "content": "Ciao"}], fabbrica, strumenti_finti.lista)
    assert "Timeout del modello" in r["error"]


def test_http_400(strumenti_finti):
    # Richiesta rifiutata (es. contesto troppo lungo): indicazione sulla Context Length
    risposta = httpx.Response(400, request=httpx.Request("POST", "http://x"))
    fabbrica = Fabbrica([openai.BadRequestError("contesto troppo lungo", response=risposta, body=None)])
    r = chiama([{"role": "user", "content": "Ciao"}], fabbrica, strumenti_finti.lista)
    assert "Context Length" in r["error"]


def test_errore_interno(strumenti_finti):
    # Eccezione inattesa: messaggio generico con il tipo, nessuna eccezione
    r = chiama([{"role": "user", "content": "Ciao"}], Fabbrica([KeyError("boh")]), strumenti_finti.lista)
    assert r["error"].startswith("Errore interno dell'agente (KeyError)")


def test_configurazione_non_valida(strumenti_finti, monkeypatch):
    # Senza impostazioni passate e senza LLM_MODEL: error con il messaggio della configurazione
    monkeypatch.delenv("LLM_MODEL", raising=False)
    r = rispondi([{"role": "user", "content": "Ciao"}], llm_factory=Fabbrica([]),
                 caricatore_strumenti=caricatore(strumenti_finti.lista))
    assert "LLM_MODEL" in r["error"]


def test_mcp_non_disponibile():
    # Nessuno strumento caricato e domanda sui luoghi: testo fisso, modello mai chiamato, nessun errore
    fabbrica = Fabbrica([])
    r = chiama([{"role": "user", "content": "Cosa vedere a Cividale?"}], fabbrica, [])
    assert set(r) == CHIAVI
    assert (r["content"], r["tool_calls"], r["sources"], r["error"]) == (TESTO_SERVIZI_NON_DISPONIBILI, [], [], None)
    assert fabbrica.principale.chiamate == []


def test_mcp_non_disponibile_con_riassunto():
    # Cronologia lunga senza strumenti: il riassunto avviene prima del router e torna anche con il testo fisso
    imp = carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "0", "RIASSUNTO_ATTIVO": "1",
                               "SOGLIA_RIASSUNTO": "4", "MESSAGGI_RECENTI": "2"})
    fabbrica = Fabbrica([AIMessage("Viaggio a Grado sabato.")])  # unica chiamata: il riassunto
    messaggi = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(5)]
    r = rispondi(messaggi, impostazioni=imp, llm_factory=fabbrica, caricatore_strumenti=caricatore([]))
    assert r["content"] == TESTO_SERVIZI_NON_DISPONIBILI and r["error"] is None
    assert r["messaggi_riassunti"] > 0 and r["riassunto"] == "Viaggio a Grado sabato."


@pytest.mark.parametrize("messaggi", [
    [], [{"role": "assistant", "content": "x"}], [{"role": "system", "content": "x"}],
    [{"role": "user"}], "non una lista",
])
def test_messaggi_non_validi(messaggi, strumenti_finti):
    # Cronologia vuota, ultimo messaggio non dell'utente o formato errato: error, nessuna eccezione
    r = chiama(messaggi, Fabbrica([]), strumenti_finti.lista)
    assert r["error"].startswith("Cronologia non valida")
    assert set(r) == CHIAVI


def test_dentro_un_event_loop(strumenti_finti):
    # Chiamata da una async def (vincolo per Tommaso): error chiaro invece di un'eccezione
    async def _da_async():
        return chiama([{"role": "user", "content": "Ciao"}], Fabbrica([AIMessage("x")]), strumenti_finti.lista)
    r = asyncio.run(_da_async())
    assert "endpoint def" in r["error"]


@pytest.mark.parametrize("riassunto,coperti", [("x", None), ("x", "2"), ("x", -1), ("x", 2.5), (123, 2)])
def test_riassunto_in_ingresso_non_valido(riassunto, coperti, strumenti_finti):
    # riassunto/messaggi_riassunti non validi (es. colonna DB nulla): ignorati, cronologia intera, nessuna eccezione
    fabbrica = Fabbrica([AIMessage("Ok.")])
    messaggi = [{"role": "user", "content": "vecchia"}, {"role": "assistant", "content": "r"},
                {"role": "user", "content": "nuova"}]
    r = chiama(messaggi, fabbrica, strumenti_finti.lista, riassunto=riassunto, messaggi_riassunti=coperti)
    assert set(r) == CHIAVI and r["error"] is None
    assert [m.content for m in fabbrica.principale.chiamate[0][1:]] == ["vecchia", "r", "nuova"]
    assert (r["riassunto"], r["messaggi_riassunti"]) == (None, 0)


@pytest.mark.parametrize("errore,testo", [
    (openai.APITimeoutError(request=httpx.Request("POST", "http://x")), "Timeout del modello"),
    (openai.APIConnectionError(request=httpx.Request("POST", "http://x")), "LM Studio non raggiungibile"),
])
def test_router_lm_studio_giu_errore_subito(errore, testo, strumenti_finti):
    # Timeout o connessione nel router: errore subito, niente secondo tentativo né modello principale
    fabbrica = Fabbrica([AIMessage("mai")])
    fabbrica.router = ModelloFinto([errore, AIMessage("luoghi")])
    r = chiama([{"role": "user", "content": "Ciao"}], fabbrica, strumenti_finti.lista)
    assert testo in r["error"]
    assert len(fabbrica.router.chiamate) == 1
    assert fabbrica.principale.chiamate == []


@pytest.mark.parametrize("codice", [401, 404, 500])
def test_errore_http_di_lm_studio(codice, strumenti_finti):
    # Altri errori HTTP (es. modello non caricato): indicazione su LLM_MODEL e GET /v1/models
    risposta = httpx.Response(codice, request=httpx.Request("POST", "http://x"))
    fabbrica = Fabbrica([openai.APIStatusError("errore", response=risposta, body=None)])
    r = chiama([{"role": "user", "content": "Ciao"}], fabbrica, strumenti_finti.lista)
    assert f"HTTP {codice}" in r["error"] and "LLM_MODEL" in r["error"] and "/v1/models" in r["error"]


def test_errore_di_validazione_del_modello_e_interno(strumenti_finti):
    # ValueError dal modello (es. validazione dell'output): errore interno, non testo grezzo
    r = chiama([{"role": "user", "content": "Ciao"}], Fabbrica([ValueError("output non valido")]),
               strumenti_finti.lista)
    assert r["error"].startswith("Errore interno dell'agente")


def test_errore_interno_senza_dettagli(strumenti_finti):
    # Il dettaglio dell'eccezione (es. URL interni) resta nel log, non nel testo per l'utente
    r = chiama([{"role": "user", "content": "Ciao"}], Fabbrica([KeyError("http://interno:9999/segreto")]),
               strumenti_finti.lista)
    assert "segreto" not in r["content"] and "KeyError" in r["content"]


def test_oggi_con_fuso_non_valido():
    # Fuso inesistente: data locale, nessuna eccezione
    from datetime import date

    from app.agent.agente import _oggi
    assert _oggi("Non/Esiste") == date.today()


def caricatore_lento(strumenti, secondi):
    # caricatore_strumenti finto che impiega `secondi` prima di restituire `strumenti`
    async def _carica(url):
        await asyncio.sleep(secondi)
        return strumenti
    return _carica


class ModelloLento(ModelloFinto):
    # Modello finto che impiega `secondi` prima di ogni risposta asincrona
    def __init__(self, risposte, secondi):
        super().__init__(risposte)
        self.secondi = secondi

    async def ainvoke(self, messaggi, *args, **kw):
        await asyncio.sleep(self.secondi)
        return self.invoke(messaggi, *args, **kw)


def test_timeout_totale(strumenti_finti, capsys):
    # Domanda oltre AGENT_TIMEOUT_TOTALE_S durante il caricamento degli strumenti: error chiaro, stesso testo
    # in content, riassunto in ingresso restituito invariato, una riga nel log
    imp = dataclasses.replace(IMPOSTAZIONI, timeout_totale_s=0.1)
    fabbrica = Fabbrica([AIMessage("mai")])
    messaggi = [{"role": "user", "content": "vecchia"}, {"role": "assistant", "content": "r"},
                {"role": "user", "content": "Ciao"}]
    r = rispondi(messaggi, riassunto="x", messaggi_riassunti=1, impostazioni=imp,
                 llm_factory=fabbrica, caricatore_strumenti=caricatore_lento(strumenti_finti.lista, 2))
    assert set(r) == CHIAVI
    assert "AGENT_TIMEOUT_TOTALE_S" in r["error"]
    assert r["content"] == r["error"]
    assert (r["riassunto"], r["messaggi_riassunti"]) == ("x", 1)
    assert fabbrica.principale.chiamate == []
    assert "scadenza totale" in capsys.readouterr().err


def test_timeout_totale_con_modello_lento(strumenti_finti):
    # Scadenza durante la chiamata al modello (dentro il grafo): error della scadenza, senza aspettare il modello
    imp = dataclasses.replace(IMPOSTAZIONI, timeout_totale_s=0.1)
    fabbrica = Fabbrica([])
    fabbrica.principale = ModelloLento([AIMessage("troppo tardi")], secondi=2)
    inizio = time.monotonic()
    r = chiama([{"role": "user", "content": "Cosa vedere a Cividale?"}], fabbrica, strumenti_finti.lista,
               impostazioni=imp)
    assert "AGENT_TIMEOUT_TOTALE_S" in r["error"]
    assert time.monotonic() - inizio < 1


def test_timeout_error_interno_non_e_scadenza_totale(strumenti_finti, capsys):
    # TimeoutError sollevato dentro l'agente prima della scadenza: errore interno con log, non scadenza totale
    r = chiama([{"role": "user", "content": "Ciao"}], Fabbrica([TimeoutError("interno")]), strumenti_finti.lista)
    assert r["error"].startswith("Errore interno dell'agente (TimeoutError)")
    assert "TimeoutError" in capsys.readouterr().err


def test_entro_il_timeout_totale(strumenti_finti):
    # Domanda che finisce prima della scadenza totale: risposta normale
    imp = dataclasses.replace(IMPOSTAZIONI, timeout_totale_s=5)
    r = rispondi([{"role": "user", "content": "Ciao"}], impostazioni=imp, llm_factory=Fabbrica([AIMessage("Ok.")]),
                 caricatore_strumenti=caricatore_lento(strumenti_finti.lista, 0.01))
    assert (r["content"], r["error"]) == ("Ok.", None)


def test_rispondi_filtri_proposti_dopo_affinamento_fallito(strumenti_finti):
    # INTEGRAZIONE-RAG[gg-2]: l'ultima ricerca chiede un affinamento → filtri_proposti nel ritorno per l'interfaccia
    filtri = [{"localita": "Cividale del Friuli", "sezioni": ["Cosa vedere", "Dove mangiare"]}]
    strumenti_finti.risposte["cerca_luoghi"] = {
        **strumenti_finti.risposte["cerca_luoghi"],
        "affinamento": {"necessario": True, "motivo": "senza_sezione", "filtri_proposti": filtri}}
    fabbrica = Fabbrica([AIMessage("", tool_calls=[{"name": "cerca_luoghi", "args": {"query": "cosa vedere"},
                                                    "id": "c1"}]),
                         AIMessage("Quale sezione ti interessa?")])
    r = chiama([{"role": "user", "content": "Cosa c'è a Cividale?"}], fabbrica, strumenti_finti.lista)
    assert r["filtri_proposti"] == filtri


def test_rispondi_filtri_proposti_da_nessun_risultato(strumenti_finti):
    # INTEGRAZIONE-RAG[gg-2]: nessun_risultato con filtri_proposti al primo livello → stessi filtri nel ritorno
    filtri = [{"localita": "Sauris", "sezioni": ["Cosa vedere"]}]
    strumenti_finti.risposte["cerca_luoghi"] = {"errore": "nessun_risultato", "messaggio": "Nessun passaggio.",
                                                "filtri_proposti": filtri}
    fabbrica = Fabbrica([AIMessage("", tool_calls=[{"name": "cerca_luoghi", "args": {"query": "terme"},
                                                    "id": "c1"}]),
                         AIMessage("Non ho trovato nulla sulle terme a Sauris.")])
    r = chiama([{"role": "user", "content": "Terme a Sauris?"}], fabbrica, strumenti_finti.lista)
    assert r["filtri_proposti"] == filtri


def test_rispondi_filtri_proposti_vuoti_se_ricerca_accettata(strumenti_finti):
    # INTEGRAZIONE-RAG[gg-2]: ricerca accettata (o nessuna ricerca) → filtri_proposti vuoto
    fabbrica = Fabbrica([AIMessage("", tool_calls=[{"name": "cerca_luoghi", "args": {"query": "cosa vedere"},
                                                    "id": "c1"}]),
                         AIMessage("Il Tempietto Longobardo (Cividale del Friuli, Cosa vedere).")])
    r = chiama([{"role": "user", "content": "Cosa vedere a Cividale?"}], fabbrica, strumenti_finti.lista)
    assert r["filtri_proposti"] == []