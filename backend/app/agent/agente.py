# Funzione d'ingresso dell'agente (contratto con il backend, spec §6.2): rispondi().
# Sincrona: va chiamata da un endpoint FastAPI `def` (threadpool) o con run_in_threadpool, non da una `async def`.
import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import openai
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.adattatore_mcp import carica_strumenti
from app.agent.config import Impostazioni, carica_impostazioni
from app.agent.graph import build_graph
from app.agent.llm import build_llm
from app.agent.uscita import raccogli_fonti

# Messaggi d'errore leggibili (restituiti in `error` e in `content`)
ERRORE_CONNESSIONE = "LM Studio non raggiungibile: verificare che il server sia avviato su LLM_BASE_URL."
ERRORE_TIMEOUT = "Timeout del modello: LM Studio non ha risposto in tempo (LLM_TIMEOUT_S)."
ERRORE_400 = ("Richiesta rifiutata dal modello (HTTP 400): verificare il modello caricato "
              "e la Context Length (≥ 16384).")
ERRORE_EVENT_LOOP = ("rispondi() è stata chiamata dentro un event loop attivo: va chiamata da un endpoint def "
                     "di FastAPI o con run_in_threadpool.")


def _oggi() -> date:
    # Data di oggi in Italia (il container può essere in UTC); senza database dei fusi → data locale
    try:
        return datetime.now(ZoneInfo("Europe/Rome")).date()
    except ZoneInfoNotFoundError:
        return date.today()


def _uscita(content: str, riassunto: str | None, messaggi_riassunti: int, error: str | None = None,
            sources: list | None = None, tool_calls: list | None = None) -> dict:
    # Ritorno di rispondi() con le chiavi esatte del contratto
    return {"content": content, "sources": sources or [], "tool_calls": tool_calls or [], "error": error,
            "riassunto": riassunto or None, "messaggi_riassunti": messaggi_riassunti}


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
        return await grafo.ainvoke({"messages": messaggi, "oggi": _oggi().isoformat(), "riassunto": riassunto,
                                    "messaggi_riassunti": messaggi_riassunti})


def rispondi(messaggi: list[dict], riassunto: str | None = None, messaggi_riassunti: int = 0, *,
             impostazioni: Impostazioni | None = None, llm_factory=build_llm,
             caricatore_strumenti=carica_strumenti) -> dict:
    # Risposta dell'agente all'ultimo messaggio dell'utente; non solleva mai eccezioni.
    # messaggi: [{"role": "user"|"assistant", "content": str}, ...], ultimo dell'utente.
    # riassunto + messaggi_riassunti: riassunto già calcolato e numero di messaggi iniziali che copre.
    # Gli argomenti dopo * servono solo ai test.
    try:
        convertiti = _converti(messaggi)
        # con un riassunto in ingresso si scartano i messaggi che copre (ne resta almeno l'ultimo)
        if riassunto and messaggi_riassunti > 0:
            convertiti = convertiti[min(messaggi_riassunti, len(convertiti) - 1):]
        else:
            riassunto, messaggi_riassunti = "", 0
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
        stato = asyncio.run(_esegui(convertiti, riassunto, messaggi_riassunti, impostazioni,
                                    llm_factory, caricatore_strumenti))
    except openai.APITimeoutError:  # sottoclasse di APIConnectionError: va controllata prima
        errore = ERRORE_TIMEOUT
    except openai.APIConnectionError:
        errore = ERRORE_CONNESSIONE
    except openai.BadRequestError:
        errore = ERRORE_400
    except ValueError as e:
        errore = str(e)
    except Exception as e:
        errore = f"Errore interno dell'agente: {type(e).__name__}: {str(e)[:200]}"
    else:
        return _uscita(stato["risposta"], stato.get("riassunto"), stato.get("messaggi_riassunti", 0),
                       sources=raccogli_fonti(stato.get("risultati_cerca", [])),
                       tool_calls=stato.get("tool_calls", []))
    return _uscita(errore, riassunto, messaggi_riassunti, error=errore)
