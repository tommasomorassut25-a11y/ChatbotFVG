# Unico punto delle richieste HTTP verso Open-Meteo (geocoding e previsioni), con httpx sincrono.
# Ogni problema di rete o del servizio diventa un ErroreStrumento con codice preciso.
import logging
import time
from datetime import date

import httpx

from mcp_server.contatore import Contatore
from mcp_server.errori import (
    RETE_NON_RAGGIUNGIBILE,
    RISPOSTA_NON_VALIDA,
    SERVIZIO_NON_DISPONIBILE,
    TIMEOUT_METEO,
    ErroreStrumento,
)

# Log su stderr (configurato dal server): una riga per richiesta
log = logging.getLogger("mcp_server.open_meteo")

# Frase comune agli errori che non dipendono dalla località chiesta
NON_LOCALITA = "Il problema riguarda il servizio meteo, non la località."


def get_json(
    url: str,
    params: dict,
    contatore: Contatore,
    timeout_s: float,
    oggi: date,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    # GET verso Open-Meteo: consuma il contatore, poi restituisce il JSON (dict) o solleva ErroreStrumento
    contatore.consuma(oggi)  # a limite raggiunto solleva limite_raggiunto e nessuna richiesta parte
    inizio = time.monotonic()
    esito = "ok"
    try:
        with httpx.Client(timeout=timeout_s, transport=transport) as client:
            risposta = client.get(url, params=params)
        # 429 (troppe richieste) o errori del server: servizio non disponibile
        if risposta.status_code == 429 or risposta.status_code >= 500:
            raise ErroreStrumento(
                SERVIZIO_NON_DISPONIBILE,
                f"Servizio meteo non disponibile (HTTP {risposta.status_code}). {NON_LOCALITA}",
            )
        # Ogni altro status non 2xx: risposta inattesa
        if not risposta.is_success:
            raise ErroreStrumento(
                RISPOSTA_NON_VALIDA, f"Risposta inattesa dal servizio meteo (HTTP {risposta.status_code})."
            )
        try:
            dati = risposta.json()
        except ValueError:
            dati = None  # corpo non JSON
        if not isinstance(dati, dict):
            raise ErroreStrumento(RISPOSTA_NON_VALIDA, "Risposta del servizio meteo non leggibile.")
        return dati
    except httpx.TimeoutException:
        # Deve stare prima di TransportError, di cui è una sottoclasse
        esito = TIMEOUT_METEO
        raise ErroreStrumento(TIMEOUT_METEO, f"Il servizio meteo non ha risposto in tempo. {NON_LOCALITA}") from None
    except httpx.TransportError:
        esito = RETE_NON_RAGGIUNGIBILE
        raise ErroreStrumento(
            RETE_NON_RAGGIUNGIBILE, f"Servizio meteo non raggiungibile (errore di rete). {NON_LOCALITA}"
        ) from None
    except ErroreStrumento as e:
        esito = e.codice
        raise
    finally:
        # URL senza query string, esito e durata in millisecondi
        log.info("open_meteo %s esito=%s durata_ms=%d", url, esito, (time.monotonic() - inizio) * 1000)
