# Ricerca semantica su Qdrant per cerca_luoghi con RICERCA_FINTA=0.
# Stessa firma e stesso formato della ricerca finta (ricerca.py):
#   cerca(query, localita, sezione, k) -> {"risultati": [...], "errore": None | codice, "messaggio": None | testo}
# Mai eccezioni: ogni problema diventa un risultato con `errore` e `messaggio` in italiano.
# Qdrant e LM Studio si interrogano solo con httpx (API REST): nessuna dipendenza in più.
# INTEGRAZIONE-RAG[gg-1]: file nuovo della patch "ricerca su Qdrant"; contratto del risultato e piano filtri in (docs/INTEGRAZIONE-RAG.md) §1.
import logging
import os
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any

import httpx

from mcp_server.errori import (
    ARGOMENTO_NON_VALIDO,
    LOCALITA_NON_COPERTA,
    NESSUN_RISULTATO,
    RICERCA_NON_DISPONIBILE,
    ErroreStrumento,
    risultato_errore,
)
from mcp_server.geocoding import normalizza
from mcp_server.ricerca import K_MAX, K_MIN, LOCALITA_CORPUS, localita_canonica

log = logging.getLogger("mcp_server.ricerca_qdrant")

# Timeout delle richieste a Qdrant e a LM Studio, in secondi
TIMEOUT_S = 30.0

MESSAGGIO_NON_DISPONIBILE = "La ricerca nei documenti non è disponibile in questo momento."

# Piano filtri (REPORT-D-R.md §5, variante 1): si accetta solo con località E sezione indicate e punteggio massimo
# ≥ soglia di accettazione; altrimenti il risultato chiede un affinamento e propone i filtri dal catalogo.
SOGLIA_ACCETTAZIONE = 0.74
MAX_LOCALITA_PROPOSTE = 3

# Punti per pagina quando si legge il catalogo località → sezioni con points/scroll
PAGINA_CATALOGO = 256

# Sezioni H2 informative delle pagine Wikivoyage (stessa lista di SEZIONI_ATTESE in ingestion/)
SEZIONI: tuple[str, ...] = (
    "Da sapere",
    "Come orientarsi",
    "Come arrivare",
    "Come spostarsi",
    "Cosa vedere",
    "Cosa fare",
    "Eventi e feste",
    "Acquisti",
    "Come divertirsi",
    "Dove mangiare",
    "Dove alloggiare",
    "Sicurezza",
    "Come restare in contatto",
    "Nei dintorni",
    "Informazioni utili",
)

# Tipi di documento del corpus (campo `doc_type` del payload, scritto dall'ingestione): oggi uno solo
TIPI_DOCUMENTO: tuple[str, ...] = ("guida_turistica",)

# Nomi di sezione che il modello può usare ma che non esistono nel corpus
# (la descrizione di cerca_luoghi cita "Da vedere"): nome normalizzato → sezione del corpus
ALIAS_SEZIONI = {"da vedere": "Cosa vedere"}


class ErroreEmbedding(RuntimeError):
    # LM Studio non risponde o restituisce una risposta non valida
    pass


class ErroreQdrant(RuntimeError):
    # Qdrant non risponde o restituisce una risposta non valida
    pass


def sezione_canonica(sezione: str) -> str | None:
    # Sezione del corpus corrispondente a `sezione` (senza distinzione di maiuscole e accenti, o alias); None se ignota
    chiave = normalizza(sezione)
    per_nome = {normalizza(s): s for s in SEZIONI}
    return per_nome.get(chiave) or ALIAS_SEZIONI.get(chiave)


def tipo_documento_canonico(tipo: str) -> str | None:
    # Tipo di documento del corpus (senza distinzione di maiuscole; spazi = trattini bassi); None se ignoto
    chiave = "_".join(tipo.lower().split())
    return chiave if chiave in TIPI_DOCUMENTO else None


def crea_embed_query(
    base_url: str, modello: str, prefisso: str, client: httpx.Client | None = None
) -> Callable[[str], list[float]]:
    # Funzione query → vettore, con il prefisso di task del modello (vuoto = modello senza prefissi)
    url = f"{base_url.rstrip('/')}/embeddings"
    prefisso = prefisso.strip()
    prefisso = f"{prefisso} " if prefisso else ""
    http = client or httpx.Client(timeout=TIMEOUT_S)

    def embed_query(query: str) -> list[float]:
        try:
            risposta = http.post(url, json={"model": modello, "input": [prefisso + query]})
            risposta.raise_for_status()
            return risposta.json()["data"][0]["embedding"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as errore:
            raise ErroreEmbedding(f"embedding non disponibile: {errore}") from errore

    return embed_query


def _non_disponibile() -> dict[str, Any]:
    errore = ErroreStrumento(RICERCA_NON_DISPONIBILE, MESSAGGIO_NON_DISPONIBILE)
    return {"risultati": [], **risultato_errore(errore)}


def _con_traccia(risultato: dict[str, Any]) -> dict[str, Any]:
    # Traccia della chiamata, su ogni risultato (anche d'errore): id univoco, orario (UTC), numero di passaggi
    # e punteggio massimo. Serve a dire quale chiamata è stata eseguita e cosa ha restituito; idempotente.
    if "chiamata_id" in risultato:
        return risultato
    punteggi = [r["punteggio"] for r in risultato.get("risultati", [])]
    return {
        **risultato,
        "chiamata_id": str(uuid.uuid4()),
        "eseguita_il": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "n_risultati": len(punteggi),
        "punteggio_massimo": max(punteggi, default=None),
    }


def _in_risultato(punto: dict[str, Any]) -> dict[str, Any] | None:
    # Punto di Qdrant → record con tutti i metadati e il testo del chunk; None se manca un campo obbligatorio
    # (testo, località, sezione, url): le fonti mostrate all'utente nascono da questi campi.
    payload = punto.get("payload") or {}
    testo, localita = payload.get("text"), payload.get("localita")
    sezione, url = payload.get("section"), payload.get("source")
    if not (testo and localita and sezione and url):
        log.warning("punto %s scartato: payload incompleto", punto.get("id"))
        return None
    return {
        "id": punto.get("id"),
        "testo": testo,
        "localita": localita,
        "titolo": payload.get("title"),
        "sezione": sezione,
        "sottosezione": payload.get("subsection"),
        "url": url,
        "versione": payload.get("version"),
        "indice_chunk": payload.get("chunk_index"),
        "punteggio": round(float(punto["score"]), 3),
    }


def _limita_k(k: Any) -> tuple[int, str | None]:
    # k imposto dal codice tra K_MIN e K_MAX: fuori intervallo si riduce (o si alza) e si scrive nel risultato
    if not isinstance(k, int) or isinstance(k, bool):
        raise ErroreStrumento(
            ARGOMENTO_NON_VALIDO, f"k deve essere un numero intero tra {K_MIN} e {K_MAX} (ricevuto {k!r})."
        )
    if k > K_MAX:
        return K_MAX, f"Hai chiesto {k} passaggi: il massimo è {K_MAX}, quindi k è stato ridotto a {K_MAX}."
    if k < K_MIN:
        return K_MIN, f"Hai chiesto {k} passaggi: il minimo è {K_MIN}, quindi k è stato portato a {K_MIN}."
    return k, None


class Ricerca:
    def __init__(
        self,
        qdrant_url: str,
        collezione: str,
        embed_query: Callable[[str], list[float]],
        soglia: float = 0.0,
        client: httpx.Client | None = None,
        soglia_accettazione: float = SOGLIA_ACCETTAZIONE,
    ) -> None:
        self._url = qdrant_url.rstrip("/")
        self._collezione = collezione
        self._embed_query = embed_query
        self._soglia = soglia  # punteggi sotto questo valore sono scartati
        self._soglia_accettazione = soglia_accettazione  # da qui, con località e sezione, il risultato è accettato
        self._client = client or httpx.Client(timeout=TIMEOUT_S)
        # Catalogo località → sezioni con almeno un punto: letto da Qdrant al primo uso e tenuto in memoria.
        # Dopo una reindicizzazione si riavvia il server per rileggerlo.
        # INTEGRAZIONE-RAG[Tom-3]: dopo una reindicizzazione riavviare mcp_server per rileggere il catalogo (docs/INTEGRAZIONE-RAG.md).
        self._catalogo_letto: dict[str, list[str]] | None = None

    def cerca(
        self,
        query: str,
        localita: str = "",
        sezione: str = "",
        k: int = 5,
        versione: int | None = None,
        tipo_documento: str = "",
    ) -> dict[str, Any]:
        # Restituisce i k passaggi più pertinenti; mai eccezioni. Filtri vuoti (""/None) = nessun filtro.
        # Ogni risultato, anche d'errore, porta la traccia della chiamata (id, orario, n_risultati, punteggio_massimo).
        return _con_traccia(self._cerca_senza_eccezioni(query, localita, sezione, k, versione, tipo_documento))

    def _cerca_senza_eccezioni(
        self, query: str, localita: str, sezione: str, k: int, versione: int | None, tipo_documento: str
    ) -> dict[str, Any]:
        try:
            return self._cerca(query, localita, sezione, k, versione, tipo_documento)
        except ErroreStrumento as errore:
            return {"risultati": [], **risultato_errore(errore)}
        except (httpx.HTTPError, ErroreEmbedding, ErroreQdrant) as errore:
            log.warning("ricerca non disponibile: %s", errore)
            return _non_disponibile()
        except Exception:  # contratto: l'agente non deve mai ricevere un'eccezione
            log.exception("errore imprevisto nella ricerca")
            return _non_disponibile()

    def _cerca(
        self, query: str, localita: str, sezione: str, k: int, versione: int | None, tipo_documento: str
    ) -> dict[str, Any]:
        k_richiesto = k
        k, nota_k = _limita_k(k)
        if not (query or "").strip():
            raise ErroreStrumento(ARGOMENTO_NON_VALIDO, "La richiesta di ricerca è vuota.")

        condizioni: list[dict[str, Any]] = []
        canonica: str | None = None
        nome: str | None = None
        if (localita or "").strip():
            canonica = localita_canonica(localita)
            if canonica is None:
                raise ErroreStrumento(
                    LOCALITA_NON_COPERTA,
                    f"La località '{localita}' non è coperta dai documenti disponibili. "
                    f"Località disponibili: {', '.join(LOCALITA_CORPUS)}.",
                )
            condizioni.append({"key": "localita", "match": {"value": canonica}})
        if (sezione or "").strip():
            nome = sezione_canonica(sezione)
            if nome is None:
                raise ErroreStrumento(
                    ARGOMENTO_NON_VALIDO,
                    f"La sezione '{sezione}' non esiste. Sezioni disponibili: {', '.join(SEZIONI)}.",
                )
            condizioni.append({"key": "section", "match": {"value": nome}})
        if (tipo_documento or "").strip():
            tipo = tipo_documento_canonico(tipo_documento)
            if tipo is None:
                raise ErroreStrumento(
                    ARGOMENTO_NON_VALIDO,
                    f"Il tipo di documento '{tipo_documento}' non esiste. "
                    f"Tipi disponibili: {', '.join(TIPI_DOCUMENTO)}.",
                )
            condizioni.append({"key": "doc_type", "match": {"value": tipo}})
        if versione is not None and versione != "":
            if not isinstance(versione, int) or isinstance(versione, bool):
                raise ErroreStrumento(
                    ARGOMENTO_NON_VALIDO,
                    f"La versione deve essere un numero intero (ricevuto {versione!r}): "
                    "è l'identificativo di revisione della pagina Wikivoyage.",
                )
            condizioni.append({"key": "version", "match": {"value": versione}})

        if canonica and nome:  # sezione che quella località non ha: si risponde senza cercare
            sezioni = self._catalogo().get(canonica, [])
            if nome not in sezioni:
                raise ErroreStrumento(
                    NESSUN_RISULTATO,
                    f"Per {canonica} i documenti non hanno la sezione '{nome}'. "
                    f"Sezioni disponibili: {', '.join(sezioni) or 'nessuna'}.",
                    filtri_proposti=[{"localita": canonica, "sezioni": sezioni}],
                )

        punti = self._cerca_punti(self._embed_query(query), condizioni, k)
        risultati = [
            r
            for r in (_in_risultato(p) for p in punti)
            if r is not None and r["punteggio"] >= self._soglia
        ]
        if not risultati:
            extra = {"filtri_proposti": self._filtri_proposti([canonica])} if canonica else {}
            raise ErroreStrumento(
                NESSUN_RISULTATO, "Nessun passaggio trovato nei documenti per questa richiesta.", **extra
            )
        return {
            "risultati": risultati,
            "errore": None,
            "messaggio": nota_k,  # None, oppure la riduzione di k
            "k_richiesto": k_richiesto,
            "k_usato": k,
            "affinamento": self._affinamento(risultati, canonica, nome),
        }

    def _filtri_proposti(self, localita: list[str], esclusa: str | None = None) -> list[dict[str, Any]]:
        # Per ogni località, le sezioni del catalogo (tranne `esclusa`, la sezione già provata)
        catalogo = self._catalogo()
        return [{"localita": l, "sezioni": [s for s in catalogo.get(l, []) if s != esclusa]} for l in localita]

    # INTEGRAZIONE-RAG[Tom-2]: `filtri_proposti` è ciò che l'interfaccia mostra come scelte cliccabili (docs/INTEGRAZIONE-RAG.md).
    def _affinamento(self, risultati: list[dict[str, Any]], localita: str | None, sezione: str | None) -> dict[str, Any]:
        # Regole del piano filtri, variante 1 (decisione dell'utente 2026-12-11)
        massimo = max(r["punteggio"] for r in risultati)
        if localita and sezione and massimo >= self._soglia_accettazione:
            return {"necessario": False, "motivo": None, "filtri_proposti": []}
        if localita and sezione:
            return {"necessario": True, "motivo": "sotto_soglia",
                    "filtri_proposti": self._filtri_proposti([localita], esclusa=sezione)}
        if localita:
            candidate = [localita]
        else:  # località dei risultati, in ordine di punteggio, senza ripetizioni
            candidate = list(dict.fromkeys(r["localita"] for r in risultati))[:MAX_LOCALITA_PROPOSTE]
        return {"necessario": True, "motivo": "senza_localita" if sezione else "senza_sezione",
                "filtri_proposti": self._filtri_proposti(candidate)}

    def _collezione_assente(self) -> ErroreStrumento:
        return ErroreStrumento(
            RICERCA_NON_DISPONIBILE,
            "La ricerca non è disponibile: l'indice dei documenti non è stato ancora creato "
            f"(collezione '{self._collezione}' assente).",
        )

    def _catalogo(self) -> dict[str, list[str]]:
        # Località (in ordine alfabetico) → sezioni che hanno almeno un punto, nell'ordine di SEZIONI.
        # Se la lettura fallisce non si conserva nulla: la chiamata successiva riprova.
        if self._catalogo_letto is None:
            self._catalogo_letto = self._leggi_catalogo()
        return self._catalogo_letto

    def _leggi_catalogo(self) -> dict[str, list[str]]:
        sezioni_per_localita: dict[str, set[str]] = {}
        offset: Any = None
        while True:
            corpo: dict[str, Any] = {"limit": PAGINA_CATALOGO, "with_payload": ["localita", "section"],
                                     "with_vector": False}
            if offset is not None:
                corpo["offset"] = offset
            try:
                risposta = self._client.post(f"{self._url}/collections/{self._collezione}/points/scroll", json=corpo)
                if risposta.status_code == 404:
                    raise self._collezione_assente()
                risposta.raise_for_status()
                pagina = risposta.json()["result"]
                punti, offset = pagina["points"], pagina.get("next_page_offset")
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as errore:
                raise ErroreQdrant(f"Qdrant non disponibile: {errore}") from errore
            for punto in punti:
                payload = punto.get("payload") or {}
                localita, sezione = payload.get("localita"), payload.get("section")
                if localita and sezione:
                    sezioni_per_localita.setdefault(localita, set()).add(sezione)
            if offset is None:
                break
        ordine = {nome: i for i, nome in enumerate(SEZIONI)}
        return {
            localita: sorted(sezioni, key=lambda s: (ordine.get(s, len(SEZIONI)), s))
            for localita, sezioni in sorted(sezioni_per_localita.items())
        }

    def _cerca_punti(self, vettore: list[float], condizioni: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
        corpo: dict[str, Any] = {"vector": vettore, "limit": k, "with_payload": True}
        if condizioni:
            corpo["filter"] = {"must": condizioni}
        try:
            risposta = self._client.post(f"{self._url}/collections/{self._collezione}/points/search", json=corpo)
            if risposta.status_code == 404:  # collezione assente: l'ingestione non è stata ancora eseguita
                raise self._collezione_assente()
            risposta.raise_for_status()
            return risposta.json()["result"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as errore:
            raise ErroreQdrant(f"Qdrant non disponibile: {errore}") from errore


def crea_ricerca(env: Mapping[str, str] | None = None, qdrant_url: str | None = None) -> Ricerca:
    # Ricerca configurata dalle variabili d'ambiente (già presenti in .env.example)
    env = os.environ if env is None else env
    embed_query = crea_embed_query(
        env.get("EMBEDDING_BASE_URL", "http://host.docker.internal:1234/v1"),
        env.get("EMBEDDING_MODEL", "text-embedding-nomic-embed-text-v1.5"),
        env.get("EMBEDDING_QUERY_PREFIX", "search_query:"),
    )
    return Ricerca(
        qdrant_url or env.get("QDRANT_URL", "http://qdrant:6333"),
        env.get("QDRANT_COLLECTION", "wikivoyage_fvg"),
        embed_query,
        float(env.get("RAG_SCORE_THRESHOLD", "0.5")),  # pavimento: il coseno misura somiglianza, non pertinenza
        soglia_accettazione=float(env.get("RAG_SOGLIA_ACCETTAZIONE", str(SOGLIA_ACCETTAZIONE))),
    )


_istanza: Ricerca | None = None


def cerca(
    query: str,
    localita: str = "",
    sezione: str = "",
    k: int = 5,
    versione: int | None = None,
    tipo_documento: str = "",
) -> dict[str, Any]:
    # Punto d'ingresso per server.py (_ricerca_vera): i primi quattro parametri sono quelli concordati con
    # il collega; versione e tipo_documento sono facoltativi e in coda. L'istanza si crea alla prima chiamata
    global _istanza
    try:
        if _istanza is None:
            _istanza = crea_ricerca()
    except ValueError as errore:  # es. RAG_SCORE_THRESHOLD o RAG_SOGLIA_ACCETTAZIONE non numerica
        log.error("configurazione della ricerca non valida: %s", errore)
        return _con_traccia(_non_disponibile())
    return _istanza.cerca(query, localita, sezione, k, versione, tipo_documento)
