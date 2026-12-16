"""Configurazione dell'ingestione, letta dalle variabili d'ambiente (.env)."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class ConfigMancante(RuntimeError):
    """Una variabile d'ambiente obbligatoria non è impostata."""


@dataclass(frozen=True)
class Config:
    embedding_base_url: str
    embedding_model: str
    embedding_doc_prefix: str
    qdrant_url: str
    qdrant_collection: str
    data_dir: Path
    wiki_user_agent: str
    wiki_pausa_s: float
    chunk_min_chars: int
    chunk_max_chars: int
    chunk_overlap_chars: int
    chunk_merge_chars: int

    @classmethod
    def da_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        user_agent = env.get("WIKI_USER_AGENT", "").strip()
        if not user_agent:
            raise ConfigMancante(
                "WIKI_USER_AGENT è obbligatoria: imposta in .env uno User-Agent che "
                "identifichi il progetto e un contatto del team."
            )
        # docker compose toglie gli spazi finali dai valori di .env: il prefisso si normalizza qui.
        prefisso = env.get("EMBEDDING_DOC_PREFIX", "search_document:").strip()
        prefisso = f"{prefisso} " if prefisso else ""  # vuoto = modello senza prefissi
        return cls(
            embedding_base_url=env.get(
                "EMBEDDING_BASE_URL", "http://host.docker.internal:1234/v1"
            ).rstrip("/"),
            embedding_model=env.get("EMBEDDING_MODEL", "text-embedding-nomic-embed-text-v1.5"),
            embedding_doc_prefix=prefisso,
            qdrant_url=env.get("QDRANT_URL", "http://qdrant:6333"),
            qdrant_collection=env.get("QDRANT_COLLECTION", "wikivoyage_fvg"),
            data_dir=Path(env.get("DATA_DIR", "/data")),
            wiki_user_agent=user_agent,
            wiki_pausa_s=float(env.get("WIKI_PAUSA_S", "5")),
            chunk_min_chars=int(env.get("CHUNK_MIN_CHARS", "250")),
            chunk_max_chars=int(env.get("CHUNK_MAX_CHARS", "2000")),
            chunk_overlap_chars=int(env.get("CHUNK_OVERLAP_CHARS", "200")),
            chunk_merge_chars=int(env.get("CHUNK_MERGE_CHARS", "1200")),
        )
