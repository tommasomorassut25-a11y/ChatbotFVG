# Collegamento al modello locale di LM Studio tramite API compatibile OpenAI.
from langchain_openai import ChatOpenAI

from app.agent.config import Impostazioni


def build_llm(impostazioni: Impostazioni, temperatura: float | None = None, max_tokens: int = 8192) -> ChatOpenAI:
    # ChatOpenAI verso LLM_BASE_URL; max_tokens alto perché il modello ragiona prima di rispondere
    # (con pochi token la risposta finale può restare vuota). temperatura=None → LLM_TEMPERATURE.
    return ChatOpenAI(
        base_url=impostazioni.llm_base_url,
        api_key=impostazioni.llm_api_key,
        model=impostazioni.llm_model,
        temperature=impostazioni.llm_temperature if temperatura is None else temperatura,
        timeout=impostazioni.llm_timeout_s,
        max_tokens=max_tokens,
        max_retries=1,  # un solo nuovo tentativo: con LM Studio spento si risponde subito con l'errore
    )
