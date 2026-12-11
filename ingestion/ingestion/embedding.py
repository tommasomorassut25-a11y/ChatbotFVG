"""Client per gli embedding (endpoint /embeddings compatibile OpenAI, servito da LM Studio)."""
from __future__ import annotations

import httpx


class ErroreEmbedding(RuntimeError):
    """LM Studio non risponde o restituisce una risposta non valida."""


class Embedder:
    def __init__(
        self,
        base_url: str,
        modello: str,
        *,
        client: httpx.Client | None = None,
        dimensione_batch: int = 16,
        timeout_s: float = 120.0,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/embeddings"
        self._modello = modello
        self._client = client or httpx.Client(timeout=timeout_s)
        self._batch = dimensione_batch

    def embed(self, testi: list[str]) -> list[list[float]]:
        vettori: list[list[float]] = []
        for i in range(0, len(testi), self._batch):
            vettori.extend(self._chiama(testi[i : i + self._batch]))
        return vettori

    def _chiama(self, testi: list[str]) -> list[list[float]]:
        try:
            risposta = self._client.post(self._url, json={"model": self._modello, "input": testi})
            risposta.raise_for_status()
            dati = sorted(risposta.json()["data"], key=lambda d: d["index"])
            vettori = [d["embedding"] for d in dati]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as errore:
            raise ErroreEmbedding(f"embedding non disponibile: {errore}") from errore
        if len(vettori) != len(testi):
            raise ErroreEmbedding(
                f"attesi {len(testi)} vettori, ricevuti {len(vettori)} da {self._url}"
            )
        return vettori
