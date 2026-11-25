# Logica dello strumento meteo: località FVG + data → previsione giornaliera da Open-Meteo.
# Non solleva mai eccezioni previste: ogni ErroreStrumento diventa un risultato d'errore.
from datetime import date, timedelta

from mcp_server.contatore import Contatore
from mcp_server.date_it import interpreta_data
from mcp_server.errori import (
    DATA_PASSATA,
    OLTRE_ORIZZONTE,
    RISPOSTA_NON_VALIDA,
    ErroreStrumento,
    risultato_errore,
)
from mcp_server.geocoding import risolvi_localita
from mcp_server.impostazioni import ImpostazioniServer
from mcp_server.open_meteo import get_json

# Codici meteo WMO usati da Open-Meteo, con descrizione italiana
DESCRIZIONI_WMO: dict[int, str] = {
    0: "cielo sereno",
    1: "prevalentemente sereno",
    2: "parzialmente nuvoloso",
    3: "coperto",
    45: "nebbia",
    48: "nebbia con brina",
    51: "pioviggine leggera",
    53: "pioviggine moderata",
    55: "pioviggine intensa",
    56: "pioviggine gelata leggera",
    57: "pioviggine gelata intensa",
    61: "pioggia debole",
    63: "pioggia moderata",
    65: "pioggia forte",
    66: "pioggia gelata debole",
    67: "pioggia gelata forte",
    71: "nevicata debole",
    73: "nevicata moderata",
    75: "nevicata forte",
    77: "neve a granuli",
    80: "rovesci di pioggia deboli",
    81: "rovesci di pioggia moderati",
    82: "rovesci di pioggia violenti",
    85: "rovesci di neve deboli",
    86: "rovesci di neve forti",
    95: "temporale",
    96: "temporale con grandine debole",
    99: "temporale con grandine forte",
}

# Descrizione per un codice WMO non in tabella
NON_CLASSIFICATE = "condizioni non classificate"

# Campi giornalieri chiesti a Open-Meteo, nell'ordine del parametro `daily`
CAMPI_DAILY = ["weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max"]


def _valore(daily: dict, campo: str):
    # Primo (unico) valore numerico del campo giornaliero; altrimenti risposta_non_valida
    try:
        v = daily[campo][0]
    except (KeyError, IndexError, TypeError):
        v = None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ErroreStrumento(RISPOSTA_NON_VALIDA, f"Previsione incompleta dal servizio meteo (campo {campo}).")
    return v


def meteo(
    localita: str,
    data: str,
    contatore: Contatore,
    impostazioni: ImpostazioniServer,
    oggi: date,
    transport=None,
) -> dict:
    # Previsione per `localita` nel giorno `data`; restituisce sempre un dict (successo o errore)
    try:
        # 1. località (prima della data, come da piano)
        luogo = risolvi_localita(localita, contatore, impostazioni, oggi, transport=transport)

        # 2. data: interpretazione, poi passato e orizzonte
        giorno = interpreta_data(data, oggi)
        if giorno < oggi:
            raise ErroreStrumento(DATA_PASSATA, f"La data {giorno.isoformat()} è già passata: non ci sono previsioni.")
        if giorno > oggi + timedelta(days=impostazioni.orizzonte_giorni):
            raise ErroreStrumento(
                OLTRE_ORIZZONTE,
                f"Non ci sono previsioni affidabili oltre {impostazioni.orizzonte_giorni} giorni "
                f"(data richiesta {giorno.isoformat()}).",
            )

        # 3. previsione giornaliera per quel solo giorno
        dati = get_json(
            impostazioni.forecast_url,
            {
                "latitude": luogo.lat,
                "longitude": luogo.lon,
                "daily": ",".join(CAMPI_DAILY),
                "timezone": "Europe/Rome",
                "start_date": giorno.isoformat(),
                "end_date": giorno.isoformat(),
            },
            contatore,
            impostazioni.timeout_s,
            oggi,
            transport=transport,
        )
        daily = dati.get("daily")
        if not isinstance(daily, dict):
            raise ErroreStrumento(RISPOSTA_NON_VALIDA, "Previsione mancante nella risposta del servizio meteo.")
        codice = _valore(daily, "weather_code")

        return {
            "localita": luogo.nome,
            "provincia": luogo.provincia,
            "data": giorno.isoformat(),
            "temperatura_min": _valore(daily, "temperature_2m_min"),
            "temperatura_max": _valore(daily, "temperature_2m_max"),
            "probabilita_precipitazione": _valore(daily, "precipitation_probability_max"),
            "descrizione": DESCRIZIONI_WMO.get(int(codice), NON_CLASSIFICATE),
            "unita": {"temperatura": "°C", "probabilita_precipitazione": "%"},
            "fonte": "Open-Meteo",
            "errore": None,
            "messaggio": None,
        }
    except ErroreStrumento as e:
        # errore previsto: risultato leggibile dal modello
        return risultato_errore(e)
