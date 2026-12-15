# Grafo LangGraph dell'agente (spec §6.3–6.6), scritto a mano:
# riassunto → router → (rifiuto | non disponibile | modello ⇄ strumenti → limite / revisore → pulizia).
import json
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timezone
from typing import Annotated, Literal, TypedDict

import openai
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import ToolException
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, ValidationError

from app.agent.config import Impostazioni
from app.agent.prompts import carica_ambito, costruisci_system_prompt, prompt_riassunto
from app.agent.uscita import analizza_risultato, esito, voce_tool_call

# Codice d'errore per strumenti sconosciuti o argomenti non validi (come nel server MCP)
ARGOMENTO_NON_VALIDO = "argomento_non_valido"
# Codice per le eccezioni durante l'esecuzione di uno strumento (es. server MCP caduto), spec §6.2
ECCEZIONE_STRUMENTO = "eccezione"
# Ricerca non eseguita perché l'affinamento della domanda è già stato tentato (INTEGRAZIONE-RAG gg-3)
LIMITE_AFFINAMENTO = "limite_affinamento"
# Ricerche con affinamento.necessario ammesse per località in una domanda: la prima più un solo affinamento
MAX_RICERCHE_DA_AFFINARE = 2
# Sezione Wikivoyage dedotta dalle parole della domanda quando il modello non la passa a cerca_luoghi
# (senza sezione la ricerca non può essere accettata). Inizi di parola, senza accenti; vince la prima riga
# che corrisponde. I nomi devono essere quelli esatti di SEZIONI_CORPUS (verificato da un test).
SEZIONI_DA_PAROLE = (
    ("Dove mangiare", ("mangia", "ristorant", "trattori", "osteri", "pranz", "cena", "cenare", "cucin", "piatt")),
    ("Dove alloggiare", ("dormi", "allogg", "hotel", "albergh", "campegg", "pernott")),
    ("Come arrivare", ("arriva", "raggiung", "treno", "treni", "aereo", "aeroport", "stazion")),
    ("Come spostarsi", ("spostar", "spostam", "parchegg", "bici")),
    ("Eventi e feste", ("event", "festa", "feste", "festival", "sagr", "carneval", "concert")),
    ("Acquisti", ("acquist", "comprar", "negoz", "mercat", "souvenir")),
    ("Come divertirsi", ("divert", "discotec", "notturn")),
    ("Sicurezza", ("sicur", "pericol")),
    ("Nei dintorni", ("dintorn",)),
    ("Cosa fare", ("fare", "escursion", "sentier", "sciare", "attivita", "spiagg", "nuotar")),
    ("Cosa vedere", ("veder", "visita", "museo", "musei", "monument", "chies", "castell", "duomo", "attrazion")),
)
# Server del modello giù o lento: nessun secondo tentativo nei nodi ausiliari, l'errore va a rispondi()
# (il secondo tentativo serve per un output malformato, non per un server che non risponde)
ERRORI_SERVER_MODELLO = (openai.APITimeoutError, openai.APIConnectionError)

# Testi fissi costruiti dal codice (nessuna nuova chiamata al modello, quindi nessun dato inventato)
TESTO_LIMITE = ("Ho raggiunto il limite di {max} passaggi con gli strumenti per questa domanda. "
                "Strumenti eseguiti: {elenco}. Prova a dividere la domanda o a precisarla.")
TESTO_SERVIZI_NON_DISPONIBILI = ("I servizi di meteo, ricerca dei luoghi e distanze non sono disponibili in questo "
                                 "momento, quindi non posso rispondere a questa domanda. Riprova più tardi; ricorda che "
                                 "posso aiutarti solo con località del Friuli Venezia Giulia.")
# Argomenti del router che senza strumenti non hanno risposta possibile → testo fisso (spec §6.6, C2)
ARGOMENTI_CON_STRUMENTI = ("meteo", "luoghi", "distanze")
TESTO_RISPOSTA_VUOTA = "Il modello non ha prodotto una risposta (risposta vuota). Riprova o riformula la domanda."


class DecisioneRouter(BaseModel):
    # Uscita strutturata del router: prima il motivo, poi l'argomento (l'ordine aiuta il modello piccolo)
    motivo: str = Field(description="Breve motivo della classificazione")
    argomento: Literal["meteo", "luoghi", "itinerario", "distanze", "fuori"] = Field(
        description="Argomento dell'ultimo messaggio dell'utente; 'fuori' solo se non riguarda viaggi in FVG")


class DecisioneRevisore(BaseModel):
    # Uscita strutturata del revisore: prima il motivo, poi il giudizio
    motivo: str = Field(description="Breve motivo: cosa manca o perché la risposta va bene")
    coerente: bool = Field(description="true se la risposta copre tutte le parti della domanda e resta in tema")


# Istruzioni del revisore: controlla solo completezza e tema, non la verità dei dati
PROMPT_REVISORE = (
    "Controlli la risposta di un assistente di viaggio per il Friuli Venezia Giulia. "
    "Ricevi solo la domanda dell'utente e la risposta proposta. "
    "La risposta è coerente se copre tutte le parti della domanda e non devia dal tema. "
    "Non verificare se i dati sono veri. Saluti brevi, richieste di chiarimento ed errori dichiarati "
    "(es. meteo non disponibile, località non coperta) sono coerenti."
)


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


def _sezione_dalla_domanda(domanda: str) -> str:
    # Prima sezione di SEZIONI_DA_PAROLE con una parola della domanda che inizia come una delle sue; "" se nessuna
    senza_accenti = "".join(c for c in unicodedata.normalize("NFKD", domanda) if not unicodedata.combining(c))
    parole = re.findall(r"[a-z]+", senza_accenti.lower())
    for sezione, inizi in SEZIONI_DA_PAROLE:
        if any(p.startswith(inizi) for p in parole):
            return sezione
    return ""


def _chiave_localita(nome: str) -> str:
    # Forma di confronto del nome di una località
    return (nome or "").strip().casefold()


def _da_affinare(voci: list[dict], cerca: list[dict], localita: str) -> list[dict]:
    # Risultati di cerca_luoghi della domanda che chiedono un affinamento per `localita`. Una ricerca conta
    # per la località passata come argomento; senza località, per quelle dei suoi filtri_proposti.
    # `cerca` contiene, nell'ordine, i risultati delle voci cerca_luoghi con esito ok.
    voci_ok = [v for v in voci if v["nome"] == "cerca_luoghi" and v["esito"] == "ok"]
    trovati = []
    for voce, risultato in zip(voci_ok, cerca):
        affinamento = risultato.get("affinamento")
        if not (isinstance(affinamento, dict) and affinamento.get("necessario")):
            continue
        argomento = _chiave_localita(voce["argomenti"].get("localita", ""))
        chiavi = {argomento} if argomento else {
            _chiave_localita(f.get("localita", "")) for f in affinamento.get("filtri_proposti") or []
            if isinstance(f, dict)}
        if _chiave_localita(localita) in chiavi:
            trovati.append(risultato)
    return trovati


def _limite_affinamento(da_affinare: list[dict]) -> dict:
    # Risultato al posto di una ricerca oltre il limite: niente nuova ricerca, l'utente sceglie tra i filtri
    return {"errore": LIMITE_AFFINAMENTO,
            "messaggio": "Hai già ripetuto la ricerca una volta: non cercare ancora. Di' all'utente cosa non hai "
                         "trovato, non inventare, e proponigli le scelte di filtri_proposti (località, poi sezione) "
                         "perché scelga lui.",
            "filtri_proposti": da_affinare[-1]["affinamento"].get("filtri_proposti") or []}


def _con_citazioni(risultato: dict) -> dict:
    # Copia del risultato di cerca_luoghi per il modello: ogni passaggio con l'etichetta da citare
    # ("Località, Sezione"), così il modello cita il documento e non il nome dello strumento.
    # Le fonti per l'utente restano costruite dal risultato originale (uscita.raccogli_fonti).
    passaggi = risultato.get("risultati")
    if not isinstance(passaggi, list):
        return risultato
    con_etichetta = [{**p, "cita_come": f"{p['localita']}, {p['sezione']}"}
                     if isinstance(p, dict) and p.get("localita") and p.get("sezione") else p for p in passaggi]
    return {**risultato, "risultati": con_etichetta}


def _trascrizione_completa(messaggi: list) -> str:
    # Trascrizione per il riassunto: utente, assistente e risultati degli strumenti (es. meteo già ottenuto)
    righe = []
    for m in messaggi:
        if isinstance(m, HumanMessage) and m.name != "revisore":
            righe.append(f"Utente: {_testo(m)}")
        elif isinstance(m, AIMessage) and _testo(m):
            righe.append(f"Assistente: {_testo(m)}")
        elif isinstance(m, ToolMessage):
            righe.append(f"Strumento {m.name}: {_testo(m)}")
    return "\n".join(righe)


def _taglio_riassunto(messaggi: list, recenti: int) -> int:
    # Indice da cui tenere i messaggi interi: gli ultimi `recenti`, spostati indietro fino a un messaggio
    # dell'utente, così una richiesta di strumento non resta separata dal suo risultato
    taglio = max(len(messaggi) - recenti, 0)
    while taglio > 0 and not (isinstance(messaggi[taglio], HumanMessage) and messaggi[taglio].name != "revisore"):
        taglio -= 1
    return taglio


def _trascrizione(messaggi: list) -> str:
    # Conversazione recente come testo (utente/assistente), senza messaggi degli strumenti
    righe = []
    for m in messaggi:
        if isinstance(m, HumanMessage) and m.name != "revisore":
            righe.append(f"Utente: {_testo(m)}")
        elif isinstance(m, AIMessage) and _testo(m):
            righe.append(f"Assistente: {_testo(m)}")
    return "\n".join(righe)


def _prompt_router(ambito: dict, riassunto: str) -> str:
    # Istruzioni del router: ambito, argomenti ammessi, esempi; non sceglie strumenti
    testo = (
        f"Classifica l'ultimo messaggio dell'utente per un assistente con questo ambito: {ambito['descrizione']}\n"
        "Argomenti ammessi:\n" + "\n".join(f"- {p}: {s}" for p, s in ambito["significati"].items()) + "\n"
        "Usa 'fuori' solo se la richiesta è chiaramente fuori ambito; nel dubbio scegli un argomento di viaggio. "
        "Una domanda che si riferisce alla conversazione di viaggio in corso non è 'fuori'. "
        "Non decidere se una località è in Friuli Venezia Giulia e non scegliere strumenti.\n"
        f"Esempi in ambito: {' | '.join(ambito['esempi_in_ambito'])}\n"
        f"Esempi fuori ambito (fuori): {' | '.join(ambito['esempi_fuori_ambito'])}"
    )
    if riassunto:
        testo += f"\nRiassunto della conversazione precedente: {riassunto}"
    return testo


# Varianti singolare/plurale accettate nella risposta del secondo tentativo, oltre agli argomenti stessi
VARIANTI_ROUTER = {"luogo": "luoghi", "itinerari": "itinerario", "distanza": "distanze"}


def _argomento_dal_testo(testo: str, ambito: dict) -> str | None:
    # Primo argomento riconosciuto nel testo (argomento o sua variante); None se nessuno
    corrispondenze = {**VARIANTI_ROUTER, **{a: a for a in ambito["argomenti"]}}
    parole = re.findall(r"[a-zà-ù_]+", testo.lower())
    return next((corrispondenze[p] for p in parole if p in corrispondenze), None)


def _si_no_dal_testo(testo: str) -> bool | None:
    # Secondo tentativo del revisore: True per "sì"/"si", False per "no"; None se nessuna delle due
    for parola in re.findall(r"[a-zà-ù]+", testo.lower()):
        if parola in ("sì", "si"):
            return True
        if parola == "no":
            return False
    return None


def _ultima_domanda(messaggi: list) -> str:
    # Testo dell'ultimo messaggio dell'utente (escluse le indicazioni del revisore)
    for m in reversed(messaggi):
        if isinstance(m, HumanMessage) and m.name != "revisore":
            return _testo(m)
    return ""


def _valori_iniziali(stato: State) -> dict:
    # Campi per-domanda azzerati se assenti nell'input (l'uscita ha sempre tool_calls, risposta, ...)
    iniziali = {"steps": 0, "revisioni": 0, "tool_calls": [], "risultati_cerca": [], "risposta": "",
                "riassunto": "", "messaggi_riassunti": 0, "argomento": "", "motivo": ""}
    return {k: v for k, v in iniziali.items() if k not in stato}


def build_graph(llm, router_llm, revisore_llm, riassunto_llm, strumenti: list, impostazioni: Impostazioni):
    # Costruisce e compila il grafo; strumenti = lista di BaseTool (vuota = server MCP non disponibile)
    per_nome = {s.name: s for s in strumenti}
    modello_con_strumenti = llm.bind_tools(strumenti) if strumenti else llm
    router_strutturato = router_llm.with_structured_output(DecisioneRouter, method="json_schema")
    revisore_strutturato = revisore_llm.with_structured_output(DecisioneRevisore, method="json_schema")
    ambito = carica_ambito()

    async def nodo_riassunto(stato: State) -> dict:
        # Primo nodo: inizializza i campi della domanda; oltre SOGLIA_RIASSUNTO riassume i messaggi vecchi,
        # tiene interi gli ultimi MESSAGGI_RECENTI e li toglie dallo stato. Errore → cronologia intera.
        iniziali = _valori_iniziali(stato)
        messaggi = list(stato["messages"])
        if not impostazioni.riassunto_attivo or len(messaggi) <= impostazioni.soglia_riassunto:
            return iniziali
        taglio = _taglio_riassunto(messaggi, impostazioni.messaggi_recenti)
        vecchi = messaggi[:taglio]
        if not vecchi:
            return iniziali
        precedente = stato.get("riassunto", "")
        richiesta = HumanMessage(
            (f"Riassunto precedente:\n{precedente}\n\n" if precedente else "")
            + f"Conversazione da riassumere:\n{_trascrizione_completa(vecchi)}"
        )
        oggi = date.fromisoformat(stato["oggi"])
        sistema = SystemMessage(prompt_riassunto(oggi, impostazioni.riassunto_max_parole))
        try:
            nuovo = _testo(await riassunto_llm.ainvoke([sistema, richiesta]))
        except ERRORI_SERVER_MODELLO:
            raise
        except Exception as e:
            log("riassunto", f"errore, si usa la cronologia intera: {str(e)[:200]}")
            return iniziali
        if not nuovo:
            log("riassunto", "riassunto vuoto, si usa la cronologia intera")
            return iniziali
        log("riassunto", f"riassunti {len(vecchi)} messaggi, tenuti {len(messaggi) - taglio}")
        return {**iniziali, "riassunto": nuovo,
                "messages": [RemoveMessage(id=m.id) for m in vecchi],
                "messaggi_riassunti": stato.get("messaggi_riassunti", 0) + len(vecchi)}

    async def nodo_router(stato: State) -> dict:
        # Classifica l'argomento: 1) output strutturato; 2) se fallisce, una parola in testo semplice;
        # 3) se fallisce anche questo, in ambito: il modello ha comunque FRASE_FUORI_AMBITO nel prompt
        recenti = list(stato["messages"])[-impostazioni.messaggi_recenti:]
        sistema = SystemMessage(_prompt_router(ambito, stato.get("riassunto", "")))
        conversazione = HumanMessage(f"Conversazione recente:\n{_trascrizione(recenti)}")
        try:
            decisione = await router_strutturato.ainvoke([sistema, conversazione])
            if isinstance(decisione, DecisioneRouter):
                log("router", f"argomento={decisione.argomento} motivo={decisione.motivo}")
                return {"argomento": decisione.argomento, "motivo": decisione.motivo}
            log("router", "output strutturato non valido, secondo tentativo in testo semplice")
        except ERRORI_SERVER_MODELLO:
            raise
        except Exception as e:
            log("router", f"output strutturato fallito ({str(e)[:200]}), secondo tentativo in testo semplice")

        # Secondo tentativo: una sola parola, letta dal codice
        richiesta = HumanMessage(
            f"{conversazione.content}\n\nRispondi con una sola parola tra: {', '.join(ambito['argomenti'])}."
        )
        try:
            argomento = _argomento_dal_testo(_testo(await router_llm.ainvoke([sistema, richiesta])), ambito)
        except ERRORI_SERVER_MODELLO:
            raise
        except Exception as e:
            log("router", f"secondo tentativo fallito ({str(e)[:200]}), si prosegue con la regola nel prompt")
            return {"argomento": "", "motivo": "router non disponibile"}
        if argomento is None:
            log("router", "secondo tentativo senza argomento valido, si prosegue con la regola nel prompt")
            return {"argomento": "", "motivo": "output del router non valido"}
        log("router", f"argomento={argomento} motivo=secondo tentativo")
        return {"argomento": argomento, "motivo": "secondo tentativo in testo semplice"}

    async def nodo_rifiuto(stato: State) -> dict:
        # Fuori ambito: risposta fissa con il motivo, senza chiamare il modello
        return {"risposta": ambito["rifiuto"]}

    async def nodo_non_disponibile(stato: State) -> dict:
        # Server MCP non disponibile e domanda che richiede strumenti: testo fisso, senza chiamare il modello
        log("router", "servizi non disponibili, risposta fissa")
        return {"risposta": TESTO_SERVIZI_NON_DISPONIBILI}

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
            # INTEGRAZIONE-RAG[gg-3]: imporre qui al massimo 1 affinamento per domanda (oggi è solo nel testo) (docs/INTEGRAZIONE-RAG.md).
            nome, argomenti = chiamata["name"], chiamata.get("args") or {}
            domanda = _ultima_domanda(stato["messages"])
            if nome == "cerca_luoghi" and argomenti.get("query") and domanda.strip():
                # Il modello piccolo passa spesso parole chiave: con la domanda intera i punteggi sono più alti
                # (misurato il 2026-12-12: +0,07–0,17); località e sezione restano quelle scelte dal modello
                argomenti = {**argomenti, "query": domanda}
                if not str(argomenti.get("sezione") or "").strip():
                    # Senza sezione la ricerca non può essere accettata: la si deduce dalle parole della domanda
                    sezione = _sezione_dalla_domanda(domanda)
                    if sezione:
                        argomenti = {**argomenti, "sezione": sezione}
            eseguita_il = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            inizio = time.monotonic()
            strumento = per_nome.get(nome)
            da_affinare = (_da_affinare(voci, cerca, argomenti.get("localita", ""))
                           if nome == "cerca_luoghi" else [])
            if len(da_affinare) >= MAX_RICERCHE_DA_AFFINARE:
                risultato = _limite_affinamento(da_affinare)
            elif strumento is None:
                risultato = _errore_argomenti(f"Strumento sconosciuto: '{nome}'. Disponibili: {', '.join(per_nome)}.")
            else:
                try:
                    risultato = analizza_risultato(await strumento.ainvoke(argomenti))
                except (ValidationError, ToolException) as e:  # argomenti mancanti o rifiutati dal server MCP
                    risultato = _errore_argomenti(f"Chiamata a {nome} non valida: {str(e)[:300]}")
                except Exception as e:  # errori del trasporto (es. server MCP caduto a metà turno)
                    risultato = {"errore": ECCEZIONE_STRUMENTO,
                                 "messaggio": f"Errore durante l'esecuzione di {nome}: servizio non disponibile "
                                              f"({type(e).__name__}). Non riprovare con altri argomenti."}
            durata = int((time.monotonic() - inizio) * 1000)
            voce = voce_tool_call(nome, argomenti, risultato, durata, chiamata.get("id"), eseguita_il)
            voci.append(voce)
            if nome == "cerca_luoghi" and esito(risultato) == "ok":
                cerca.append(risultato)
            log("strumenti", f"id={voce['id']} nome={nome} esito={esito(risultato)} durata_ms={durata}")
            per_modello = _con_citazioni(risultato) if nome == "cerca_luoghi" else risultato
            nuovi.append(ToolMessage(content=json.dumps(per_modello, ensure_ascii=False),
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
        # Controlla che la bozza copra la domanda: 1) output strutturato; 2) "sì"/"no" in testo semplice;
        # 3) se fallisce anche questo, bozza approvata. Massimo MAX_REVISIONI riscritture.
        if stato.get("revisioni", 0) >= impostazioni.max_revisioni:
            log("revisore", "numero massimo di revisioni raggiunto, bozza accettata")
            return {}
        sistema = SystemMessage(PROMPT_REVISORE)
        coppia = HumanMessage(f"Domanda dell'utente:\n{_ultima_domanda(stato['messages'])}\n\n"
                              f"Risposta proposta:\n{_testo(_ultimo_ai(stato['messages']))}")
        coerente, motivo = None, ""
        try:
            decisione = await revisore_strutturato.ainvoke([sistema, coppia])
            if isinstance(decisione, DecisioneRevisore):
                coerente, motivo = decisione.coerente, decisione.motivo
            else:
                log("revisore", "output strutturato non valido, secondo tentativo in testo semplice")
        except ERRORI_SERVER_MODELLO:
            raise
        except Exception as e:
            log("revisore", f"output strutturato fallito ({str(e)[:200]}), secondo tentativo in testo semplice")

        if coerente is None:
            # Secondo tentativo: una sola parola, letta dal codice
            domanda = HumanMessage(f"{coppia.content}\n\nRispondi con una sola parola: sì se la risposta copre "
                                   "tutte le parti della domanda e resta in tema, no altrimenti.")
            try:
                coerente = _si_no_dal_testo(_testo(await revisore_llm.ainvoke([sistema, domanda])))
            except ERRORI_SERVER_MODELLO:
                raise
            except Exception as e:
                log("revisore", f"secondo tentativo fallito ({str(e)[:200]}), bozza approvata")
                return {}
            if coerente is None:
                log("revisore", "secondo tentativo senza sì/no, bozza approvata")
                return {}
            motivo = "la risposta non copre tutte le parti della domanda o devia dal tema"

        log("revisore", f"coerente={coerente} motivo={motivo}")
        if coerente:
            return {}
        indicazione = HumanMessage(f"Revisione: {motivo}. Riscrivi la risposta completa per l'utente.",
                                   name="revisore")
        return {"messages": [indicazione], "revisioni": stato.get("revisioni", 0) + 1}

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
            bozze = [_testo(m) for m in da_togliere if isinstance(m, AIMessage) and _testo(m)]
            if not testo and bozze:
                # riscrittura vuota dopo il revisore: meglio la bozza rifiutata che nessuna risposta
                log("grafo", "riscrittura vuota, si consegna la bozza precedente")
                testo = bozze[-1]
            if not testo:
                log("grafo", "risposta vuota del modello")
            aggiornamento["risposta"] = testo or TESTO_RISPOSTA_VUOTA
        return aggiornamento

    def dopo_router(stato: State) -> str:
        # "fuori" → rifiuto; senza strumenti meteo/luoghi/distanze → testo fisso; il resto (compreso il dubbio) → modello
        argomento = stato.get("argomento")
        if argomento == "fuori":
            return "rifiuto"
        if not strumenti and argomento in ARGOMENTI_CON_STRUMENTI:
            return "non_disponibile"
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
    g.add_node("rifiuto", nodo_rifiuto)
    g.add_node("non_disponibile", nodo_non_disponibile)
    g.add_node("modello", nodo_modello)
    g.add_node("strumenti", nodo_strumenti)
    g.add_node("limite", nodo_limite)
    g.add_node("revisore", nodo_revisore)
    g.add_node("pulizia", nodo_pulizia)
    g.add_edge(START, "riassunto")
    g.add_edge("riassunto", "router")
    g.add_conditional_edges("router", dopo_router, ["modello", "rifiuto", "non_disponibile"])
    g.add_edge("rifiuto", END)
    g.add_edge("non_disponibile", END)
    g.add_conditional_edges("modello", dopo_modello, ["strumenti", "limite", "pulizia", "revisore"])
    g.add_edge("strumenti", "modello")
    g.add_conditional_edges("revisore", dopo_revisore, ["modello", "pulizia"])
    g.add_edge("limite", "pulizia")
    g.add_edge("pulizia", END)
    return g.compile()
