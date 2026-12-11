"""CLI dell'ingestione: python -m ingestion [--localita NOME ...] [--refresh] [--solo-chunk]."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Callable, Sequence

from .chunking import SEZIONI_ATTESE, Chunk, spezza_in_chunk
from .config import Config, ConfigMancante
from .embedding import Embedder, ErroreEmbedding
from .localita import LOCALITA, Localita, trova_localita
from .payload import costruisci_payload, prepara_testo_embedding, punto_id
from .pulizia import pulisci
from .wikivoyage import ErroreWikivoyage, Pagina, crea_client_http, ottieni_pagina


def _riga_report(loc: Localita, chunk: list[Chunk]) -> str:
    if not chunk:
        return f"{loc.nome:<24} chunk=  0"
    lunghezze = [len(c.text) for c in chunk]
    return (
        f"{loc.nome:<24} chunk={len(chunk):>3}  car. min={min(lunghezze):>5} "
        f"mediana={int(statistics.median(lunghezze)):>5} max={max(lunghezze):>5}"
    )


def _scrivi_dump(config: Config, elaborati: list[tuple[Localita, Pagina, list[Chunk]]]) -> None:
    cartella = config.data_dir / "processed"
    cartella.mkdir(parents=True, exist_ok=True)
    with (cartella / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for loc, pagina, chunk in elaborati:
            for c in chunk:
                riga = {
                    "localita": loc.nome,
                    "title": pagina.titolo,
                    "version": pagina.version,
                    "section": c.section,
                    "subsection": c.subsection,
                    "chunk_index": c.chunk_index,
                    "text": c.text,
                }
                f.write(json.dumps(riga, ensure_ascii=False) + "\n")


def esegui(
    config: Config,
    localita: Sequence[Localita],
    *,
    scarica: Callable[[str], Pagina],
    embed: Callable[[list[str]], list[list[float]]] | None,
    qdrant,
    solo_chunk: bool = False,
    stampa: Callable[[str], None] = print,
) -> int:
    """Scarica, pulisce, spezza, (embedding e indicizza). Restituisce l'exit code."""
    elaborati: list[tuple[Localita, Pagina, list[Chunk]]] = []
    for loc in localita:
        pagina = scarica(loc.titolo)
        chunk = spezza_in_chunk(
            pulisci(pagina.testo),
            config.chunk_min_chars,
            config.chunk_max_chars,
            config.chunk_overlap_chars,
            config.chunk_merge_chars,
        )
        elaborati.append((loc, pagina, chunk))
        stampa(_riga_report(loc, chunk))
    _scrivi_dump(config, elaborati)

    sezioni_ignote = sorted({c.section for _, _, chunk in elaborati for c in chunk} - SEZIONI_ATTESE)
    if sezioni_ignote:
        stampa(f"ATTENZIONE: sezioni non previste in SEZIONI_ATTESE: {', '.join(sezioni_ignote)}")
    vuote = [loc.nome for loc, _, chunk in elaborati if not chunk]
    if vuote:
        stampa(f"ERRORE: nessun chunk per: {', '.join(vuote)}")
        return 1
    if solo_chunk:
        stampa(f"Solo chunk: scritto {config.data_dir / 'processed' / 'chunks.jsonl'}")
        return 0

    # Imports locali: --solo-chunk non richiede Qdrant né LM Studio.
    from .indicizza import carica_punti, ricrea_collezione

    voci = [(loc, pagina, c) for loc, pagina, chunk in elaborati for c in chunk]
    testi = [prepara_testo_embedding(config.embedding_doc_prefix, loc.nome, c) for loc, _, c in voci]
    vettori = embed(testi)
    dimensione = len(vettori[0])
    ricrea_collezione(qdrant, config.qdrant_collection, dimensione)
    punti = [
        (
            punto_id(pagina.titolo, pagina.version, c.chunk_index),
            vettore,
            costruisci_payload(loc, pagina.titolo, pagina.version, c),
        )
        for (loc, pagina, c), vettore in zip(voci, vettori)
    ]
    carica_punti(qdrant, config.qdrant_collection, punti)
    stampa(
        f"Indicizzati {len(punti)} chunk in '{config.qdrant_collection}' "
        f"(vettori a {dimensione} dimensioni)"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ingestion", description=__doc__)
    parser.add_argument("--localita", nargs="+", metavar="NOME", help="solo queste località")
    parser.add_argument("--refresh", action="store_true", help="riscarica le pagine in cache")
    parser.add_argument("--solo-chunk", action="store_true", help="niente embedding né Qdrant")
    args = parser.parse_args(argv)

    if args.localita:
        trovate = [(nome, trova_localita(nome)) for nome in args.localita]
        ignote = [nome for nome, loc in trovate if loc is None]
        if ignote:
            print(f"Località non nel corpus: {', '.join(ignote)}", file=sys.stderr)
            return 2
        selezione = [loc for _, loc in trovate]
    else:
        selezione = list(LOCALITA)

    try:
        config = Config.da_env()
    except ConfigMancante as errore:
        print(f"Configurazione: {errore}", file=sys.stderr)
        return 2

    http = crea_client_http(config.wiki_user_agent)

    def scarica(titolo: str) -> Pagina:
        return ottieni_pagina(
            titolo,
            client=http,
            cache_dir=config.data_dir / "raw" / "wikivoyage",
            refresh=args.refresh,
            pausa_s=config.wiki_pausa_s,
        )

    embed = qdrant = None
    if not args.solo_chunk:
        from qdrant_client import QdrantClient

        embed = Embedder(config.embedding_base_url, config.embedding_model).embed
        qdrant = QdrantClient(url=config.qdrant_url)

    try:
        return esegui(
            config, selezione, scarica=scarica, embed=embed, qdrant=qdrant, solo_chunk=args.solo_chunk
        )
    except (ErroreWikivoyage, ErroreEmbedding) as errore:
        print(f"ERRORE: {errore}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
