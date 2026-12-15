# Strumento distanza: km in linea d'aria tra due località del FVG, calcolati dal codice (Haversine).
# Non è un percorso stradale. Non solleva mai eccezioni previste: gli errori diventano risultati.
import math
from datetime import date

from mcp_server.contatore import Contatore
from mcp_server.errori import ErroreStrumento, risultato_errore
from mcp_server.geocoding import Localita, risolvi_localita
from mcp_server.impostazioni import ImpostazioniServer

# Raggio medio terrestre in km
RAGGIO_TERRA_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    # Distanza sulla sfera tra due punti (gradi decimali), in km, non arrotondata
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * RAGGIO_TERRA_KM * math.asin(math.sqrt(h))


def _risolvi(testo: str, ruolo: str, contatore, impostazioni, oggi, transport) -> Localita:
    # Risolve una delle due località; in caso di errore il messaggio dice quale ("partenza"/"arrivo")
    try:
        return risolvi_localita(testo, contatore, impostazioni, oggi, transport=transport)
    except ErroreStrumento as e:
        raise ErroreStrumento(e.codice, f"Località di {ruolo}: {e.messaggio}", **e.extra) from None


def distanza(
    da: str,
    a: str,
    contatore: Contatore,
    impostazioni: ImpostazioniServer,
    oggi: date,
    transport=None,
) -> dict:
    # Distanza in linea d'aria tra `da` e `a`; restituisce sempre un dict (successo o errore)
    try:
        partenza = _risolvi(da, "partenza", contatore, impostazioni, oggi, transport)
        arrivo = _risolvi(a, "arrivo", contatore, impostazioni, oggi, transport)
        km = haversine_km(partenza.lat, partenza.lon, arrivo.lat, arrivo.lon)
        return {
            "da": {"localita": partenza.nome, "provincia": partenza.provincia},
            "a": {"localita": arrivo.nome, "provincia": arrivo.provincia},
            "km": round(km, 1),  # arrotondata a 0,1 km
            "tipo": "linea_d_aria",  # mai da presentare come percorso stradale
            "errore": None,
            "messaggio": None,
        }
    except ErroreStrumento as e:
        return risultato_errore(e)
