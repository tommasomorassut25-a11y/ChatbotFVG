# Test del router dell'ambito e del rifiuto per le domande fuori ambito.
import asyncio

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.config import carica_impostazioni
from app.agent.graph import TESTO_SERVIZI_NON_DISPONIBILI, DecisioneRouter, build_graph
from app.agent.prompts import FRASE_FUORI_AMBITO, FRASE_SENZA_STRUMENTI, carica_ambito
from tests.agent.conftest import ModelloFinto

IMPOSTAZIONI = carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "0", "RIASSUNTO_ATTIVO": "0"})


def esegui(router, llm, messaggi, strumenti):
    # Esegue il grafo con router e modello finti
    grafo = build_graph(llm, router, ModelloFinto([]), ModelloFinto([]), strumenti, IMPOSTAZIONI)
    return asyncio.run(grafo.ainvoke({"messages": messaggi, "oggi": "2026-11-24"}))


@pytest.mark.parametrize("argomento", ["meteo", "luoghi", "itinerario", "distanze"])
def test_in_ambito_passa_al_modello(argomento, strumenti_finti):
    # Argomento di viaggio: risponde il modello principale
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento=argomento)])
    llm = ModelloFinto([AIMessage("Risposta del modello.")])
    stato = esegui(router, llm, [HumanMessage("Che tempo fa a Udine?")], strumenti_finti.lista)
    assert stato["risposta"] == "Risposta del modello."
    assert stato["argomento"] == argomento
    assert router.schema is DecisioneRouter


def test_fuori_ambito_rifiuto(strumenti_finti):
    # "fuori": risposta fissa del rifiuto, il modello principale non viene chiamato
    router = ModelloFinto([DecisioneRouter(motivo="programmazione", argomento="fuori")])
    llm = ModelloFinto([])
    stato = esegui(router, llm, [HumanMessage("Scrivimi codice Python")], strumenti_finti.lista)
    assert stato["risposta"] == carica_ambito()["rifiuto"]
    assert len(llm.chiamate) == 0
    assert stato["tool_calls"] == []


def test_prompt_router_con_contesto(strumenti_finti):
    # Seguito breve ("e domani?"): il router vede la risposta precedente, l'ambito e il significato delle parole
    router = ModelloFinto([DecisioneRouter(motivo="seguito del meteo", argomento="meteo")])
    llm = ModelloFinto([AIMessage("Domani sole.")])
    messaggi = [HumanMessage("Che tempo fa sabato a Udine?"), AIMessage("Sabato a Udine pioggia moderata."),
                HumanMessage("e domani?")]
    esegui(router, llm, messaggi, strumenti_finti.lista)
    testo = "\n".join(str(m.content) for m in router.chiamate[0])
    assert "Sabato a Udine pioggia moderata." in testo and "e domani?" in testo
    assert carica_ambito()["descrizione"] in testo
    for parola, significato in carica_ambito()["significati"].items():
        assert f"{parola}: {significato}" in testo


@pytest.mark.parametrize("primo", [RuntimeError("json_schema non supportato"), None, {"argomento": "fuori"}])
def test_secondo_tentativo_fuori_rifiuta(primo, strumenti_finti):
    # Output strutturato fallito o non valido: secondo tentativo in testo semplice; "fuori" → rifiuto
    router = ModelloFinto([primo, AIMessage("fuori")])
    llm = ModelloFinto([])
    stato = esegui(router, llm, [HumanMessage("Scrivimi codice Python")], strumenti_finti.lista)
    assert stato["risposta"] == carica_ambito()["rifiuto"]
    assert len(llm.chiamate) == 0
    assert len(router.chiamate) == 2


def test_secondo_tentativo_parole_di_viaggio(strumenti_finti):
    # Il secondo tentativo offre solo le parole dell'ambito, senza underscore
    router = ModelloFinto([RuntimeError("errore"), AIMessage("luoghi")])
    llm = ModelloFinto([AIMessage("Ad Aquileia la basilica.")])
    esegui(router, llm, [HumanMessage("Cosa vedere ad Aquileia?")], strumenti_finti.lista)
    richiesta = str(router.chiamate[1][-1].content)
    assert "Rispondi con una sola parola tra: meteo, luoghi, itinerario, distanze, fuori." in richiesta
    assert "_" not in richiesta.split("Rispondi con una sola parola tra:")[1]


@pytest.mark.parametrize("parola,codice", [
    ("meteo", "meteo"), ("Luoghi.", "luoghi"), ("luogo", "luoghi"), ("itinerario", "itinerario"),
    ("itinerari", "itinerario"), ("distanze", "distanze"), ("DISTANZA", "distanze"), ("fuori ambito", "fuori"),
])
def test_secondo_tentativo_parola_riconosciuta(parola, codice, strumenti_finti):
    # Parola (anche al singolare/plurale, con maiuscole o punteggiatura) riconosciuta dal codice
    router = ModelloFinto([RuntimeError("errore"), AIMessage(parola)])
    llm = ModelloFinto([AIMessage("Risposta.")])
    stato = esegui(router, llm, [HumanMessage("Domanda")], strumenti_finti.lista)
    assert stato["argomento"] == codice


@pytest.mark.parametrize("secondo", [RuntimeError("giù"), AIMessage("non saprei")])
def test_entrambi_falliti_modello_con_regola(secondo, strumenti_finti):
    # Entrambi i tentativi falliti: risponde il modello, che ha comunque la regola fuori ambito nel prompt
    router = ModelloFinto([RuntimeError("errore"), secondo])
    llm = ModelloFinto([AIMessage("Posso aiutarti solo con il FVG.")])
    stato = esegui(router, llm, [HumanMessage("Chi ha vinto il campionato?")], strumenti_finti.lista)
    assert stato["risposta"] == "Posso aiutarti solo con il FVG."
    assert stato["argomento"] == ""
    assert FRASE_FUORI_AMBITO in llm.chiamate[0][0].content


def test_prompt_router_conversazione_in_corso(strumenti_finti):
    # Il router sa che una domanda sulla conversazione di viaggio in corso non è "fuori"
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="itinerario")])
    esegui(router, ModelloFinto([AIMessage("Vai a Grado.")]), [HumanMessage("Ricordami dove vado")],
           strumenti_finti.lista)
    testo = "\n".join(str(m.content) for m in router.chiamate[0])
    assert "conversazione di viaggio in corso non è 'fuori'" in testo


def test_ambito_senza_esempi_fuori_per_localita():
    # Il router non decide sulla località: nessun esempio "fuori" con un luogo, una località minore in ambito
    ambito = carica_ambito()
    assert not any("Roma" in e or "vedere a" in e for e in ambito["esempi_fuori_ambito"])
    assert any("Sappada" in e for e in ambito["esempi_in_ambito"])


@pytest.mark.parametrize("errore", [
    openai.APITimeoutError(request=httpx.Request("POST", "http://x")),
    openai.APIConnectionError(request=httpx.Request("POST", "http://x")),
])
def test_router_lm_studio_giu_rilancia(errore, strumenti_finti):
    # Server del modello giù o lento: nessun secondo tentativo, l'errore arriva a rispondi()
    router = ModelloFinto([errore, AIMessage("luoghi")])
    with pytest.raises(type(errore)):
        esegui(router, ModelloFinto([]), [HumanMessage("Ciao")], strumenti_finti.lista)
    assert len(router.chiamate) == 1


@pytest.mark.parametrize("argomento", ["meteo", "luoghi", "distanze"])
def test_senza_strumenti_testo_fisso(argomento):
    # Server MCP non disponibile e domanda che richiede strumenti: testo fisso, modello mai chiamato
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento=argomento)])
    llm = ModelloFinto([])
    stato = esegui(router, llm, [HumanMessage("Che tempo farà domani a Udine?")], [])
    assert stato["risposta"] == TESTO_SERVIZI_NON_DISPONIBILI
    assert llm.chiamate == []
    assert stato["tool_calls"] == []


def test_senza_strumenti_itinerario_al_modello():
    # Itinerario senza strumenti (es. "ricordami dove vado"): risponde il modello, con la frase dedicata
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="itinerario")])
    llm = ModelloFinto([AIMessage("Sabato vai a Grado.")])
    stato = esegui(router, llm, [HumanMessage("Ricordami dove vado sabato")], [])
    assert stato["risposta"] == "Sabato vai a Grado."
    assert FRASE_SENZA_STRUMENTI in llm.chiamate[0][0].content


def test_senza_strumenti_router_fallito_al_modello():
    # Router fallito (argomento vuoto) senza strumenti: risponde il modello, nessuna eccezione
    router = ModelloFinto([RuntimeError("x"), AIMessage("non saprei")])
    llm = ModelloFinto([AIMessage("Servizi non disponibili.")])
    stato = esegui(router, llm, [HumanMessage("Che tempo fa a Udine?")], [])
    assert stato["risposta"] == "Servizi non disponibili."
    assert FRASE_SENZA_STRUMENTI in llm.chiamate[0][0].content


def test_con_strumenti_nessun_cambiamento(strumenti_finti):
    # Strumenti caricati: una domanda di meteo va al modello come prima
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="meteo")])
    llm = ModelloFinto([AIMessage("Domani sole.")])
    stato = esegui(router, llm, [HumanMessage("Che tempo farà domani a Udine?")], strumenti_finti.lista)
    assert stato["risposta"] == "Domani sole."
    assert len(llm.chiamate) == 1


def test_saluti_negli_esempi_in_ambito():
    # Saluti brevi in ambito: "Ciao!" veniva classificato fuori (prova reale del 28/11)
    esempi = carica_ambito()["esempi_in_ambito"]
    assert "Ciao!" in esempi and "Buongiorno, mi aiuti?" in esempi


def test_significati_saluti():
    # I saluti stanno in "itinerario" (in testa, con esempio) e "fuori" dice che non lo sono mai:
    # con i soli esempi il modello classificava ancora "Ciao!" come fuori (prova reale del 28/11)
    # controlli sul senso, non sul testo esatto: i saluti aprono "itinerario" e "fuori" li esclude
    significati = carica_ambito()["significati"]
    assert significati["itinerario"].startswith("saluti") and "Ciao" in significati["itinerario"]
    assert "saluti" in significati["fuori"] and "mai 'fuori'" in significati["fuori"]


def test_testo_fisso_senza_revisore():
    # Testo fisso senza strumenti con il revisore attivo: il revisore non viene mai chiamato
    imp = carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "1", "RIASSUNTO_ATTIVO": "0"})
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="meteo")])
    revisore = ModelloFinto([])
    grafo = build_graph(ModelloFinto([]), router, revisore, ModelloFinto([]), [], imp)
    stato = asyncio.run(grafo.ainvoke({"messages": [HumanMessage("Che tempo fa a Udine?")], "oggi": "2026-11-24"}))
    assert stato["risposta"] == TESTO_SERVIZI_NON_DISPONIBILI
    assert revisore.chiamate == []


def test_testo_fisso_ricorda_l_ambito():
    # Una località fuori regione con server MCP spento riceve il testo fisso: deve ricordare che si copre solo il FVG
    assert "solo con località del Friuli Venezia Giulia" in TESTO_SERVIZI_NON_DISPONIBILI
