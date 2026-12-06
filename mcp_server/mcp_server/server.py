# Server MCP "chatbotfvg": espone meteo, distanza e cerca_luoghi in streamable HTTP su :8001/mcp.
# Avvio: python -m mcp_server.server (dalla cartella mcp_server/ o nel container).
import logging
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastmcp import FastMCP

from mcp_server import distanza as _distanza
from mcp_server import meteo as _meteo
from mcp_server import ricerca as _ricerca
from mcp_server.contatore import Contatore
from mcp_server.errori import RICERCA_NON_DISPONIBILE
from mcp_server.impostazioni import ImpostazioniServer

# Annotazioni comuni: strumenti in sola lettura che interrogano servizi esterni
ANNOTAZIONI = {"readOnlyHint": True, "openWorldHint": True}

mcp = FastMCP("chatbotfvg")


def _oggi(fuso: str) -> date:
    # Data di oggi nel fuso `fuso` (FUSO_ORARIO); il database dei fusi arriva da tzdata anche su Windows
    try:
        return datetime.now(ZoneInfo(fuso)).date()
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"FUSO_ORARIO non valido: '{fuso}' (esempio: Europe/Rome)") from None


def _contesto() -> tuple[ImpostazioniServer, Contatore]:
    # Impostazioni lette a ogni chiamata (variabili d'ambiente correnti) e contatore relativo
    impostazioni = ImpostazioniServer.da_ambiente()
    return impostazioni, Contatore(impostazioni.percorso_contatore, impostazioni.limite_giornaliero)


def _registra(strumento: str, argomenti: dict, esegui) -> dict:
    # Esegue lo strumento e scrive su stderr una riga: strumento, argomenti, esito, durata
    inizio = time.monotonic()
    esito = "eccezione"
    try:
        risultato = esegui()
        esito = risultato.get("errore") or "ok"
        return risultato
    finally:
        durata = (time.monotonic() - inizio) * 1000
        print(f"strumento={strumento} argomenti={argomenti} esito={esito} durata_ms={durata:.0f}",
              file=sys.stderr, flush=True)


@mcp.tool(annotations=ANNOTAZIONI)
def meteo(localita: str = "", data: str = "") -> dict:
    """Previsioni meteo giornaliere per una località del Friuli Venezia Giulia (es. Trieste, Udine, Grado, Cividale del Friuli).
    data: AAAA-MM-GG oppure "oggi", "domani", "dopodomani", "sabato", "tra 3 giorni", "15 dicembre"; massimo 7 giorni da oggi.
    Restituisce temperatura minima e massima (°C), probabilità di precipitazione (%) e descrizione.
    Se `errore` non è null, riferisci il `messaggio` all'utente. Riformula il risultato in italiano semplice."""
    def esegui() -> dict:
        # configurazione letta dentro _registra: anche un suo errore lascia la riga di log
        impostazioni, contatore = _contesto()
        return _meteo.meteo(localita, data, contatore, impostazioni, _oggi(impostazioni.fuso_orario))
    return _registra("meteo", {"localita": localita, "data": data}, esegui)


@mcp.tool(annotations=ANNOTAZIONI)
def distanza(da: str = "", a: str = "") -> dict:
    """Distanza in linea d'aria (km) tra due località del Friuli Venezia Giulia (es. da "Udine" a "Trieste").
    Non è un percorso stradale: dillo sempre all'utente.
    Se `errore` non è null, riferisci il `messaggio` all'utente. Riformula il risultato in italiano semplice."""
    def esegui() -> dict:
        # configurazione letta dentro _registra: anche un suo errore lascia la riga di log
        impostazioni, contatore = _contesto()
        return _distanza.distanza(da, a, contatore, impostazioni, _oggi(impostazioni.fuso_orario))
    return _registra("distanza", {"da": da, "a": a}, esegui)


def _ricerca_vera(query: str, localita: str, sezione: str, k: int) -> dict:
    # Punto d'aggancio per la ricerca su Qdrant di Marco: finché manca, la ricerca non è disponibile
    return {"risultati": [], "errore": RICERCA_NON_DISPONIBILE,
            "messaggio": "La ricerca nei documenti non è disponibile in questo momento."}


@mcp.tool(annotations=ANNOTAZIONI)
def cerca_luoghi(query: str, localita: str = "", sezione: str = "", k: int = 5) -> dict:
    """Cerca nelle guide Wikivoyage delle località del Friuli Venezia Giulia (cosa vedere, dove mangiare, ecc.).
    localita: filtro facoltativo (es. "Cividale del Friuli"); sezione: filtro facoltativo (es. "Cosa vedere", "Dove mangiare"); k: 1–10 passaggi.
    Ogni passaggio ha testo, localita, sezione, url e punteggio: cita sempre località, sezione e url usati.
    Se `errore` non è null, riferisci il `messaggio` all'utente. Riformula il risultato in italiano semplice."""
    def esegui() -> dict:
        # ricerca finta o vera secondo RICERCA_FINTA, letta dentro _registra
        funzione = _ricerca.cerca if ImpostazioniServer.da_ambiente().ricerca_finta else _ricerca_vera
        return funzione(query, localita, sezione, k)
    return _registra("cerca_luoghi", {"query": query, "localita": localita, "sezione": sezione, "k": k}, esegui)


def verifica_configurazione() -> ImpostazioniServer:
    # Legge e controlla tutte le variabili (fuso compreso): un errore blocca l'avvio con il nome della variabile
    impostazioni = ImpostazioniServer.da_ambiente()
    _oggi(impostazioni.fuso_orario)
    return impostazioni


def main() -> None:
    # Log su stderr in UTF-8, controllo della configurazione, poi avvio in streamable HTTP su 0.0.0.0:8001/mcp
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    verifica_configurazione()
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    mcp.run(transport="http", host="0.0.0.0", port=8001, path="/mcp", show_banner=False)


if __name__ == "__main__":
    main()
