# Grafo LangGraph dell'agente (spec §6.3–6.6), scritto a mano:
# riassunto → router → modello ⇄ strumenti → limite / revisore → pulizia.
import json
import sys
import time
from datetime import date
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.agent.config import Impostazioni
from app.agent.prompts import costruisci_system_prompt
from app.agent.uscita import analizza_risultato, esito, voce_tool_call

# Codice d'errore per strumenti sconosciuti o argomenti non validi (come nel server MCP)
ARGOMENTO_NON_VALIDO = "argomento_non_valido"

# Testi fissi costruiti dal codice (nessuna nuova chiamata al modello, quindi nessun dato inventato)
TESTO_LIMITE = ("Ho raggiunto il limite di {max} passaggi con gli strumenti per questa domanda. "
                "Strumenti eseguiti: {elenco}. Prova a dividere la domanda o a precisarla.")
TESTO_RISPOSTA_VUOTA = "Il modello non ha prodotto una risposta (risposta vuota). Riprova o riformula la domanda."


class State(TypedDict, total=False):
    # Stato del grafo per una domanda (spec §6.3 più i campi d'uscita)
    messages: Annotated[list, add_messages]  # cronologia (system prompt escluso)
    steps: int  # esecuzioni del nodo strumenti nella domanda corrente
    argomento: str  # deciso dal router
    motivo: str  # motivo del router, solo log
    revisioni: int  # rimandi del revisore
    riassunto: str  # riassunto della parte vecchia della conversazione (sostituito, non accumulato)
    oggi: str  # data ISO del giorno, inserita dal codice
    tool_calls: list  # voci voce_tool_call degli strumenti realmente eseguiti
    risultati_cerca: list  # dict dei risultati di cerca_luoghi senza errore
    risposta: str  # testo finale per l'utente
    messaggi_riassunti: int  # messaggi iniziali coperti dal riassunto


def log(nodo: str, testo: str) -> None:
    # Una riga su stderr per nodo, es. "[strumenti] nome=meteo esito=ok durata_ms=12"
    print(f"[{nodo}] {testo}", file=sys.stderr, flush=True)


def _ultimo_ai(messaggi: list) -> AIMessage | None:
    # Ultimo messaggio del modello nella cronologia
    for m in reversed(messaggi):
        if isinstance(m, AIMessage):
            return m
    return None


def _testo(messaggio) -> str:
    # Testo di un messaggio, anche se il contenuto è una lista di blocchi
    contenuto = messaggio.content if messaggio is not None else ""
    if isinstance(contenuto, list):
        contenuto = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenuto)
    return (contenuto or "").strip()


def _errore_argomenti(messaggio: str) -> dict:
    # Risultato d'errore per strumento sconosciuto o argomenti non validi
    return {"errore": ARGOMENTO_NON_VALIDO, "messaggio": messaggio}


def _valori_iniziali(stato: State) -> dict:
    # Campi per-domanda azzerati se assenti nell'input (l'uscita ha sempre tool_calls, risposta, ...)
    iniziali = {"steps": 0, "revisioni": 0, "tool_calls": [], "risultati_cerca": [], "risposta": "",
                "riassunto": "", "messaggi_riassunti": 0, "argomento": "", "motivo": ""}
    return {k: v for k, v in iniziali.items() if k not in stato}


def build_graph(llm, router_llm, revisore_llm, riassunto_llm, strumenti: list, impostazioni: Impostazioni):
    # Costruisce e compila il grafo; strumenti = lista di BaseTool (vuota = server MCP non disponibile)
    per_nome = {s.name: s for s in strumenti}
    modello_con_strumenti = llm.bind_tools(strumenti) if strumenti else llm

    async def nodo_riassunto(stato: State) -> dict:
        # Primo nodo: inizializza i campi della domanda (riassunto vero nel Task 15)
        return _valori_iniziali(stato)

    async def nodo_router(stato: State) -> dict:
        # Passante finché non è implementato (Task 13)
        return {}

    async def nodo_modello(stato: State) -> dict:
        # Chiama il modello con system prompt (regole, data, riassunto) e cronologia
        oggi = date.fromisoformat(stato["oggi"])
        sistema = SystemMessage(costruisci_system_prompt(oggi, stato.get("riassunto", ""), bool(strumenti)))
        risposta = await modello_con_strumenti.ainvoke([sistema] + list(stato["messages"]))
        return {"messages": [risposta]}

    async def nodo_strumenti(stato: State) -> dict:
        # Esegue le tool_call dell'ultimo messaggio; ogni errore diventa un risultato per il modello
        richiesta = _ultimo_ai(stato["messages"])
        nuovi, voci, cerca = [], list(stato.get("tool_calls", [])), list(stato.get("risultati_cerca", []))
        for chiamata in richiesta.tool_calls:
            nome, argomenti = chiamata["name"], chiamata.get("args") or {}
            inizio = time.monotonic()
            strumento = per_nome.get(nome)
            if strumento is None:
                risultato = _errore_argomenti(f"Strumento sconosciuto: '{nome}'. Disponibili: {', '.join(per_nome)}.")
            else:
                try:
                    risultato = analizza_risultato(await strumento.ainvoke(argomenti))
                except Exception as e:  # argomenti mancanti o non validi, errori del trasporto
                    risultato = _errore_argomenti(f"Chiamata a {nome} non valida: {str(e)[:300]}")
            durata = int((time.monotonic() - inizio) * 1000)
            voci.append(voce_tool_call(nome, argomenti, risultato, durata))
            if nome == "cerca_luoghi" and esito(risultato) == "ok":
                cerca.append(risultato)
            log("strumenti", f"nome={nome} esito={esito(risultato)} durata_ms={durata}")
            nuovi.append(ToolMessage(content=json.dumps(risultato, ensure_ascii=False),
                                     tool_call_id=chiamata["id"], name=nome))
        return {"messages": nuovi, "tool_calls": voci, "risultati_cerca": cerca,
                "steps": stato.get("steps", 0) + 1}

    async def nodo_limite(stato: State) -> dict:
        # Limite di passaggi raggiunto: testo fisso con gli strumenti eseguiti e il loro esito
        voci = stato.get("tool_calls", [])
        elenco = ", ".join(f"{v['nome']} → {v['esito']}" for v in voci) or "nessuno"
        log("grafo", f"limite di {impostazioni.max_iterazioni} passaggi raggiunto")
        return {"risposta": TESTO_LIMITE.format(max=impostazioni.max_iterazioni, elenco=elenco)}

    async def nodo_revisore(stato: State) -> dict:
        # Passante finché non è implementato (Task 14)
        return {}

    async def nodo_pulizia(stato: State) -> dict:
        # Risposta finale e rimozione dei messaggi del revisore e delle bozze rifiutate
        messaggi = list(stato["messages"])
        da_togliere = []
        for i, m in enumerate(messaggi):
            if isinstance(m, HumanMessage) and m.name == "revisore":
                da_togliere.append(m)
                # la bozza rifiutata è l'AIMessage che precede l'indicazione del revisore
                if i > 0 and isinstance(messaggi[i - 1], AIMessage) and not messaggi[i - 1].tool_calls:
                    da_togliere.append(messaggi[i - 1])
        aggiornamento = {"messages": [RemoveMessage(id=m.id) for m in da_togliere if m.id]}
        if not stato.get("risposta"):
            testo = _testo(_ultimo_ai(messaggi))
            if not testo:
                log("grafo", "risposta vuota del modello")
            aggiornamento["risposta"] = testo or TESTO_RISPOSTA_VUOTA
        return aggiornamento

    def dopo_router(stato: State) -> str:
        # In ambito → modello (il rifiuto arriva con il Task 13)
        return "modello"

    def dopo_modello(stato: State) -> str:
        # Strumenti, limite, pulizia (risposta vuota) o revisore secondo l'ultima risposta
        ultimo = _ultimo_ai(stato["messages"])
        if ultimo is not None and ultimo.tool_calls:
            return "strumenti" if stato.get("steps", 0) < impostazioni.max_iterazioni else "limite"
        if not _testo(ultimo):
            return "pulizia"
        return "revisore" if impostazioni.revisore_attivo else "pulizia"

    def dopo_revisore(stato: State) -> str:
        # Torna al modello se il revisore ha aggiunto un'indicazione, altrimenti pulizia
        ultimo = stato["messages"][-1] if stato["messages"] else None
        return "modello" if isinstance(ultimo, HumanMessage) and ultimo.name == "revisore" else "pulizia"

    g = StateGraph(State)
    g.add_node("riassunto", nodo_riassunto)
    g.add_node("router", nodo_router)
    g.add_node("modello", nodo_modello)
    g.add_node("strumenti", nodo_strumenti)
    g.add_node("limite", nodo_limite)
    g.add_node("revisore", nodo_revisore)
    g.add_node("pulizia", nodo_pulizia)
    g.add_edge(START, "riassunto")
    g.add_edge("riassunto", "router")
    g.add_conditional_edges("router", dopo_router, ["modello"])
    g.add_conditional_edges("modello", dopo_modello, ["strumenti", "limite", "pulizia", "revisore"])
    g.add_edge("strumenti", "modello")
    g.add_conditional_edges("revisore", dopo_revisore, ["modello", "pulizia"])
    g.add_edge("limite", "pulizia")
    g.add_edge("pulizia", END)
    return g.compile()
