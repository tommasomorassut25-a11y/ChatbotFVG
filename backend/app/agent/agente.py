# Funzione d'ingresso dell'agente (contratto con il backend, spec §6.2): rispondi().
# Sincrona: va chiamata da un endpoint FastAPI `def` (threadpool) o con run_in_threadpool, non da una `async def`.
import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import openai
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent.adattatore_mcp import carica_strumenti
from app.agent.config import Impostazioni, carica_impostazioni
from app.agent.graph import build_graph, log
from app.agent.llm import build_llm
from app.agent.uscita import (analizza_risultato, citazioni_non_valide, dati_non_trovati, fatti_critici_non_citati,
                              raccogli_fonti)

# Messaggi d'errore leggibili (restituiti in `error` e in `content`)
ERRORE_CONNESSIONE = "LM Studio non raggiungibile: verificare che il server sia avviato su LLM_BASE_URL."
ERRORE_TIMEOUT = "Timeout del modello: LM Studio non ha risposto in tempo (LLM_TIMEOUT_S)."
ERRORE_TIMEOUT_TOTALE = ("L'assistente non ha risposto entro {secondi:g} secondi (AGENT_TIMEOUT_TOTALE_S): "
                         "riprovare o semplificare la domanda.")
ERRORE_400 = ("Richiesta rifiutata dal modello (HTTP 400): verificare il modello caricato "
              "e la Context Length (≥ 16384).")
ERRORE_HTTP = ("LM Studio ha risposto con HTTP {codice}: verificare che LLM_MODEL corrisponda a un modello "
               "caricato (GET /v1/models).")
ERRORE_INTERNO = "Errore interno dell'agente ({tipo}): dettagli nel log del backend."
ERRORE_EVENT_LOOP = ("rispondi() è stata chiamata dentro un event loop attivo: va chiamata da un endpoint def "
                     "di FastAPI o con run_in_threadpool.")


class ScadenzaTotale(Exception):
    # Domanda interrotta perché ha superato AGENT_TIMEOUT_TOTALE_S (distinta da un TimeoutError interno)
    pass


async def _con_scadenza(coro, secondi: float):
    # Esegue `coro` entro `secondi`: allo scadere viene annullata (client HTTP e sessioni MCP chiusi) e si
    # solleva ScadenzaTotale; un TimeoutError nato dentro `coro` prima della scadenza resta un TimeoutError
    limite = None
    try:
        async with asyncio.timeout(secondi) as limite:
            return await coro
    except TimeoutError:
        if limite is not None and limite.expired():
            raise ScadenzaTotale from None
        raise


def _oggi(fuso: str) -> date:
    # Data di oggi nel fuso FUSO_ORARIO (il container può essere in UTC); fuso sconosciuto → data locale
    try:
        return datetime.now(ZoneInfo(fuso)).date()
    except (ZoneInfoNotFoundError, ValueError):
        log("agente", f"FUSO_ORARIO '{fuso}' non trovato, si usa la data locale")
        return date.today()


def _normalizza_riassunto(riassunto, messaggi_riassunti) -> tuple[str, int]:
    # Riassunto in ingresso valido solo se testo non vuoto con un intero > 0 (es. colonna DB nulla → ignorato)
    if (not isinstance(riassunto, str) or not riassunto.strip() or isinstance(messaggi_riassunti, bool)
            or not isinstance(messaggi_riassunti, int) or messaggi_riassunti <= 0):
        return "", 0
    return riassunto, messaggi_riassunti


# INTEGRAZIONE-RAG[gg-2]: aggiungere qui `filtri_proposti` (dall'ultima ricerca da affinare) (docs/INTEGRAZIONE-RAG.md).
# INTEGRAZIONE-RAG[Tom-1]: le chiavi diagnostiche nuove vanno salvate con il messaggio dell'assistente (docs/INTEGRAZIONE-RAG.md).
def _uscita(content: str, riassunto: str | None, messaggi_riassunti: int, error: str | None = None,
            sources: list | None = None, tool_calls: list | None = None,
            citazioni: list | None = None, dati: list | None = None, fatti: list | None = None,
            filtri_proposti: list | None = None) -> dict:
    # Ritorno di rispondi() con le chiavi esatte del contratto; citazioni_non_valide, dati_non_trovati e
    # fatti_critici_non_citati sono solo diagnostica (fedeltà ai documenti, regole esatte);
    # filtri_proposti: scelte (località, poi sezione) da mostrare all'utente quando la ricerca va affinata
    return {"content": content, "sources": sources or [], "tool_calls": tool_calls or [], "error": error,
            "riassunto": riassunto or None, "messaggi_riassunti": messaggi_riassunti,
            "citazioni_non_valide": citazioni or [], "dati_non_trovati": dati or [],
            "fatti_critici_non_citati": fatti or [], "filtri_proposti": filtri_proposti or []}


def _filtri_proposti(messaggi: list) -> list:
    # filtri_proposti dell'ultima ricerca cerca_luoghi della domanda: da `affinamento` se va affinata,
    # dal primo livello se è un errore (nessun_risultato, limite_affinamento); altrimenti nessuno
    ultimo = next((m for m in reversed(messaggi) if isinstance(m, ToolMessage) and m.name == "cerca_luoghi"), None)
    if ultimo is None:
        return []
    risultato = analizza_risultato(ultimo.content)
    affinamento = risultato.get("affinamento")
    if isinstance(affinamento, dict) and affinamento.get("necessario"):
        filtri = affinamento.get("filtri_proposti")
    elif risultato.get("errore"):
        filtri = risultato.get("filtri_proposti")
    else:
        filtri = None
    return filtri if isinstance(filtri, list) else []


def _converti(messaggi) -> list:
    # Cronologia del backend → messaggi LangChain; ValueError con il motivo se non valida
    if not isinstance(messaggi, list) or not messaggi:
        raise ValueError("serve almeno un messaggio")
    convertiti = []
    for i, m in enumerate(messaggi):
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError(f"messaggio {i} senza role user/assistant o content testuale")
        convertiti.append(HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]))
    if not isinstance(convertiti[-1], HumanMessage):
        raise ValueError("l'ultimo messaggio deve essere dell'utente")
    return convertiti


async def _esegui(messaggi: list, riassunto: str, messaggi_riassunti: int, impostazioni: Impostazioni,
                  llm_factory, caricatore_strumenti) -> dict:
    # Carica gli strumenti, costruisce il grafo con quattro LLM e lo esegue sulla domanda.
    # Un solo client HTTP per domanda, creato in questo event loop e chiuso alla fine (vedi llm.py).
    strumenti = await caricatore_strumenti(impostazioni.mcp_server_url)
    async with httpx.AsyncClient(timeout=impostazioni.llm_timeout_s) as client:
        grafo = build_graph(
            llm_factory(impostazioni, http_async_client=client),  # modello principale
            llm_factory(impostazioni, temperatura=0, http_async_client=client),  # router
            llm_factory(impostazioni, temperatura=0, http_async_client=client),  # revisore
            llm_factory(impostazioni, http_async_client=client),  # riassunto
            strumenti,
            impostazioni,
        )
        return await grafo.ainvoke({"messages": messaggi, "oggi": _oggi(impostazioni.fuso_orario).isoformat(),
                                    "riassunto": riassunto,
                                    "messaggi_riassunti": messaggi_riassunti})


def rispondi(messaggi: list[dict], riassunto: str | None = None, messaggi_riassunti: int = 0, *,
             impostazioni: Impostazioni | None = None, llm_factory=build_llm,
             caricatore_strumenti=carica_strumenti) -> dict:
    # Risposta dell'agente all'ultimo messaggio dell'utente; non solleva mai eccezioni.
    # messaggi: [{"role": "user"|"assistant", "content": str}, ...], ultimo dell'utente.
    # riassunto + messaggi_riassunti: riassunto già calcolato e numero di messaggi iniziali che copre.
    # Gli argomenti dopo * servono solo ai test.
    riassunto, messaggi_riassunti = _normalizza_riassunto(riassunto, messaggi_riassunti)
    try:
        convertiti = _converti(messaggi)
        # con un riassunto in ingresso si scartano i messaggi che copre (ne resta almeno l'ultimo)
        if messaggi_riassunti:
            convertiti = convertiti[min(messaggi_riassunti, len(convertiti) - 1):]
    except ValueError as e:
        testo = f"Cronologia non valida: {e}."
        return _uscita(testo, riassunto, messaggi_riassunti, error=testo)

    try:
        impostazioni = impostazioni or carica_impostazioni()
    except ValueError as e:
        return _uscita(str(e), riassunto, messaggi_riassunti, error=str(e))

    try:
        asyncio.get_running_loop()
        return _uscita(ERRORE_EVENT_LOOP, riassunto, messaggi_riassunti, error=ERRORE_EVENT_LOOP)
    except RuntimeError:
        pass  # nessun event loop attivo: si può usare asyncio.run

    try:
        stato = asyncio.run(_con_scadenza(
            _esegui(convertiti, riassunto, messaggi_riassunti, impostazioni, llm_factory, caricatore_strumenti),
            impostazioni.timeout_totale_s))
    except ScadenzaTotale:
        log("agente", f"scadenza totale di {impostazioni.timeout_totale_s:g} s raggiunta: domanda interrotta")
        errore = ERRORE_TIMEOUT_TOTALE.format(secondi=impostazioni.timeout_totale_s)
    except openai.APITimeoutError:  # sottoclasse di APIConnectionError: va controllata prima
        errore = ERRORE_TIMEOUT
    except openai.APIConnectionError:
        errore = ERRORE_CONNESSIONE
    except openai.BadRequestError:
        errore = ERRORE_400
    except openai.APIStatusError as e:  # altri codici HTTP (401, 404, 5xx): di solito modello non caricato
        errore = ERRORE_HTTP.format(codice=e.status_code)
    except Exception as e:
        # dettaglio solo nel log (può contenere URL interni); all'utente il tipo dell'errore
        log("agente", f"errore interno: {type(e).__name__}: {str(e)[:300]}")
        errore = ERRORE_INTERNO.format(tipo=type(e).__name__)
    else:
        cerca = stato.get("risultati_cerca", [])
        citazioni = citazioni_non_valide(stato["risposta"], cerca)
        if citazioni:
            log("agente", f"citazioni senza passaggio restituito: {citazioni}")
        dati = dati_non_trovati(stato["risposta"], cerca)
        if dati:
            log("agente", f"dati puntuali non trovati nei passaggi: {dati}")
        fatti = fatti_critici_non_citati(stato["risposta"], cerca)
        if fatti:
            log("agente", f"fatti critici non citati testualmente: {fatti}")
        return _uscita(stato["risposta"], stato.get("riassunto"), stato.get("messaggi_riassunti", 0),
                       sources=raccogli_fonti(cerca, stato["risposta"]),
                       tool_calls=stato.get("tool_calls", []), citazioni=citazioni, dati=dati, fatti=fatti,
                       filtri_proposti=_filtri_proposti(stato.get("messages", [])))
    return _uscita(errore, riassunto, messaggi_riassunti, error=errore)
