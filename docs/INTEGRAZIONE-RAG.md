# Integrazione della parte RAG — cosa devono fare gg e Tom

Documento per i colleghi (e per le loro sessioni di Claude). Stato al 2026-12-11.
Riepilogo rapido in testo semplice: `LEGGIMI-INTEGRAZIONE-RAG.txt` nella radice. Panoramica del modulo: `docs/RAG.md`.

**Come trovare i punti nel codice:** ogni intervento richiesto è marcato con un commento
`INTEGRAZIONE-RAG[<chi>-<n>]` (es. `INTEGRAZIONE-RAG[gg-2]`) che rimanda alla voce omonima qui sotto.
Ricerca: `git grep -n "INTEGRAZIONE-RAG\["`.

---

## 1. Cosa è cambiato (in breve)

| Area | Cambiamento | Dove |
|---|---|---|
| Ingestione | Wikivoyage → pulizia → chunk → embedding (nomic) → Qdrant, collezione `wikivoyage_fvg` (300 punti, 20 località) | `ingestion/` |
| Ricerca | `cerca_luoghi` con `RICERCA_FINTA=0` interroga Qdrant (`ricerca_qdrant.cerca`, solo httpx) | `mcp_server/mcp_server/ricerca_qdrant.py` |
| Piano filtri | Ogni risultato porta `affinamento {necessario, motivo, filtri_proposti}`: **accettato solo con località e sezione e punteggio ≥ 0,74**; altrimenti un affinamento, poi reindirizzare l'utente ai filtri | `ricerca_qdrant.py`, descrizione di `cerca_luoghi` in `server.py` |
| Catalogo dei filtri | Località → sezioni con passaggi, letto da Qdrant al primo uso e tenuto in memoria | `Ricerca._catalogo()` |
| Traccia | `tool_calls` con `id`, `eseguita_il`, `dettaglio` (incl. `affinamento_necessario`); log del server con `chiamata_id` | `uscita.py`, `graph.py`, `server.py` |
| Fonti | Solo fonti **citate** nella risposta e mai da risultati da affinare | `uscita.raccogli_fonti` |
| Fedeltà (diagnostica) | Tre chiavi nuove in `rispondi()`: `citazioni_non_valide`, `dati_non_trovati`, `fatti_critici_non_citati` | `uscita.py`, `agente.py` |
| Prompt | Orari, giorni di apertura/chiusura, gratuità e prezzi **copiati tra «»** dal passaggio | `FRASE_ORARI_PREZZI` in `prompts.py` |

Decisioni e misure: `REPORT-D-R.md` (§5 piano filtri e prova di tenuta, §6 lacune). Limiti: `docs/valutazione.md`.

### Contratto di `cerca_luoghi` (firma invariata)

```json
{"risultati": [{"id": "…", "testo": "…", "localita": "Aquileia", "titolo": "Aquileia", "sezione": "Cosa vedere",
                "sottosezione": null, "url": "https://it.wikivoyage.org/wiki/Aquileia#Cosa_vedere",
                "versione": "<revisione della pagina, intero>", "indice_chunk": "<intero>", "punteggio": 0.78}],
 "errore": null, "messaggio": null, "k_richiesto": 5, "k_usato": 5,
 "affinamento": {"necessario": true, "motivo": "senza_sezione",
                 "filtri_proposti": [{"localita": "Aquileia", "sezioni": ["Da sapere", "Come arrivare", "Cosa vedere"]}]},
 "chiamata_id": "…", "eseguita_il": "2026-12-11T10:00:01Z", "n_risultati": 1, "punteggio_massimo": 0.78}
```

`motivo`: `senza_sezione`, `senza_localita`, `sotto_soglia` oppure `null` (accettato). Sezione che la località non ha
→ `errore: "nessun_risultato"` con `filtri_proposti` al primo livello. La ricerca finta (`RICERCA_FINTA=1`) non ha
`affinamento`: va trattato come non necessario.

### Nuove chiavi del ritorno di `rispondi()`

| Chiave | Tipo | Significato |
|---|---|---|
| `citazioni_non_valide` | lista di stringhe | Citazioni "Località, Sezione" della risposta senza passaggio restituito |
| `dati_non_trovati` | lista di stringhe | Orari, prezzi, telefoni, anni, URL delle frasi citate assenti dai passaggi |
| `fatti_critici_non_citati` | lista di stringhe | Citazioni «…» assenti dai passaggi e fatti critici scritti fuori virgolette |

Sono **solo diagnostica**: la risposta all'utente non cambia. Liste vuote = nessun problema rilevato.

---

## 2. Azioni per gg (agente e server MCP)

Le modifiche ai tuoi file sono in **un solo commit** sul ramo `rag-ricerca`, costruito direttamente sopra il tuo
`dev/gg` (`5ed662b`): ricerca su Qdrant e test, collegamento del server MCP, agente (`tool_calls` e controlli di
fedeltà). Se `dev/gg` non è avanzato nel frattempo, l'unione è un **avanzamento diretto, senza conflitti**:

```
git fetch origin
git switch dev/gg
git merge --ff-only origin/rag-ricerca     # se rifiuta, dev/gg è avanzato: usare git merge origin/rag-ricerca
```

| Voce | Cosa fare | Dove | Verifica |
|---|---|---|---|
| **gg-1** | Rivedere il commit di `rag-ricerca` e unirlo in `dev/gg` (comandi sopra) | `mcp_server/`, `backend/app/agent/` | da `mcp_server/`: `pytest tests -q` → 179 passati, 3 saltati; da `backend/`: `pytest tests/agent -q` → 174 passati, 21 saltati |
| **gg-2** | Esporre `filtri_proposti` in `rispondi()`: quando l'ultima ricerca ha `affinamento.necessario` (o `nessun_risultato` con `filtri_proposti`), restituirli in una chiave `filtri_proposti` perché l'interfaccia li mostri | `agente.py` (`_uscita`) | test: risposta dopo un affinamento fallito contiene `filtri_proposti` non vuoto |
| **gg-3** | Imporre nel codice **al massimo 1 affinamento** per domanda (oggi è solo una regola nel testo della descrizione): contare le chiamate a `cerca_luoghi` con `affinamento.necessario` e, alla seconda, non eseguire un'altra ricerca ma chiudere con il reindirizzamento | `graph.py` (nodo strumenti) | test con modello finto che chiede 3 ricerche: la terza non parte |
| **gg-4** | Tenere `SEZIONI_CORPUS` uguale a `SEZIONI` del server (le citazioni si riconoscono da lì) | `uscita.py` | se cambiano le sezioni del corpus, aggiornare entrambi |
| **gg-5** | Prove reali dell'agente con la ricerca vera (`RICERCA_FINTA=0`, Qdrant indicizzato, LM Studio): misurare scelta della sezione, rispetto della regola «» e le tre chiavi diagnostiche | stack locale | riportare i numeri in `docs/valutazione.md` |

## 3. Azioni per Tom (backend, database, interfaccia, stack)

| Voce | Cosa fare | Dove | Verifica |
|---|---|---|---|
| **Tom-1** | Salvare con il messaggio dell'assistente le nuove chiavi di `rispondi()` (`citazioni_non_valide`, `dati_non_trovati`, `fatti_critici_non_citati`; più `filtri_proposti` dopo gg-2) e i campi nuovi di ogni voce di `tool_calls` (`id`, `eseguita_il`, `dettaglio`) | modelli DB, router conversazioni | una conversazione ricaricata mostra gli stessi valori |
| **Tom-2** | Interfaccia: mostrare `filtri_proposti` come scelte cliccabili (prima la località, poi la sezione); la scelta parte come messaggio successivo dell'utente (es. "Aquileia › Cosa vedere") e vince su quella del modello | `frontend/` | clic su una sezione → nuova risposta con quella sezione |
| **Tom-3** | Stack: nel tuo `docker-compose.yml` Qdrant ha già il volume; aggiungere `restart: unless-stopped` a `qdrant`. In `.env` per l'uso reale: `RICERCA_FINTA=0`. Dopo ogni reindicizzazione **riavviare `mcp_server`** (il catalogo dei filtri si legge una volta) | `docker-compose.yml`, `.env` | `docker compose restart mcp_server` dopo l'ingestione |
| **Tom-4** | Primo avvio: i dati di Wikivoyage **non sono nel repository** (`data/` è ignorato da Git). Va eseguita l'ingestione: `docker compose --profile ingestion run --rm ingestion` (serve `WIKI_USER_AGENT`, vedi §4) | `.env`, `ingestion/README.md` | `POST /collections/wikivoyage_fvg/points/count` → 300 |
| **Tom-5** | Aggiungere nel README della radice un rimando a questo documento e a `ingestion/README.md` | `README.md` | — |

Variabili della parte RAG (già in `.env.example`): `QDRANT_URL`, `QDRANT_COLLECTION`, `EMBEDDING_BASE_URL`,
`EMBEDDING_MODEL`, `EMBEDDING_DOC_PREFIX`, `EMBEDDING_QUERY_PREFIX`, `RAG_SCORE_THRESHOLD` (0.5, pavimento),
`RAG_SOGLIA_ACCETTAZIONE` (0.74), `RICERCA_FINTA`, `WIKI_USER_AGENT`, `WIKI_PAUSA_S`, `DATA_DIR`, `CHUNK_*`.

**Conflitto atteso al merge:** `.env.example` (variabili RAG da `rag`, variabili dell'agente da `dev/gg`): tenere
entrambe le parti, sono variabili diverse.

## 4. Decisioni ancora aperte (team)

- `WIKI_USER_AGENT`: contatto del team (URL e/o email) da inserire nel formato `NomeProgetto/0.1 (https://sito-o-repo; email-del-team) python-httpx/0.28.1`
  (Wikimedia Foundation User-Agent Policy; obbligatorio per scaricare da Wikimedia).
- Modello di chat del gruppo (`qwen2.5-7b-instruct` nel README di Tom, `gemma-4` usato da gg; contesto ≥ 16384).
- Strategia di unione dei rami in `main` e ordine dei merge (proposta: prima `dev/gg` e `dev/Tom`, per ultimo il RAG).

## 5. Cosa NON cambiare senza riparlarne

- La firma di `cerca_luoghi(query, localita, sezione, k)` e il formato del risultato (sopra).
- La regola di accettazione (località **e** sezione, ≥ `RAG_SOGLIA_ACCETTAZIONE`): la soglia è un **segnale per
  affinare, non una garanzia**; la prova di tenuta è in `REPORT-D-R.md` §5.
- Reranker e giudice LLM sono **esclusi** per scelta: la pertinenza si gestisce con filtri esatti.
