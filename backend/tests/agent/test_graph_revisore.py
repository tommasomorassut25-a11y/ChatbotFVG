# Test del revisore: coerenza della risposta con la domanda, riscrittura limitata, secondo tentativo.
import asyncio

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent.config import carica_impostazioni
from app.agent.graph import DecisioneRevisore, DecisioneRouter, build_graph
from tests.agent.conftest import ModelloFinto

DOMANDA = "Che tempo fa sabato a Grado e cosa posso vedere?"


def impostazioni(**extra):
    # Revisore attivo, riassunto spento
    env = {"LLM_MODEL": "m", "REVISORE_ATTIVO": "1", "RIASSUNTO_ATTIVO": "0", **extra}
    return carica_impostazioni(env)


def esegui(llm, revisore, strumenti, imp=None):
    # Router finto sempre "meteo", poi modello e revisore finti
    router = ModelloFinto([DecisioneRouter(motivo="ok", argomento="meteo")])
    grafo = build_graph(llm, router, revisore, ModelloFinto([]), strumenti, imp or impostazioni())
    return asyncio.run(grafo.ainvoke({"messages": [HumanMessage(DOMANDA)], "oggi": "2026-11-24"}))


def test_coerente_prima_bozza(strumenti_finti):
    # Risposta coerente: consegnata la prima bozza
    revisore = ModelloFinto([DecisioneRevisore(motivo="completa", coerente=True)])
    stato = esegui(ModelloFinto([AIMessage("Bozza 1")]), revisore, strumenti_finti.lista)
    assert stato["risposta"] == "Bozza 1"
    assert revisore.schema is DecisioneRevisore


def test_non_coerente_riscrive(strumenti_finti):
    # Non coerente: il modello riscrive con l'indicazione; all'utente arriva la seconda bozza
    revisore = ModelloFinto([DecisioneRevisore(motivo="manca cosa vedere", coerente=False),
                             DecisioneRevisore(motivo="ok", coerente=True)])
    llm = ModelloFinto([AIMessage("Bozza 1"), AIMessage("Bozza 2")])
    stato = esegui(llm, revisore, strumenti_finti.lista)
    assert stato["risposta"] == "Bozza 2"
    indicazione = llm.chiamate[1][-1]
    assert isinstance(indicazione, HumanMessage) and indicazione.name == "revisore"
    assert "manca cosa vedere" in indicazione.content
    # nessuna traccia del revisore né della bozza rifiutata nei messaggi finali
    assert not any(getattr(m, "name", None) == "revisore" for m in stato["messages"])
    assert not any(isinstance(m, AIMessage) and m.content == "Bozza 1" for m in stato["messages"])


def test_massimo_una_revisione(strumenti_finti):
    # Non coerente due volte con MAX_REVISIONI=1: seconda bozza accettata, modello chiamato 2 volte
    revisore = ModelloFinto([DecisioneRevisore(motivo="incompleta", coerente=False),
                             DecisioneRevisore(motivo="ancora incompleta", coerente=False)])
    llm = ModelloFinto([AIMessage("Bozza 1"), AIMessage("Bozza 2")])
    stato = esegui(llm, revisore, strumenti_finti.lista)
    assert stato["risposta"] == "Bozza 2"
    assert len(llm.chiamate) == 2


@pytest.mark.parametrize("primo", [RuntimeError("json_schema non supportato"), None])
@pytest.mark.parametrize("parola,riscrive", [("sì", False), ("Si.", False), ("no", True), ("NO", True)])
def test_secondo_tentativo(primo, parola, riscrive, strumenti_finti):
    # Output strutturato fallito: secondo tentativo "sì"/"no" in testo semplice
    revisore = ModelloFinto([primo, AIMessage(parola), DecisioneRevisore(motivo="ok", coerente=True)])
    llm = ModelloFinto([AIMessage("Bozza 1"), AIMessage("Bozza 2")])
    stato = esegui(llm, revisore, strumenti_finti.lista)
    assert stato["risposta"] == ("Bozza 2" if riscrive else "Bozza 1")
    assert "una sola parola" in str(revisore.chiamate[1][-1].content)


@pytest.mark.parametrize("secondo", [RuntimeError("giù"), AIMessage("forse")])
def test_entrambi_falliti_approva(secondo, strumenti_finti):
    # Entrambi i tentativi falliti: prima bozza approvata, nessuna eccezione
    revisore = ModelloFinto([RuntimeError("errore"), secondo])
    stato = esegui(ModelloFinto([AIMessage("Bozza 1")]), revisore, strumenti_finti.lista)
    assert stato["risposta"] == "Bozza 1"


def test_revisore_disattivo(strumenti_finti):
    # REVISORE_ATTIVO=0: il revisore non viene mai chiamato
    revisore = ModelloFinto([])
    stato = esegui(ModelloFinto([AIMessage("Bozza 1")]), revisore, strumenti_finti.lista,
                   impostazioni(REVISORE_ATTIVO="0"))
    assert stato["risposta"] == "Bozza 1"
    assert revisore.chiamate == []


def test_prompt_revisore_solo_domanda_e_risposta(strumenti_finti):
    # Il revisore riceve domanda e risposta proposta, mai i messaggi degli strumenti
    revisore = ModelloFinto([DecisioneRevisore(motivo="ok", coerente=True)])
    llm = ModelloFinto([AIMessage("", tool_calls=[{"name": "meteo", "args": {"localita": "Grado", "data": "sabato"},
                                                   "id": "c1"}]),
                        AIMessage("Sabato a Grado pioggia.")])
    esegui(llm, revisore, strumenti_finti.lista)
    prompt = revisore.chiamate[0]
    assert not any(isinstance(m, ToolMessage) for m in prompt)
    testo = "\n".join(str(m.content) for m in prompt)
    assert DOMANDA in testo and "Sabato a Grado pioggia." in testo


def test_limite_e_risposta_vuota_saltano_revisore(strumenti_finti):
    # Risposta vuota: il revisore non viene chiamato
    revisore = ModelloFinto([])
    esegui(ModelloFinto([AIMessage("")]), revisore, strumenti_finti.lista)
    assert revisore.chiamate == []


@pytest.mark.parametrize("errore", [
    openai.APITimeoutError(request=httpx.Request("POST", "http://x")),
    openai.APIConnectionError(request=httpx.Request("POST", "http://x")),
])
def test_revisore_lm_studio_giu_rilancia(errore, strumenti_finti):
    # Server del modello giù o lento: nessun secondo tentativo del revisore
    revisore = ModelloFinto([errore, AIMessage("sì")])
    with pytest.raises(type(errore)):
        esegui(ModelloFinto([AIMessage("Bozza 1")]), revisore, strumenti_finti.lista)
    assert len(revisore.chiamate) == 1


def test_riscrittura_vuota_tiene_la_bozza(strumenti_finti):
    # Revisore rifiuta e la riscrittura esce vuota: all'utente arriva la bozza, non il testo di risposta vuota
    revisore = ModelloFinto([DecisioneRevisore(motivo="manca cosa vedere", coerente=False)])
    llm = ModelloFinto([AIMessage("Bozza 1"), AIMessage("")])
    stato = esegui(llm, revisore, strumenti_finti.lista)
    assert stato["risposta"] == "Bozza 1"
