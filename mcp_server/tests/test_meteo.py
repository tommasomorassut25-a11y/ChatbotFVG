# Test della logica dello strumento meteo: geocoding dalle fixture reali, previsioni simulate.
from datetime import date

import httpx
import pytest

from mcp_server.impostazioni import ImpostazioniServer
from mcp_server.meteo import meteo
from tests.conftest import handler_geocoding

# Oggi fisso: martedì 24 novembre 2026
OGGI = date(2026, 11, 24)

# Parametro daily atteso nella richiesta delle previsioni
DAILY = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"


def risposta_forecast(giorno: str, codice=63, t_max=11.3, t_min=4.1, prob=80) -> dict:
    # Corpo di una risposta di Open-Meteo per un solo giorno
    return {"daily": {
        "time": [giorno], "weather_code": [codice], "temperature_2m_max": [t_max],
        "temperature_2m_min": [t_min], "precipitation_probability_max": [prob],
    }}


class Servizi:
    # Trasporto finto: geocoding dalle fixture, previsioni dal callback `forecast`
    def __init__(self, forecast=None):
        self.forecast = forecast  # funzione(request) -> Response; None = non deve essere chiamata
        self.richieste_forecast = []  # richieste di previsione ricevute

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if "geocoding" in request.url.host:
            return handler_geocoding(request)
        self.richieste_forecast.append(request)
        if self.forecast is None:
            pytest.fail("richiesta di previsione non attesa")
        return self.forecast(request)


@pytest.fixture
def chiama(contatore_tmp):
    # Esegue meteo() con contatore temporaneo, impostazioni di default e trasporto finto
    def _chiama(localita, data, servizi):
        return meteo(localita, data, contatore_tmp, ImpostazioniServer(), OGGI, transport=httpx.MockTransport(servizi))
    return _chiama


def ok_per(giorno, **kw):
    # Servizi che rispondono con le previsioni di `giorno`
    return Servizi(lambda r: httpx.Response(200, json=risposta_forecast(giorno, **kw)))


def test_successo_udine(chiama):
    # "domani" diventa 2026-11-25; parametri della richiesta e risultato completo
    servizi = ok_per("2026-11-25")
    r = chiama("Udine", "domani", servizi)
    p = servizi.richieste_forecast[0].url.params
    assert p["start_date"] == p["end_date"] == "2026-11-25"
    assert p["timezone"] == "Europe/Rome"
    assert p["daily"] == DAILY
    assert r == {
        "localita": "Udine", "provincia": "Udine", "data": "2026-11-25",
        "temperatura_min": 4.1, "temperatura_max": 11.3, "probabilita_precipitazione": 80,
        "descrizione": "pioggia moderata",
        "unita": {"temperatura": "°C", "probabilita_precipitazione": "%"},
        "fonte": "Open-Meteo", "errore": None, "messaggio": None,
    }


def test_successo_lignano(chiama):
    # Data ISO di oggi: previsione valida
    r = chiama("Lignano Sabbiadoro", "2026-11-24", ok_per("2026-11-24"))
    assert (r["localita"], r["data"], r["errore"]) == ("Lignano Sabbiadoro", "2026-11-24", None)


def test_data_passata(chiama):
    # Data passata: errore senza richiesta di previsione
    r = chiama("Udine", "2026-11-23", Servizi())
    assert r["errore"] == "data_passata"


def test_oltre_orizzonte(chiama):
    # Oltre 7 giorni: errore con il messaggio sull'affidabilità
    r = chiama("Udine", "tra 8 giorni", Servizi())
    assert r["errore"] == "oltre_orizzonte"
    assert "Non ci sono previsioni affidabili oltre 7 giorni" in r["messaggio"]


def test_limite_orizzonte_ok(chiama):
    # Esattamente 7 giorni: ancora nell'orizzonte
    assert chiama("Udine", "tra 7 giorni", ok_per("2026-12-01"))["errore"] is None


def test_data_non_valida(chiama):
    # Data non riconosciuta
    assert chiama("Udine", "boh", Servizi())["errore"] == "data_non_valida"


def test_localita_mancante(chiama):
    # Località vuota: il modello deve chiederla all'utente
    assert chiama("", "domani", Servizi())["errore"] == "localita_mancante"


def test_fuori_regione(chiama):
    # Località fuori dal FVG
    assert chiama("Portogruaro", "domani", Servizi())["errore"] == "fuori_regione"


def test_timeout_forecast(chiama):
    # Timeout del servizio previsioni: risultato d'errore, nessuna eccezione
    def lento(r):
        raise httpx.ReadTimeout("lento", request=r)
    assert chiama("Udine", "domani", Servizi(lento))["errore"] == "timeout_meteo"


def test_daily_con_null(chiama):
    # Valori null nei campi daily (giorni lontani): risposta_non_valida, non un crash
    r = chiama("Udine", "domani", ok_per("2026-11-25", t_max=None))
    assert r["errore"] == "risposta_non_valida"


def test_daily_mancante(chiama):
    # Risposta senza blocco daily: risposta_non_valida
    r = chiama("Udine", "domani", Servizi(lambda req: httpx.Response(200, json={})))
    assert r["errore"] == "risposta_non_valida"


def test_wmo_sconosciuto(chiama):
    # Codice WMO non in tabella: descrizione generica
    r = chiama("Udine", "domani", ok_per("2026-11-25", codice=42))
    assert r["descrizione"] == "condizioni non classificate"
