# Ingestione Wikivoyage → Qdrant

Costruisce l'indice usato da `cerca_luoghi`: scarica le pagine di it.wikivoyage delle 20 località del corpus,
le pulisce, le divide in chunk per sezione, calcola gli embedding con LM Studio e le carica in Qdrant
(collezione `wikivoyage_fvg`). Esecuzione una tantum, da ripetere solo per aggiornare i contenuti.

I dati **non sono nel repository** (`data/` è ignorato da Git): al primo avvio l'ingestione va eseguita.
Contesto per i colleghi: `docs/INTEGRAZIONE-RAG.md` (voci Tom-3 e Tom-4).

## Prerequisiti

- **Qdrant** acceso (nello stack: servizio `qdrant` del `docker-compose.yml`).
- **LM Studio** sull'host con il modello di embedding `text-embedding-nomic-embed-text-v1.5` caricato.
- **`WIKI_USER_AGENT`** valorizzato in `.env`, nel formato della *Wikimedia Foundation User-Agent Policy*:
  `NomeProgetto/0.1 (https://sito-o-repo; email-del-team) python-httpx/0.28.1`. Senza, l'ingestione si ferma con un errore di configurazione; con un valore
  generico Wikimedia può rispondere 403 o bloccare. Finisce nei log di Wikimedia.
- Rete verso `it.wikivoyage.org` (solo al primo download o con `--refresh`).

## Variabili (`.env`)

| Variabile | Default | Significato |
|---|---|---|
| `WIKI_USER_AGENT` | — (obbligatoria) | User-Agent per l'API di Wikimedia |
| `WIKI_PAUSA_S` | `5` | Pausa tra due richieste a Wikivoyage, in secondi |
| `DATA_DIR` | `/data` | Cartella dati: cache in `raw/wikivoyage/`, chunk in `processed/` |
| `EMBEDDING_BASE_URL` | `http://host.docker.internal:1234/v1` | Endpoint degli embedding (LM Studio) |
| `EMBEDDING_MODEL` | `text-embedding-nomic-embed-text-v1.5` | Modello di embedding |
| `EMBEDDING_DOC_PREFIX` | `search_document:` | Prefisso di task dei documenti (nomic: obbligatorio) |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant |
| `QDRANT_COLLECTION` | `wikivoyage_fvg` | Collezione |
| `CHUNK_MIN_CHARS` / `CHUNK_MAX_CHARS` / `CHUNK_OVERLAP_CHARS` | `250` / `2000` / `200` | Dimensioni dei chunk, in caratteri |
| `CHUNK_MERGE_CHARS` | `1200` | Sottosezioni vicine della stessa sezione accorpate fino a questo totale |

## Esecuzione

Nello stack (consigliato):

```powershell
docker compose --profile ingestion run --rm ingestion          # tutte le 20 località
docker compose restart mcp_server                               # obbligatorio: rilegge il catalogo dei filtri
```

Opzioni (si accodano al comando):

| Opzione | Effetto |
|---|---|
| `--refresh` | Riscarica le pagine anche se sono in cache |
| `--solo-chunk` | Solo download, pulizia e chunk (`data/processed/chunks.jsonl`): niente embedding né Qdrant |
| `--localita NOME ...` | Solo queste località. **Attenzione:** l'indicizzazione **ricrea la collezione da zero**, quindi in Qdrant restano solo le località indicate. Per l'indice completo eseguire senza `--localita`. |

Esito atteso: una riga per località (`chunk=…`) e infine `Indicizzati 300 chunk in 'wikivoyage_fvg' (vettori a 768
dimensioni)`. Se una località non produce chunk l'ingestione termina con errore e non tocca Qdrant.

Controllo:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:6333/collections/wikivoyage_fvg/points/count `
  -ContentType 'application/json' -Body '{"exact":true}'   # atteso: count = 300
```

## Dopo una reindicizzazione

Il server MCP legge il catalogo località → sezioni (i `filtri_proposti`) **una volta sola**, al primo uso: dopo ogni
ingestione riavviare `mcp_server`, altrimenti propone le sezioni dell'indice precedente.

## Verifica del recupero

Con Qdrant indicizzato e LM Studio acceso, dalla radice del repository sull'host (fuori da Docker gli indirizzi
sono quelli locali; `RICERCA_FINTA` non conta):

```powershell
$env:QDRANT_URL = "http://localhost:6333"
$env:EMBEDDING_BASE_URL = "http://localhost:1234/v1"
python mcp_server/tests/verifica_retrieval.py --punteggi
```

Esito atteso: `hit@k` ≥ 80% (default di `--soglia-hit`) sui casi con fonte attesa; misura del 2026-12-11: 94% su 17 casi, controlli negativi tutti ok, uscita 0. Le fasce
(accettato / da affinare / sotto soglia / errore) si leggono dall'esito dello strumento. Il caso `li-dormire` è un
fallimento atteso (limite noto, vedi `docs/valutazione.md`).

## Test

```powershell
docker run --rm -v "${PWD}:/app" -w /app python:3.11-slim sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
```

Nessuna rete né servizio: Wikivoyage, LM Studio e Qdrant sono simulati.
