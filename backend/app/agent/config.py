# Impostazioni dell'agente lette dalle variabili d'ambiente (nomi del repo e della spec §9), con validazione.
# Una variabile assente o vuota prende il default; un valore non valido dà ValueError con il nome della variabile.
import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Impostazioni:
    # Configurazione completa dell'agente
    llm_base_url: str  # endpoint compatibile OpenAI di LM Studio
    llm_api_key: str  # chiave fittizia richiesta dal client OpenAI
    llm_model: str  # identificativo del modello (da GET /v1/models)
    llm_temperature: float  # temperatura del modello principale
    llm_timeout_s: int  # timeout delle chiamate al modello, in secondi
    max_iterazioni: int  # esecuzioni massime del nodo strumenti per domanda
    mcp_server_url: str  # indirizzo del server MCP (streamable HTTP)
    revisore_attivo: bool  # interruttore del nodo revisore
    riassunto_attivo: bool  # interruttore del nodo riassunto
    soglia_riassunto: int  # numero di messaggi oltre il quale si riassume
    messaggi_recenti: int  # messaggi recenti tenuti per intero dopo il riassunto
    riassunto_max_parole: int  # lunghezza massima del riassunto
    max_revisioni: int  # riscritture massime chieste dal revisore
    fuso_orario: str = "Europe/Rome"  # fuso con cui si calcola "oggi" (stessa variabile del server MCP)
    # tempo massimo di una domanda intera, in secondi (sotto i 300 s di nginx); dall'ambiente arriva un intero,
    # float solo per permettere ai test scadenze sotto il secondo
    timeout_totale_s: float = 240


def _testo(env: Mapping[str, str], nome: str, default: str) -> str:
    # Valore testuale; assente o vuoto → default
    valore = (env.get(nome) or "").strip()
    return valore or default


def _intero(env: Mapping[str, str], nome: str, default: int, minimo: int = 1) -> int:
    # Intero ≥ minimo; assente o vuoto → default
    grezzo = (env.get(nome) or "").strip()
    if not grezzo:
        return default
    try:
        valore = int(grezzo)
    except ValueError:
        raise ValueError(f"{nome} non valida: '{grezzo}' (serve un numero intero)") from None
    if valore < minimo:
        raise ValueError(f"{nome} non valida: '{grezzo}' (deve essere almeno {minimo})")
    return valore


def _decimale(env: Mapping[str, str], nome: str, default: float) -> float:
    # Numero decimale ≥ 0; assente o vuoto → default
    grezzo = (env.get(nome) or "").strip()
    if not grezzo:
        return default
    try:
        valore = float(grezzo)
    except ValueError:
        raise ValueError(f"{nome} non valida: '{grezzo}' (serve un numero)") from None
    if valore < 0:
        raise ValueError(f"{nome} non valida: '{grezzo}' (non può essere negativa)")
    return valore


def _booleano(env: Mapping[str, str], nome: str, default: bool) -> bool:
    # Solo "1" (vero) o "0" (falso); assente o vuoto → default
    grezzo = (env.get(nome) or "").strip()
    if not grezzo:
        return default
    if grezzo not in ("0", "1"):
        raise ValueError(f"{nome} non valida: '{grezzo}' (usare 1 o 0)")
    return grezzo == "1"


def carica_impostazioni(env: Mapping[str, str] | None = None) -> Impostazioni:
    # Legge le impostazioni da `env` (default: os.environ) e le valida
    env = os.environ if env is None else env

    llm_model = _testo(env, "LLM_MODEL", "")
    if not llm_model:
        raise ValueError("LLM_MODEL mancante: usare l'identificativo di GET /v1/models")

    soglia = _intero(env, "SOGLIA_RIASSUNTO", 16, minimo=2)
    recenti = _intero(env, "MESSAGGI_RECENTI", 6)
    if recenti > soglia - 1:
        raise ValueError(f"MESSAGGI_RECENTI non valida: {recenti} (deve essere tra 1 e SOGLIA_RIASSUNTO - 1 = {soglia - 1})")

    return Impostazioni(
        llm_base_url=_testo(env, "LLM_BASE_URL", "http://localhost:1234/v1"),
        llm_api_key=_testo(env, "LLM_API_KEY", "lm-studio"),
        llm_model=llm_model,
        llm_temperature=_decimale(env, "LLM_TEMPERATURE", 0.2),
        llm_timeout_s=_intero(env, "LLM_TIMEOUT_S", 120),
        max_iterazioni=_intero(env, "AGENT_MAX_ITERATIONS", 6),
        mcp_server_url=_testo(env, "MCP_SERVER_URL", "http://localhost:8001/mcp"),
        revisore_attivo=_booleano(env, "REVISORE_ATTIVO", True),
        riassunto_attivo=_booleano(env, "RIASSUNTO_ATTIVO", True),
        soglia_riassunto=soglia,
        messaggi_recenti=recenti,
        riassunto_max_parole=_intero(env, "RIASSUNTO_MAX_PAROLE", 120),
        max_revisioni=_intero(env, "MAX_REVISIONI", 1, minimo=0),
        fuso_orario=_testo(env, "FUSO_ORARIO", "Europe/Rome"),
        timeout_totale_s=_intero(env, "AGENT_TIMEOUT_TOTALE_S", 240),
    )


def carica_env(percorso: str = ".env") -> None:
    # Carica righe CHIAVE=valore da `percorso` senza sovrascrivere variabili già presenti; file assente → niente
    if not os.path.isfile(percorso):
        return
    with open(percorso, encoding="utf-8") as f:
        for riga in f:
            riga = riga.strip()
            if not riga or riga.startswith("#") or "=" not in riga:
                continue  # righe vuote, commenti o senza "="
            chiave, _, valore = riga.partition("=")
            chiave, valore = chiave.strip(), valore.strip()
            if valore[:1] in ('"', "'"):
                valore = valore[1:].split(valore[0], 1)[0]  # tra virgolette: tutto fino alla chiusura
            else:
                valore = valore.split(" #", 1)[0].strip()  # commento in riga: "CHIAVE=valore # commento"
            if chiave and chiave not in os.environ:
                os.environ[chiave] = valore
