# Test del server FastMCP con il client in memoria (nessuna porta aperta, nessun plugin async).
import asyncio
import json

import pytest
from fastmcp import Client

from mcp_server.server import mcp


@pytest.fixture(autouse=True)
def contatore_temporaneo(tmp_path, monkeypatch):
    # Il contatore dei test non deve scrivere in dati/ della cartella di lavoro
    monkeypatch.setenv("METEO_CONTATORE", str(tmp_path / "c.sqlite"))


def elenca():
    # Elenco degli strumenti esposti dal server
    async def _go():
        async with Client(mcp) as c:
            return await c.list_tools()
    return asyncio.run(_go())


def chiama(nome: str, argomenti: dict) -> dict:
    # Chiama uno strumento via MCP e restituisce il risultato strutturato (dict)
    async def _go():
        async with Client(mcp) as c:
            return (await c.call_tool(nome, argomenti)).structured_content
    return asyncio.run(_go())


def test_elenco_strumenti():
    # Esattamente i tre strumenti concordati
    assert {t.name for t in elenca()} == {"meteo", "distanza", "cerca_luoghi"}


def test_schemi_senza_anyof():
    # Schemi semplici per il modello piccolo: niente anyOf, solo string e integer
    for t in elenca():
        assert "anyOf" not in json.dumps(t.inputSchema)
        for nome, proprieta in t.inputSchema["properties"].items():
            assert proprieta.get("type") in {"string", "integer"}, (t.name, nome)


def test_parametri_esatti():
    # Nomi dei parametri come nella spec
    parametri = {t.name: set(t.inputSchema["properties"]) for t in elenca()}
    assert parametri == {
        "meteo": {"localita", "data"},
        "distanza": {"da", "a"},
        "cerca_luoghi": {"query", "localita", "sezione", "k"},
    }


def test_annotazioni():
    # Tutti in sola lettura e verso il mondo esterno
    for t in elenca():
        assert t.annotations.readOnlyHint is True
        assert t.annotations.openWorldHint is True


def test_cerca_luoghi_via_mcp():
    # Ricerca finta attraverso il protocollo MCP
    r = chiama("cerca_luoghi", {"query": "cosa vedere", "localita": "Cividale del Friuli"})
    assert r["errore"] is None
    assert len(r["risultati"]) >= 1


def test_ricerca_vera_con_servizi_irraggiungibili(monkeypatch):
    # RICERCA_FINTA=0 con Qdrant e LM Studio su una porta chiusa: ricerca_non_disponibile, mai eccezioni
    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr("mcp_server.ricerca_qdrant._istanza", None)
    r = chiama("cerca_luoghi", {"query": "cosa vedere"})
    assert r["errore"] == "ricerca_non_disponibile"
    assert r["risultati"] == []
    assert r["messaggio"]


def test_ricerca_vera_passa_gli_argomenti_a_ricerca_qdrant(monkeypatch):
    # Con RICERCA_FINTA=0 _ricerca_vera chiama ricerca_qdrant.cerca con gli stessi argomenti
    chiamate = []

    def finta(query, localita, sezione, k):
        chiamate.append((query, localita, sezione, k))
        return {"risultati": [], "errore": "nessun_risultato", "messaggio": "Nessun passaggio."}

    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setattr("mcp_server.ricerca_qdrant.cerca", finta)
    r = chiama("cerca_luoghi", {"query": "dove mangiare", "localita": "Cividale", "sezione": "Dove mangiare", "k": 3})
    assert chiamate == [("dove mangiare", "Cividale", "Dove mangiare", 3)]
    assert r["errore"] == "nessun_risultato"


def test_log_della_ricerca_vera_riporta_la_chiamata(monkeypatch, capsys):
    # La riga di log di cerca_luoghi porta lo stesso chiamata_id del risultato (anche in caso di errore)
    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr("mcp_server.ricerca_qdrant._istanza", None)
    r = chiama("cerca_luoghi", {"query": "cosa vedere"})
    righe = [x for x in capsys.readouterr().err.splitlines() if "strumento=cerca_luoghi" in x]
    assert len(righe) == 1
    assert f"chiamata_id={r['chiamata_id']}" in righe[0]


def test_log_una_riga(capsys):
    # Una chiamata scrive su stderr una riga con strumento, esito e durata
    chiama("distanza", {"da": "", "a": "Udine"})
    righe = [r for r in capsys.readouterr().err.splitlines() if "strumento=distanza" in r]
    assert len(righe) == 1
    assert "esito=localita_mancante" in righe[0]
    assert "durata_ms=" in righe[0]


def test_meteo_via_mcp_senza_rete(monkeypatch):
    # Geocoding verso una porta chiusa: errore di rete restituito come risultato
    monkeypatch.setenv("OPENMETEO_GEOCODING_URL", "http://127.0.0.1:9/v1/search")
    r = chiama("meteo", {"localita": "Trieste", "data": "domani"})
    assert r["errore"] == "rete_non_raggiungibile"


def test_oggi_nel_fuso_configurato():
    # La data di oggi è calcolata nel fuso indicato (database dei fusi da tzdata anche su Windows)
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from mcp_server.server import _oggi
    assert _oggi("Pacific/Kiritimati") == datetime.now(ZoneInfo("Pacific/Kiritimati")).date()


def test_oggi_fuso_inesistente():
    # Nome di fuso non valido: errore di configurazione esplicito, non una data sbagliata
    from mcp_server.server import _oggi
    with pytest.raises(ValueError, match="FUSO_ORARIO"):
        _oggi("Europa/Inesistente")


def test_configurazione_non_valida_scrive_log(monkeypatch, capsys):
    # Configurazione errata: la chiamata fallisce ma lascia comunque la riga di log
    monkeypatch.setenv("METEO_ORIZZONTE_GIORNI", "0")

    async def _go():
        async with Client(mcp) as c:
            return await c.call_tool("meteo", {"localita": "Trieste", "data": "domani"}, raise_on_error=False)
    r = asyncio.run(_go())
    assert r.is_error
    righe = [x for x in capsys.readouterr().err.splitlines() if "strumento=meteo" in x]
    assert len(righe) == 1 and "esito=eccezione" in righe[0]


def test_verifica_configurazione_all_avvio(monkeypatch):
    # All'avvio una configurazione errata blocca subito il server, con il nome della variabile
    from mcp_server.server import verifica_configurazione
    monkeypatch.setenv("FUSO_ORARIO", "Europa/Inesistente")
    with pytest.raises(ValueError, match="FUSO_ORARIO"):
        verifica_configurazione()
