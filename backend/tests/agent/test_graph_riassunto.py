# Test del nodo riassunto: soglia, messaggi recenti interi, riassunto precedente, errori, interruttore.
import asyncio
from datetime import date

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent.config import carica_impostazioni
from app.agent.graph import DecisioneRouter, build_graph
from app.agent.prompts import prompt_riassunto
from tests.agent.conftest import ModelloFinto


def impostazioni(**extra):
    # Revisore spento; riassunto attivo con soglia bassa per i test
    env = {"LLM_MODEL": "m", "REVISORE_ATTIVO": "0", "RIASSUNTO_ATTIVO": "1",
           "SOGLIA_RIASSUNTO": "4", "MESSAGGI_RECENTI": "2", **extra}
    return carica_impostazioni(env)


def conversazione(n: int) -> list:
    # n messaggi alternati utente/assistente; l'ultimo è dell'utente se n è dispari
    return [HumanMessage(f"utente {i}") if i % 2 == 0 else AIMessage(f"assistente {i}") for i in range(n)]


def esegui(messaggi, riassunto_llm, imp=None, riassunto="", llm=None):
    # Router finto "itinerario", modello finto con una risposta
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="itinerario")])
    llm = llm or ModelloFinto([AIMessage("Risposta.")])
    grafo = build_graph(llm, router, ModelloFinto([]), riassunto_llm, [], imp or impostazioni())
    stato = {"messages": messaggi, "oggi": "2026-11-24", "riassunto": riassunto, "messaggi_riassunti": 0}
    return asyncio.run(grafo.ainvoke(stato)), llm


def test_sotto_soglia_non_riassume():
    # 3 messaggi con soglia 4: il riassunto non viene chiamato
    riassunto_llm = ModelloFinto([])
    stato, _ = esegui(conversazione(3), riassunto_llm)
    assert riassunto_llm.chiamate == []
    assert stato["messaggi_riassunti"] == 0


def test_sopra_soglia_riassume():
    # 7 messaggi (> 4): si tengono gli ultimi 2, spostando il taglio indietro all'inizio di un turno dell'utente
    riassunto_llm = ModelloFinto([AIMessage("L'utente organizza un viaggio.")])
    messaggi = conversazione(7)  # u0 a1 u2 a3 u4 a5 u6
    stato, llm = esegui(messaggi, riassunto_llm)
    assert stato["riassunto"] == "L'utente organizza un viaggio."
    # restano interi gli ultimi messaggi da "utente 4" in poi (2 recenti allineati all'inizio di un turno)
    testi = [m.content for m in stato["messages"]]
    assert testi[:3] == ["utente 4", "assistente 5", "utente 6"]
    assert stato["messaggi_riassunti"] == 4
    # il modello principale riceve il riassunto nel system prompt e non i messaggi riassunti
    assert "L'utente organizza un viaggio." in llm.chiamate[0][0].content
    assert all(m.content != "utente 0" for m in llm.chiamate[0])


def test_riassunto_precedente_nel_prompt():
    # Il riassunto ricevuto in ingresso è la base del nuovo
    riassunto_llm = ModelloFinto([AIMessage("Nuovo riassunto.")])
    esegui(conversazione(7), riassunto_llm, riassunto="L'utente va a Grado")
    testo = "\n".join(str(m.content) for m in riassunto_llm.chiamate[0])
    assert "L'utente va a Grado" in testo


def test_tool_message_nella_trascrizione():
    # I risultati degli strumenti fanno parte della trascrizione da riassumere (es. meteo già ottenuto)
    messaggi = [HumanMessage("meteo a Udine domani?"),
                AIMessage("", tool_calls=[{"name": "meteo", "args": {"localita": "Udine"}, "id": "t1"}]),
                ToolMessage('{"descrizione": "pioggia moderata"}', tool_call_id="t1", name="meteo"),
                AIMessage("Domani pioggia."), HumanMessage("grazie"), AIMessage("Prego."), HumanMessage("e Grado?")]
    riassunto_llm = ModelloFinto([AIMessage("Meteo Udine: pioggia.")])
    esegui(messaggi, riassunto_llm)
    testo = "\n".join(str(m.content) for m in riassunto_llm.chiamate[0])
    assert "pioggia moderata" in testo


def test_prompt_riassunto():
    # Il prompt chiede date di calendario, meteo, località con provincia e il limite di parole
    p = prompt_riassunto(date(2026, 11, 24), 120)
    assert "date" in p and "meteo" in p and "provincia" in p
    assert "120 parole" in p
    assert "2026-11-24" in p


def test_errore_riassunto_cronologia_intera():
    # Riassunto in errore: cronologia intera, nessuna eccezione, il turno prosegue
    riassunto_llm = ModelloFinto([RuntimeError("LM Studio giù")])
    stato, llm = esegui(conversazione(7), riassunto_llm)
    assert len(stato["messages"]) == 8  # 7 di input + risposta
    assert stato["messaggi_riassunti"] == 0
    assert stato["risposta"] == "Risposta."


def test_riassunto_vuoto_cronologia_intera():
    # Riassunto vuoto: come un errore
    stato, _ = esegui(conversazione(7), ModelloFinto([AIMessage("")]))
    assert len(stato["messages"]) == 8
    assert stato["riassunto"] == ""


def test_riassunto_disattivo():
    # RIASSUNTO_ATTIVO=0: mai chiamato
    riassunto_llm = ModelloFinto([])
    esegui(conversazione(9), riassunto_llm, imp=impostazioni(RIASSUNTO_ATTIVO="0"))
    assert riassunto_llm.chiamate == []


def test_riassunto_lm_studio_giu_rilancia():
    # Timeout nel riassunto: errore subito, senza proseguire con router e modello
    errore = openai.APITimeoutError(request=httpx.Request("POST", "http://x"))
    with pytest.raises(openai.APITimeoutError):
        esegui(conversazione(5), ModelloFinto([errore]))
