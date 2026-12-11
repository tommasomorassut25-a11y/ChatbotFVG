"""URL, ID deterministici e payload dei punti Qdrant (funzioni pure)."""
from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from .chunking import Chunk
from .localita import Localita

BASE_URL = "https://it.wikivoyage.org/wiki/"

# Tipo di documento di tutto il corpus (filtro `tipo_documento` della ricerca): solo guide Wikivoyage
TIPO_DOCUMENTO = "guida_turistica"


def url_pagina(titolo: str, sezione: str | None = None) -> str:
    url = BASE_URL + quote(titolo.replace(" ", "_"), safe="_()")
    if sezione:
        url += "#" + quote(sezione.replace(" ", "_"), safe="_")
    return url


def punto_id(titolo: str, version: int, chunk_index: int) -> str:
    """UUID5: stesso corpus (pagina, revisione, posizione) => stesso ID => indice ripetibile."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{url_pagina(titolo)}|{version}|{chunk_index}"))


def prepara_testo_embedding(prefisso: str, localita_nome: str, chunk: Chunk) -> str:
    intestazione = f"{localita_nome} › {chunk.section}"
    if chunk.subsection:
        intestazione += f" › {chunk.subsection}"
    return f"{prefisso}{intestazione}\n{chunk.text}"


def costruisci_payload(loc: Localita, titolo: str, version: int, chunk: Chunk) -> dict[str, Any]:
    return {
        "source": url_pagina(titolo, chunk.section),
        "title": titolo,
        "localita": loc.nome,  # nome canonico del README; gli alias li risolve il server MCP
        "section": chunk.section,
        "subsection": chunk.subsection,
        "version": version,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "doc_type": TIPO_DOCUMENTO,
    }
