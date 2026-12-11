import json

import httpx
import pytest

from ingestion.embedding import Embedder, ErroreEmbedding


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_embed_invia_a_batch_e_ordina_per_indice():
    richieste = []

    def handler(request):
        corpo = json.loads(request.content)
        richieste.append((str(request.url), corpo))
        dati = [{"index": i, "embedding": [float(len(t))]} for i, t in enumerate(corpo["input"])]
        return httpx.Response(200, json={"data": list(reversed(dati))})

    embedder = Embedder("http://lm/v1/", "modello-x", client=_client(handler), dimensione_batch=2)
    assert embedder.embed(["a", "bb", "ccc"]) == [[1.0], [2.0], [3.0]]
    assert [len(corpo["input"]) for _, corpo in richieste] == [2, 1]
    assert richieste[0][0] == "http://lm/v1/embeddings"
    assert richieste[0][1]["model"] == "modello-x"


def test_embed_lista_vuota_non_chiama_il_server():
    def handler(request):
        raise AssertionError("non deve chiamare il server")

    assert Embedder("http://lm/v1", "m", client=_client(handler)).embed([]) == []


def test_errore_http_diventa_errore_embedding():
    embedder = Embedder("http://lm/v1", "m", client=_client(lambda r: httpx.Response(500)))
    with pytest.raises(ErroreEmbedding, match="non disponibile"):
        embedder.embed(["a"])


def test_risposta_senza_data_diventa_errore_embedding():
    embedder = Embedder(
        "http://lm/v1", "m", client=_client(lambda r: httpx.Response(200, json={"errore": "x"}))
    )
    with pytest.raises(ErroreEmbedding):
        embedder.embed(["a"])


def test_numero_di_vettori_diverso_dal_numero_di_testi():
    corpo = {"data": [{"index": 0, "embedding": [1.0]}]}
    embedder = Embedder("http://lm/v1", "m", client=_client(lambda r: httpx.Response(200, json=corpo)))
    with pytest.raises(ErroreEmbedding, match="attesi 2"):
        embedder.embed(["a", "b"])
