# Test del client HTTP verso Open-Meteo (open_meteo.get_json) con httpx.MockTransport.
from datetime import date

import httpx
import pytest

from mcp_server.contatore import Contatore
from mcp_server.errori import ErroreStrumento
from mcp_server.open_meteo import get_json

OGGI = date(2026, 11, 24)
URL = "https://example.test/v1/forecast"


def _chiama(contatore, handler):
    # Esegue get_json con un trasporto finto che risponde con `handler`
    return get_json(URL, {"q": "x"}, contatore, 5.0, OGGI, transport=httpx.MockTransport(handler))


def _errore(contatore, handler) -> ErroreStrumento:
    # Esegue get_json aspettandosi un ErroreStrumento e lo restituisce
    with pytest.raises(ErroreStrumento) as e:
        _chiama(contatore, handler)
    return e.value


def test_ok(contatore_tmp):
    # Risposta 200 con JSON: restituito il dict e consumata una richiesta
    assert _chiama(contatore_tmp, lambda r: httpx.Response(200, json={"a": 1})) == {"a": 1}
    assert contatore_tmp.conteggio(OGGI) == 1


def test_timeout(contatore_tmp):
    # Timeout di lettura: errore timeout_meteo
    def handler(r):
        raise httpx.ReadTimeout("lento", request=r)
    assert _errore(contatore_tmp, handler).codice == "timeout_meteo"


def test_rete(contatore_tmp):
    # Connessione impossibile: rete_non_raggiungibile, e si dice che non è colpa della località
    def handler(r):
        raise httpx.ConnectError("giù", request=r)
    e = _errore(contatore_tmp, handler)
    assert e.codice == "rete_non_raggiungibile"
    assert "non la località" in e.messaggio


def test_429(contatore_tmp):
    # Troppe richieste: servizio_non_disponibile
    assert _errore(contatore_tmp, lambda r: httpx.Response(429)).codice == "servizio_non_disponibile"


def test_500(contatore_tmp):
    # Errore del server: servizio_non_disponibile
    assert _errore(contatore_tmp, lambda r: httpx.Response(500)).codice == "servizio_non_disponibile"


def test_404(contatore_tmp):
    # Altro status non 2xx: risposta_non_valida
    assert _errore(contatore_tmp, lambda r: httpx.Response(404)).codice == "risposta_non_valida"


def test_json_non_valido(contatore_tmp):
    # Corpo che non è JSON: risposta_non_valida
    e = _errore(contatore_tmp, lambda r: httpx.Response(200, text="<html>"))
    assert e.codice == "risposta_non_valida"


def test_limite_nessuna_richiesta(tmp_path):
    # Limite già raggiunto: nessuna richiesta parte, errore limite_raggiunto
    c = Contatore(str(tmp_path / "c.sqlite"), limite=0)

    def handler(r):
        pytest.fail("la richiesta non doveva partire")
    assert _errore(c, handler).codice == "limite_raggiunto"
