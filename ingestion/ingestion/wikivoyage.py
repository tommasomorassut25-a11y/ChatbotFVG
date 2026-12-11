"""Download delle pagine di it.wikivoyage con cache su disco, pausa e backoff."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

API = "https://it.wikivoyage.org/w/api.php"


class ErroreWikivoyage(RuntimeError):
    """La pagina non si può ottenere (mancante, vuota, rate limit persistente, errore HTTP)."""


@dataclass(frozen=True)
class Pagina:
    titolo: str
    version: int  # lastrevid della pagina
    testo: str  # estratto in testo semplice, con intestazioni "== Titolo =="


def crea_client_http(user_agent: str) -> httpx.Client:
    """Client per it.wikivoyage.

    HTTP/2 è necessario: Wikimedia risponde 403 ("robot policy") alle richieste httpx in HTTP/1.1, anche con
    uno User-Agent valido, mentre HTTP/2, curl e urllib passano (verificato dal vivo il 2026-12-01).
    """
    return httpx.Client(headers={"User-Agent": user_agent}, timeout=30.0, http2=True)


def _nome_file(titolo: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", titolo).strip("_") + ".json"


def _attesa_429(risposta: httpx.Response, tentativo: int, pausa_s: float) -> float:
    try:
        retry_after = float(risposta.headers.get("retry-after", 0))
    except ValueError:
        retry_after = 0.0
    return max(retry_after, pausa_s * 2 ** (tentativo + 1))


def _scarica(
    titolo: str,
    client: httpx.Client,
    pausa_s: float,
    max_tentativi: int,
    dormi: Callable[[float], None],
) -> Pagina:
    parametri = {
        "action": "query",
        "prop": "extracts|info",
        "explaintext": 1,
        "redirects": 1,
        "format": "json",
        "formatversion": 2,
        "titles": titolo,
    }
    for tentativo in range(max_tentativi):
        try:
            risposta = client.get(API, params=parametri)
            if risposta.status_code == 429:
                dormi(_attesa_429(risposta, tentativo, pausa_s))
                continue
            risposta.raise_for_status()
            pagina = risposta.json()["query"]["pages"][0]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as errore:
            raise ErroreWikivoyage(f"errore scaricando '{titolo}': {errore}") from errore
        if pagina.get("missing"):
            raise ErroreWikivoyage(f"pagina mancante su it.wikivoyage: '{titolo}'")
        testo = pagina.get("extract") or ""
        if not testo.strip():
            raise ErroreWikivoyage(f"estratto vuoto per '{titolo}'")
        return Pagina(pagina["title"], int(pagina["lastrevid"]), testo)
    raise ErroreWikivoyage(f"rate limit persistente (429) per '{titolo}'")


def ottieni_pagina(
    titolo: str,
    *,
    client: httpx.Client,
    cache_dir: Path,
    refresh: bool = False,
    pausa_s: float = 5.0,
    max_tentativi: int = 5,
    dormi: Callable[[float], None] = time.sleep,
) -> Pagina:
    """Restituisce la pagina dalla cache, o la scarica (con pausa dopo ogni richiesta di rete)."""
    percorso = cache_dir / _nome_file(titolo)
    if percorso.exists() and not refresh:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
        return Pagina(dati["titolo"], dati["version"], dati["testo"])
    pagina = _scarica(titolo, client, pausa_s, max_tentativi, dormi)
    cache_dir.mkdir(parents=True, exist_ok=True)
    percorso.write_text(
        json.dumps(
            {"titolo": pagina.titolo, "version": pagina.version, "testo": pagina.testo},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    dormi(pausa_s)
    return pagina
