# Collegamento al modello locale di LM Studio tramite API compatibile OpenAI.
import httpx
from langchain_openai import ChatOpenAI

from app.agent.config import Impostazioni


def build_llm(impostazioni: Impostazioni, temperatura: float | None = None, max_tokens: int = 8192,
              http_async_client: httpx.AsyncClient | None = None) -> ChatOpenAI:
    # ChatOpenAI verso LLM_BASE_URL; max_tokens alto perché il modello ragiona prima di rispondere
    # (con pochi token la risposta finale può restare vuota). temperatura=None → LLM_TEMPERATURE.
    # http_async_client: client della domanda in corso (rispondi lo crea e lo chiude). None → uno nuovo che
    # nessuno chiude: va bene solo per usi brevi (test, prove a mano); il backend passa sempre da rispondi().
    return ChatOpenAI(
        base_url=impostazioni.llm_base_url,
        api_key=impostazioni.llm_api_key,
        model=impostazioni.llm_model,
        temperature=impostazioni.llm_temperature if temperatura is None else temperatura,
        timeout=impostazioni.llm_timeout_s,
        max_tokens=max_tokens,
        max_retries=1,  # un solo nuovo tentativo: con LM Studio spento si risponde subito con l'errore
        # Client asincrono proprio: quello predefinito di langchain-openai è condiviso da tutto il processo
        # e le sue connessioni restano legate al primo event loop. Ogni rispondi() usa un asyncio.run nuovo,
        # quindi con il client condiviso la prima richiesta di ogni domanda falliva ("Event loop is closed").
        http_async_client=http_async_client or httpx.AsyncClient(timeout=impostazioni.llm_timeout_s),
    )
