# Test del ciclo modello ⇄ strumenti del grafo: risposta diretta, strumenti, errori, limite, risposta vuota.
import asyncio
import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.config import carica_impostazioni
from app.agent.graph import build_graph
from app.agent.prompts import FRASE_SENZA_STRUMENTI
from tests.agent.conftest import ModelloFinto

# Revisore e riassunto spenti: qui si prova solo il ciclo
IMPOSTAZIONI = carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "0", "RIASSUNTO_ATTIVO": "0"})


def chiede(nome: str, argomenti: dict, id_: str = "c1") -> AIMessage:
    # Risposta del modello che chiede uno strumento
    return AIMessage(content="", tool_calls=[{"name": nome, "args": argomenti, "id": id_}])


def esegui(llm, strumenti, domanda="Cosa vedere a Cividale?"):
    # Costruisce il grafo con i finti e lo esegue su una domanda
    grafo = build_graph(llm, ModelloFinto([]), ModelloFinto([]), ModelloFinto([]), strumenti, IMPOSTAZIONI)
    return asyncio.run(grafo.ainvoke({"messages": [HumanMessage(domanda)], "oggi": "2026-11-24"}))


def test_risposta_diretta(strumenti_finti):
    # Nessuno strumento: la risposta del modello è quella finale
    stato = esegui(ModelloFinto([AIMessage("Ciao!")]), strumenti_finti.lista, "Ciao")
    assert stato["risposta"] == "Ciao!"
    assert stato["tool_calls"] == []


def test_un_strumento(strumenti_finti):
    # Il modello chiede cerca_luoghi, riceve il JSON come ToolMessage, poi risponde
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "cosa vedere", "localita": "Cividale del Friuli"}),
                        AIMessage("Il Tempietto Longobardo.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["risposta"] == "Il Tempietto Longobardo."
    voce = stato["tool_calls"][0]
    assert (voce["nome"], voce["esito"]) == ("cerca_luoghi", "ok")
    assert voce["durata_ms"] >= 0
    assert voce["id"] == "c1" and voce["eseguita_il"].endswith("Z")  # id assegnato dal modello, orario UTC
    assert stato["risultati_cerca"] and stato["risultati_cerca"][0]["risultati"]
    tool_msg = [m for m in llm.chiamate[1] if isinstance(m, ToolMessage)]
    assert json.loads(tool_msg[0].content)["errore"] is None


def test_errore_strumento_torna_al_modello(strumenti_finti):
    # Errore dello strumento: registrato come esito e restituito al modello, nessuna eccezione
    strumenti_finti.risposte["meteo"] = {"errore": "fuori_regione", "messaggio": "Località fuori dal FVG"}
    llm = ModelloFinto([chiede("meteo", {"localita": "Portogruaro", "data": "domani"}),
                        AIMessage("Portogruaro è fuori dal FVG.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["tool_calls"][0]["esito"] == "fuori_regione"
    tool_msg = [m for m in llm.chiamate[1] if isinstance(m, ToolMessage)]
    assert json.loads(tool_msg[0].content)["errore"] == "fuori_regione"
    assert stato["risultati_cerca"] == []


def test_strumento_sconosciuto(strumenti_finti):
    # Strumento inesistente: ToolMessage d'errore argomento_non_valido, esito registrato
    llm = ModelloFinto([chiede("volo", {"da": "Trieste"}), AIMessage("Non posso prenotare voli.")])
    stato = esegui(llm, strumenti_finti.lista)
    voce = stato["tool_calls"][0]
    assert voce == {"id": "c1", "nome": "volo", "argomenti": {"da": "Trieste"}, "esito": "argomento_non_valido",
                    "durata_ms": voce["durata_ms"], "eseguita_il": voce["eseguita_il"], "dettaglio": None}
    assert voce["eseguita_il"].endswith("Z")
    tool_msg = [m for m in llm.chiamate[1] if isinstance(m, ToolMessage)]
    assert json.loads(tool_msg[0].content)["errore"] == "argomento_non_valido"


def test_argomenti_mancanti(strumenti_finti):
    # cerca_luoghi senza query: la validazione fallisce, ma torna un risultato d'errore al modello
    llm = ModelloFinto([chiede("cerca_luoghi", {}), AIMessage("Mi serve sapere cosa cerchi.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["tool_calls"][0]["esito"] == "argomento_non_valido"
    assert stato["risposta"] == "Mi serve sapere cosa cerchi."


def test_limite(strumenti_finti):
    # Il modello chiede sempre meteo: dopo 6 esecuzioni si ferma con il testo del limite
    llm = ModelloFinto([chiede("meteo", {"localita": "Udine", "data": "domani"}, f"c{i}") for i in range(7)])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["risposta"].startswith("Ho raggiunto il limite di 6 passaggi")
    assert "meteo → ok" in stato["risposta"]
    assert len(stato["tool_calls"]) == 6
    assert len(llm.chiamate) == 7


def test_risposta_vuota(strumenti_finti):
    # Risposta vuota senza tool_call (tipico dei modelli che ragionano a lungo): testo chiaro
    stato = esegui(ModelloFinto([AIMessage("")]), strumenti_finti.lista)
    assert stato["risposta"] == ("Il modello non ha prodotto una risposta (risposta vuota). "
                                 "Riprova o riformula la domanda.")


def test_senza_strumenti():
    # Server MCP non disponibile: prompt con la frase dedicata, modello senza bind_tools
    llm = ModelloFinto([AIMessage("Il servizio non è disponibile.")])
    stato = esegui(llm, [])
    sistema = llm.chiamate[0][0]
    assert isinstance(sistema, SystemMessage) and FRASE_SENZA_STRUMENTI in sistema.content
    assert llm.strumenti is None
    assert stato["risposta"] == "Il servizio non è disponibile."


def test_eccezione_dello_strumento(strumenti_finti):
    # Errore di trasporto (es. server MCP caduto a metà turno): esito "eccezione", non argomento_non_valido
    strumenti_finti.risposte["meteo"] = RuntimeError("connessione chiusa")
    llm = ModelloFinto([chiede("meteo", {"localita": "Udine", "data": "domani"}),
                        AIMessage("Il meteo non è disponibile.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["tool_calls"][0]["esito"] == "eccezione"
    tool_msg = [m for m in llm.chiamate[1] if isinstance(m, ToolMessage)]
    assert json.loads(tool_msg[0].content)["errore"] == "eccezione"


def test_errore_dello_strumento_mcp_e_argomento(strumenti_finti):
    # ToolException (risultato isError del server MCP, es. argomenti rifiutati): argomento_non_valido
    from langchain_core.tools import ToolException
    strumenti_finti.risposte["meteo"] = ToolException("data non valida")
    llm = ModelloFinto([chiede("meteo", {"localita": "Udine", "data": "x"}), AIMessage("Data non valida.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert stato["tool_calls"][0]["esito"] == "argomento_non_valido"


def test_passaggi_con_citazione_pronta(strumenti_finti):
    # Ogni passaggio di cerca_luoghi arriva al modello con l'etichetta da citare (località, sezione)
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "cosa vedere"}), AIMessage("Il Tempietto.")])
    stato = esegui(llm, strumenti_finti.lista)
    tool_msg = [m for m in llm.chiamate[1] if isinstance(m, ToolMessage)]
    passaggio = json.loads(tool_msg[0].content)["risultati"][0]
    assert passaggio["cita_come"] == "Cividale del Friuli, Cosa vedere"
    assert "cita_come" not in stato["risultati_cerca"][0]["risultati"][0]  # le fonti restano quelle originali


def test_al_massimo_un_affinamento_per_domanda(strumenti_finti):
    # INTEGRAZIONE-RAG[gg-3]: dopo 2 ricerche con affinamento.necessario la terza non parte;
    # al modello torna un errore con i filtri proposti da offrire all'utente
    filtri = [{"localita": "Cividale del Friuli", "sezioni": ["Cosa vedere", "Dove mangiare"]}]
    strumenti_finti.risposte["cerca_luoghi"] = {
        **strumenti_finti.risposte["cerca_luoghi"],
        "affinamento": {"necessario": True, "motivo": "senza_sezione", "filtri_proposti": filtri}}
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "Cosa vedere a Cividale?"}, "c1"),
                        chiede("cerca_luoghi", {"query": "Cosa vedere a Cividale?",
                                                "localita": "Cividale del Friuli"}, "c2"),
                        chiede("cerca_luoghi", {"query": "Cosa vedere a Cividale?",
                                                "localita": "Cividale del Friuli", "sezione": "Cosa vedere"}, "c3"),
                        AIMessage("Non ho trovato abbastanza: scegli una sezione.")])
    stato = esegui(llm, strumenti_finti.lista)
    assert [n for n, _ in strumenti_finti.chiamate] == ["cerca_luoghi", "cerca_luoghi"]
    assert [v["esito"] for v in stato["tool_calls"]] == ["ok", "ok", "limite_affinamento"]
    terzo = json.loads([m for m in llm.chiamate[3] if isinstance(m, ToolMessage)][-1].content)
    assert terzo["errore"] == "limite_affinamento"
    assert terzo["filtri_proposti"] == filtri
    assert len(stato["risultati_cerca"]) == 2
    assert stato["risposta"] == "Non ho trovato abbastanza: scegli una sezione."

def test_cerca_luoghi_riceve_la_domanda_intera(strumenti_finti):
    # Il modello piccolo passa parole chiave ("Cosa vedere"): la ricerca usa la domanda intera dell'utente,
    # che dà punteggi più alti; località e sezione restano quelle scelte dal modello
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "Cosa vedere", "localita": "Cividale del Friuli",
                                                "sezione": "Cosa vedere"}),
                        AIMessage("Il Tempietto Longobardo.")])
    stato = esegui(llm, strumenti_finti.lista, "Cosa vedere a Cividale del Friuli?")
    _, argomenti = strumenti_finti.chiamate[0]
    assert argomenti["query"] == "Cosa vedere a Cividale del Friuli?"
    assert (argomenti["localita"], argomenti["sezione"]) == ("Cividale del Friuli", "Cosa vedere")
    assert stato["tool_calls"][0]["argomenti"]["query"] == "Cosa vedere a Cividale del Friuli?"


def test_affinamenti_contati_per_localita(strumenti_finti):
    # Domanda su due località: le 2 ricerche da affinare su Grado non bloccano Lignano; la terza su Grado sì
    strumenti_finti.risposte["cerca_luoghi"] = {
        **strumenti_finti.risposte["cerca_luoghi"],
        "affinamento": {"necessario": True, "motivo": "senza_sezione", "filtri_proposti": []}}
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "q", "localita": "Grado"}, "c1"),
                        chiede("cerca_luoghi", {"query": "q", "localita": "Grado", "sezione": "Cosa vedere"}, "c2"),
                        chiede("cerca_luoghi", {"query": "q", "localita": "Lignano Sabbiadoro"}, "c3"),
                        chiede("cerca_luoghi", {"query": "q", "localita": "grado", "sezione": "Cosa fare"}, "c4"),
                        AIMessage("Scegli una sezione per Grado e per Lignano.")])
    stato = esegui(llm, strumenti_finti.lista, "Cosa vedere a Grado e cosa fare a Lignano Sabbiadoro?")
    assert [a["localita"] for _, a in strumenti_finti.chiamate] == ["Grado", "Grado", "Lignano Sabbiadoro"]
    assert [v["esito"] for v in stato["tool_calls"]] == ["ok", "ok", "ok", "limite_affinamento"]


def test_sezione_dedotta_dalla_domanda_se_il_modello_non_la_passa(strumenti_finti):
    # Senza sezione la ricerca non può essere accettata: il codice la deduce dalle parole della domanda
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "orari museo", "localita": "Sauris"}),
                        AIMessage("Orari del museo.")])
    esegui(llm, strumenti_finti.lista, "Quali sono gli orari del museo di Sauris?")
    _, argomenti = strumenti_finti.chiamate[0]
    assert (argomenti["localita"], argomenti["sezione"]) == ("Sauris", "Cosa vedere")


def test_sezione_del_modello_non_cambia(strumenti_finti):
    # Se il modello passa una sezione, resta la sua
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "q", "localita": "Grado", "sezione": "Cosa fare"}),
                        AIMessage("Ok.")])
    esegui(llm, strumenti_finti.lista, "Cosa vedere a Grado?")
    assert strumenti_finti.chiamate[0][1]["sezione"] == "Cosa fare"


def test_sezione_non_dedotta_senza_parole_note(strumenti_finti):
    # Nessuna parola riconosciuta: la sezione resta vuota (deciderà l'affinamento)
    llm = ModelloFinto([chiede("cerca_luoghi", {"query": "q", "localita": "Grado"}), AIMessage("Ok.")])
    esegui(llm, strumenti_finti.lista, "Parlami di Grado")
    assert strumenti_finti.chiamate[0][1]["sezione"] == ""


def test_sezioni_dedotte_esistono_nel_corpus():
    # Ogni sezione dedotta deve essere un nome esatto delle sezioni del corpus
    from app.agent.graph import SEZIONI_DA_PAROLE
    from app.agent.uscita import SEZIONI_CORPUS
    assert {sezione for sezione, _ in SEZIONI_DA_PAROLE} <= set(SEZIONI_CORPUS)
