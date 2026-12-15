# Test dello strumento distanza: formula di Haversine e risoluzione delle due località FVG.
from datetime import date

import httpx
import pytest

from mcp_server.distanza import distanza, haversine_km
from mcp_server.impostazioni import ImpostazioniServer
from tests.conftest import handler_geocoding

OGGI = date(2026, 11, 24)


@pytest.fixture
def chiama(contatore_tmp):
    # Esegue distanza() con contatore temporaneo, impostazioni di default e geocoding dalle fixture
    def _chiama(da, a):
        return distanza(da, a, contatore_tmp, ImpostazioniServer(), OGGI,
                        transport=httpx.MockTransport(handler_geocoding))
    return _chiama


def test_haversine_trieste_udine():
    # Distanza nota Trieste–Udine in linea d'aria
    assert round(haversine_km(45.64953, 13.77678, 46.0693, 13.23715), 1) == 62.6


def test_haversine_zero():
    # Stesso punto: distanza zero
    assert haversine_km(46.0, 13.0, 46.0, 13.0) == 0.0


def test_cividale_del_friuli_udine(chiama):
    # Risultato completo con le coordinate reali del geocoding
    assert chiama("Cividale del Friuli", "Udine") == {
        "da": {"localita": "Cividale del Friuli", "provincia": "Udine"},
        "a": {"localita": "Udine", "provincia": "Udine"},
        "km": 14.9, "tipo": "linea_d_aria", "errore": None, "messaggio": None,
    }


def test_arrivo_fuori_regione(chiama):
    # L'errore indica che il problema è la località di arrivo
    r = chiama("Udine", "Portogruaro")
    assert r["errore"] == "fuori_regione"
    assert r["messaggio"].startswith("Località di arrivo: ")


def test_partenza_vuota(chiama):
    # Partenza mancante: errore con prefisso della località di partenza
    r = chiama("", "Udine")
    assert r["errore"] == "localita_mancante"
    assert r["messaggio"].startswith("Località di partenza: ")


def test_partenza_ambigua_conserva_candidati(chiama):
    # I campi extra dell'errore (candidati) restano nel risultato
    r = chiama("Cividale", "Udine")
    assert r["errore"] == "localita_ambigua"
    assert r["messaggio"].startswith("Località di partenza: ")
    assert r["candidati"][0]["localita"] == "Cividale del Friuli"
