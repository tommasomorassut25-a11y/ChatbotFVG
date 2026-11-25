# Test del geocoding limitato al Friuli Venezia Giulia, con le risposte reali salvate in tests/dati.
from datetime import date

import httpx
import pytest

from mcp_server.contatore import Contatore
from mcp_server.errori import ErroreStrumento
from mcp_server.geocoding import risolvi_localita
from mcp_server.impostazioni import ImpostazioniServer
from tests.conftest import handler_geocoding

OGGI = date(2026, 11, 24)


@pytest.fixture
def risolvi(tmp_path):
    # Risolve una località con contatore temporaneo, impostazioni di default e fixture reali
    contatore = Contatore(str(tmp_path / "c.sqlite"), limite=1000)
    impostazioni = ImpostazioniServer()

    def _risolvi(testo, handler=handler_geocoding):
        return risolvi_localita(testo, contatore, impostazioni, OGGI, transport=httpx.MockTransport(handler))
    return _risolvi


def errore(risolvi, testo, **kw) -> ErroreStrumento:
    # Esegue la risoluzione aspettandosi un ErroreStrumento e lo restituisce
    with pytest.raises(ErroreStrumento) as e:
        risolvi(testo, **kw)
    return e.value


def test_trieste_comune(risolvi):
    # Comune capoluogo: nome e provincia senza il prefisso "Provincia di"
    l = risolvi("Trieste")
    assert (l.nome, l.provincia) == ("Trieste", "Trieste")


def test_aeroporti_scartati(risolvi):
    # Aeroporti (AIRP/AIRF) scartati: resta il comune
    assert risolvi("Udine").nome == "Udine"


def test_sappada_in_fvg(risolvi):
    # Sappada è in FVG (Provincia di Udine) dal 2017
    assert risolvi("Sappada").provincia == "Udine"


def test_portogruaro_fuori(risolvi):
    # Località italiana fuori regione: codice e messaggio esatto
    e = errore(risolvi, "Portogruaro")
    assert e.codice == "fuori_regione"
    assert e.messaggio == "Località fuori dal Friuli Venezia Giulia: Portogruaro (Veneto)"


def test_comune_vince_su_frazione(risolvi):
    # Aquileia: il comune (Udine) prevale sulla frazione omonima (Pordenone)
    assert risolvi("Aquileia").provincia == "Udine"


def test_cividale_ambigua(risolvi):
    # Nessun comune con il nome esatto: candidati con il comune per primo
    e = errore(risolvi, "Cividale")
    assert e.codice == "localita_ambigua"
    assert e.extra["candidati"][0] == {"localita": "Cividale del Friuli", "provincia": "Udine"}


def test_san_giorgio_ambigua(risolvi):
    # Più località FVG che iniziano con "San Giorgio": ambigua
    e = errore(risolvi, "San Giorgio")
    assert e.codice == "localita_ambigua"
    assert len(e.extra["candidati"]) <= 5


def test_localita_con_provincia(risolvi):
    # "Località, provincia": la richiesta usa il nome, la provincia filtra
    assert risolvi("San Giorgio di Nogaro, Udine").nome == "San Giorgio di Nogaro"


def test_provincia_sbagliata(risolvi):
    # Provincia che non corrisponde: nessun candidato FVG e nessun altro risultato
    assert errore(risolvi, "San Giorgio di Nogaro, Trieste").codice == "citta_non_trovata"


def test_nome_normalizzato(risolvi):
    # Maiuscole e spazi esterni non contano
    assert risolvi("  trieste ").nome == "Trieste"


def test_trattino_come_spazio(risolvi):
    # "Duino Aurisina" scritto senza trattino trova il comune Duino-Aurisina
    def handler(request):
        # la richiesta con "Duino Aurisina" usa la fixture di "Duino"
        return handler_geocoding(httpx.Request("GET", "http://x/?name=Duino"))
    assert risolvi("Duino Aurisina", handler=handler).nome == "Duino-Aurisina"


def test_vuota(risolvi):
    # Località vuota o solo spazi: localita_mancante, senza richieste
    assert errore(risolvi, "  ").codice == "localita_mancante"


def test_inesistente(risolvi):
    # Nessun risultato dal geocoding: citta_non_trovata
    assert errore(risolvi, "Xyzabc").codice == "citta_non_trovata"


def test_fuori_riquadro(risolvi):
    # Risultato con admin1 FVG ma coordinate fuori dal riquadro regionale: scartato
    finto = {"results": [{"name": "Trieste", "feature_code": "PPLA", "admin1": "Friuli Venezia Giulia",
                          "admin2": "Provincia di Trieste", "latitude": 40.0, "longitude": 13.7}]}
    assert errore(risolvi, "Trieste", handler=lambda r: httpx.Response(200, json=finto)).codice == "citta_non_trovata"


@pytest.mark.parametrize("testo", [
    "Trieste, Italia", "Trieste, TS", "Trieste, Friuli Venezia Giulia", "Trieste, FVG",
    "Trieste, provincia di Trieste",
])
def test_qualificatore_regione_o_sigla(risolvi, testo):
    # Dopo la virgola: nazione, regione, sigla o "provincia di ..." non devono dare fuori_regione
    assert risolvi(testo).nome == "Trieste"


def test_sigla_provincia_filtra(risolvi):
    # "San Giorgio, UD": la sigla filtra sulla provincia di Udine (resta ambigua, ma in FVG)
    e = errore(risolvi, "San Giorgio, UD")
    assert e.codice == "localita_ambigua"
    assert {c["provincia"] for c in e.extra["candidati"]} == {"Udine"}


def test_provincia_sbagliata_non_fuori_regione(risolvi):
    # Località FVG con provincia sbagliata: non è fuori regione, e il messaggio cita la provincia
    e = errore(risolvi, "Trieste, Pordenone")
    assert e.codice == "citta_non_trovata"
    assert "Pordenone" in e.messaggio
