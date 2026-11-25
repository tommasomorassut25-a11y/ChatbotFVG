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


import pytest


def test_variabili_vuote_prendono_default(monkeypatch):
    # In Docker Compose una variabile assente in .env può arrivare vuota: vale il default
    for v in VARIABILI:
        monkeypatch.setenv(v, "")
    i = ImpostazioniServer.da_ambiente()
    assert i == ImpostazioniServer()


@pytest.mark.parametrize("variabile,valore", [
    ("METEO_ORIZZONTE_GIORNI", "0"), ("METEO_ORIZZONTE_GIORNI", "17"),
    ("OPENMETEO_TIMEOUT_S", "0"), ("METEO_LIMITE_GIORNALIERO", "-1"), ("METEO_ORIZZONTE_GIORNI", "tre"),
])
def test_valori_fuori_intervallo(monkeypatch, variabile, valore):
    # Valori non validi: errore di configurazione che nomina la variabile
    monkeypatch.setenv(variabile, valore)
    with pytest.raises(ValueError, match=variabile):
        ImpostazioniServer.da_ambiente()
