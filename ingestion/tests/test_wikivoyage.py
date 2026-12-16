import httpx
import pytest

from ingestion import wikivoyage
from ingestion.wikivoyage import ErroreWikivoyage, Pagina, crea_client_http, ottieni_pagina


def _risposta_ok(titolo="Aquileia", testo="== Cosa vedere ==\nBasilica.", revisione=123):
    return {
        "query": {
            "pages": [
                {"pageid": 1, "ns": 0, "title": titolo, "lastrevid": revisione, "extract": testo}
            ]
        }
    }


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_scarica_salva_in_cache_e_non_riscarica(tmp_path):
    richieste = []

    def handler(request):
        richieste.append(request)
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    kwargs = dict(client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append)
    pagina = ottieni_pagina("Aquileia", **kwargs)
    assert pagina == Pagina("Aquileia", 123, "== Cosa vedere ==\nBasilica.")
    assert richieste[0].url.params["titles"] == "Aquileia"
    assert richieste[0].url.params["prop"] == "extracts|info"
    assert attese == [5.0]  # pausa dopo la richiesta di rete

    seconda = ottieni_pagina("Aquileia", **kwargs)
    assert seconda == pagina
    assert len(richieste) == 1  # servita dalla cache
    assert attese == [5.0]  # nessuna pausa per la cache


def test_refresh_forza_un_nuovo_download(tmp_path):
    richieste = []

    def handler(request):
        richieste.append(request)
        return httpx.Response(200, json=_risposta_ok(revisione=len(richieste)))

    kwargs = dict(client=_client(handler), cache_dir=tmp_path, dormi=lambda s: None)
    assert ottieni_pagina("Aquileia", **kwargs).version == 1
    assert ottieni_pagina("Aquileia", refresh=True, **kwargs).version == 2


def test_nome_file_di_cache_per_titolo_con_parentesi(tmp_path):
    client = _client(lambda r: httpx.Response(200, json=_risposta_ok("Grado (Italia)")))
    ottieni_pagina("Grado (Italia)", client=client, cache_dir=tmp_path, dormi=lambda s: None)
    assert (tmp_path / "Grado_Italia.json").exists()


def test_rate_limit_429_riprova_con_backoff_esponenziale(tmp_path):
    risposte = iter([429, 429, 200])

    def handler(request):
        stato = next(risposte)
        if stato == 429:
            return httpx.Response(429, text="You are making too many requests to the API.")
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    ottieni_pagina(
        "Aquileia", client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append
    )
    assert attese == [10.0, 20.0, 5.0]


def test_rate_limit_rispetta_retry_after(tmp_path):
    risposte = iter([429, 200])

    def handler(request):
        if next(risposte) == 429:
            return httpx.Response(429, headers={"Retry-After": "60"}, text="troppe richieste")
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    ottieni_pagina(
        "Aquileia", client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append
    )
    assert attese[0] == 60.0


def test_troppi_429_sollevano_errore(tmp_path):
    client = _client(lambda r: httpx.Response(429, text="troppe richieste"))
    with pytest.raises(ErroreWikivoyage, match="rate limit"):
        ottieni_pagina(
            "Aquileia", client=client, cache_dir=tmp_path, max_tentativi=2, dormi=lambda s: None
        )


def test_pagina_mancante_solleva_errore(tmp_path):
    corpo = {"query": {"pages": [{"ns": 0, "title": "Duino-Aurisina", "missing": True}]}}
    client = _client(lambda r: httpx.Response(200, json=corpo))
    with pytest.raises(ErroreWikivoyage, match="mancante"):
        ottieni_pagina("Duino-Aurisina", client=client, cache_dir=tmp_path, dormi=lambda s: None)


def test_il_client_di_wikivoyage_usa_http2_e_lo_user_agent(monkeypatch):
    # Wikimedia risponde 403 ("robot policy") alle richieste httpx in HTTP/1.1, anche con uno User-Agent
    # valido, mentre HTTP/2, curl e urllib passano (verificato dal vivo il 2026-12-01).
    chiamate = []

    class ClientFinto:
        def __init__(self, **kwargs):
            chiamate.append(kwargs)

    monkeypatch.setattr(wikivoyage.httpx, "Client", ClientFinto)
    crea_client_http("agente-di-prova/1.0")
    assert chiamate[0]["http2"] is True
    assert chiamate[0]["headers"]["User-Agent"] == "agente-di-prova/1.0"


def test_http2_richiede_il_pacchetto_h2():
    import h2  # noqa: F401  (dichiarato in requirements.txt come httpx[http2])


def test_errore_http_diverso_da_429_solleva_errore(tmp_path):
    client = _client(lambda r: httpx.Response(500, text="errore"))
    with pytest.raises(ErroreWikivoyage, match="errore scaricando"):
        ottieni_pagina("Aquileia", client=client, cache_dir=tmp_path, dormi=lambda s: None)
