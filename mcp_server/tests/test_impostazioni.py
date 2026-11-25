# Test delle impostazioni del server lette dalle variabili d'ambiente.
from mcp_server.impostazioni import ImpostazioniServer

VARIABILI = [
    "OPENMETEO_GEOCODING_URL", "OPENMETEO_FORECAST_URL", "OPENMETEO_TIMEOUT_S", "REGIONE",
    "METEO_ORIZZONTE_GIORNI", "METEO_LIMITE_GIORNALIERO", "METEO_CONTATORE", "RICERCA_FINTA", "FUSO_ORARIO",
]


def test_default(monkeypatch):
    # Senza variabili d'ambiente valgono i default del piano
    for v in VARIABILI:
        monkeypatch.delenv(v, raising=False)
    i = ImpostazioniServer.da_ambiente()
    assert i.geocoding_url == "https://geocoding-api.open-meteo.com/v1/search"
    assert i.forecast_url == "https://api.open-meteo.com/v1/forecast"
    assert i.timeout_s == 10.0
    assert i.regione == "Friuli Venezia Giulia"
    assert (i.orizzonte_giorni, i.limite_giornaliero) == (7, 1000)
    assert i.percorso_contatore == "dati/meteo_richieste.sqlite"
    assert i.ricerca_finta is True
    assert i.fuso_orario == "Europe/Rome"


def test_da_ambiente(monkeypatch):
    # Le variabili d'ambiente sostituiscono i default, con il tipo giusto
    monkeypatch.setenv("OPENMETEO_TIMEOUT_S", "2.5")
    monkeypatch.setenv("METEO_ORIZZONTE_GIORNI", "3")
    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setenv("FUSO_ORARIO", "Europe/London")
    i = ImpostazioniServer.da_ambiente()
    assert (i.timeout_s, i.orizzonte_giorni, i.ricerca_finta) == (2.5, 3, False)
    assert i.fuso_orario == "Europe/London"
