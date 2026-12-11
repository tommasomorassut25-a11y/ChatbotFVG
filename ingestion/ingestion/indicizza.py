"""Scrittura della collezione Qdrant (unico modulo dell'ingestione che dipende da qdrant-client)."""
from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient, models

# Campi del payload su cui la ricerca filtra, con il tipo di indice
INDICI = {
    "localita": models.PayloadSchemaType.KEYWORD,
    "section": models.PayloadSchemaType.KEYWORD,
    "doc_type": models.PayloadSchemaType.KEYWORD,
    "version": models.PayloadSchemaType.INTEGER,
}


def ricrea_collezione(client: QdrantClient, nome: str, dimensione: int) -> None:
    """Cancella (se esiste) e ricrea la collezione: ogni esecuzione completa parte da zero."""
    if client.collection_exists(nome):
        client.delete_collection(nome)
    client.create_collection(
        collection_name=nome,
        vectors_config=models.VectorParams(size=dimensione, distance=models.Distance.COSINE),
    )
    for campo, schema in INDICI.items():
        client.create_payload_index(collection_name=nome, field_name=campo, field_schema=schema)


def carica_punti(
    client: QdrantClient,
    nome: str,
    punti: list[tuple[str, list[float], dict[str, Any]]],
    dimensione_batch: int = 64,
) -> None:
    """Carica punti (id, vettore, payload) con upsert: lo stesso id sovrascrive, non duplica."""
    for i in range(0, len(punti), dimensione_batch):
        client.upsert(
            collection_name=nome,
            points=[
                models.PointStruct(id=pid, vector=vettore, payload=payload)
                for pid, vettore, payload in punti[i : i + dimensione_batch]
            ],
        )
