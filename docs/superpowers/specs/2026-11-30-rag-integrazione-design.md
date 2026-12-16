# Integrazione del RAG nel progetto ChatbotFVG: design

Data: 2026-11-30 · Stato: design approvato; aggiornato il 2026-11-30 dopo la lettura del ramo `dev/gg` del collega
(agente e server MCP già pronti). Ambito: parte "Documenti e retrieval" (RAG) e il suo punto di innesto con le parti dei colleghi.

## 1. Obiettivo e perimetro

Consegnare la parte RAG in modo che si innesti nello stack Docker del team entro **1–2 settimane**:
indicizzazione ripetibile delle pagine Wikivoyage in Qdrant, ricerca su Qdrant da collegare a `cerca_luoghi`,
verifica del retrieval con casi di prova.

**Perimetro (A + B):**
- `ingestion/`: pipeline di ingestione (ramo `rag`).
- `mcp_server/mcp_server/ricerca_qdrant.py`: la `cerca` reale, con la stessa firma della ricerca finta del collega (ramo `rag-ricerca`,
  basato su `origin/dev/gg`), più test, casi di prova e script di verifica del retrieval.
- Documentazione: sezione ingestione del README, righe 1, 3 (solo ricerca), 4 e 5 di `docs/valutazione.md`.
- Un commit isolato di collegamento (`_ricerca_vera` in `server.py`, un test, il README del server), che il collega rivede e applica.

**Fuori perimetro** (dei colleghi, già presenti su `dev/gg` e `dev/Tom`): server MCP e registrazione dei tool (`cerca_luoghi`,
`meteo`, `distanza`), agente LangGraph, controllo "fonti citate ⊆ risultati dei tool call", API e frontend.

**Requisiti della traccia coperti dal RAG:** chunk con metadati interrogabili con filtri; fonte con documento e sezione
in ogni risultato; assenza di evidenze dichiarata, non inventata; errori e risultati vuoti espliciti; indice ripetibile;
avvio e ingestione documentati nel README.

## 2. Decisioni prese

| Tema | Decisione |
|---|---|
| Scadenza | 1–2 settimane |
| Ordine di lavoro | Contratto → fetta verticale su 3 località (Aquileia, Cividale, Duino) → scala a 20 → integrazione |
| Posizione della ricerca | `mcp_server/mcp_server/ricerca_qdrant.py`; `ricerca.py` del collega resta la ricerca finta (`RICERCA_FINTA=1`) |
| Contratto di `cerca` | Quello del collega: `cerca(query: str, localita: str, sezione: str, k: int) -> dict`, `""` = nessun filtro, campo `messaggio`, mai eccezioni |
| Dipendenze del server MCP | **Nessuna nuova**: Qdrant e LM Studio si interrogano con `httpx` (già fissato a 0.28.1) via API REST |
| Collegamento a `server.py` | Commit isolato che il collega rivede e applica; io non modifico i suoi file nel mio ramo di lavoro |
| Rami | `rag` (da `main`): ingestione, README, valutazione. `rag-ricerca` (worktree da `origin/dev/gg`): ricerca, test, verifica |
| Embedding | `text-embedding-nomic-embed-text-v1.5`; il test di retrieval decide se cambiarlo |
| Chunking | Strutturale: accorpa le sottosezioni piccole entro 1200 caratteri, spezza le grandi ai confini di paragrafo, ripete il nome delle voci lunghe di `Cosa vedere` e `Cosa fare`. Confronto delle granularità (`CHUNK_MAX_CHARS` 600, 1200, 2000) sempre eseguito nel Task 11 |
| Unione dei rami in `main` | **Aperta**, da concordare col team (`dev/Tom`, `dev/gg`, `rag`, `rag-ricerca`) |

## 3. Contratto

### 3.1 Funzione `cerca` e tool `cerca_luoghi`

Il tool `cerca_luoghi(query: str, localita: str = "", sezione: str = "", k: int = 5)` è **già registrato dal collega** in
`server.py`, con parametri `string`/`integer` e schemi senza `anyOf` (un suo test lo impone, per il modello piccolo).
Con `RICERCA_FINTA=0` chiama `_ricerca_vera`, che delega a `ricerca_qdrant.cerca`.

- **Parametri:** `query` obbligatoria; `localita` e `sezione` filtri facoltativi (`""` = nessun filtro); `k` intero da 1 a 10.
- **Risultato:** `{"risultati": [{"testo","localita","sezione","url","punteggio"}], "errore": null | codice, "messaggio": null | testo italiano}`.
  Ordinato per `punteggio` decrescente (coseno, 3 decimali). `localita`, `sezione` e `url` sono sempre valorizzati (le fonti mostrate
  all'utente nascono da qui); l'`url` include l'ancora della sezione. Con errore, `risultati` è `[]`.
- **Errori** (costanti di `mcp_server/errori.py`):

| Codice | Quando |
|---|---|
| `nessun_risultato` | nessun passaggio sopra la soglia, o Qdrant non trova nulla con i filtri dati |
| `localita_non_coperta` | `localita` non riconosciuta da `localita_canonica` |
| `argomento_non_valido` | `k` non intero o fuori da 1–10; `query` vuota; `sezione` sconosciuta (il messaggio elenca le valide) |
| `ricerca_non_disponibile` | Qdrant o LM Studio non raggiungibili, in timeout o con risposta non valida; errore imprevisto |

- **Sezioni valide** (15, misurate su 19 pagine: 14 H2 presenti in tutte, "Cosa fare" in 18 su 19, "Informazioni utili" in 7 su 19;
  "Altri progetti" è scartata perché non informativa): Da sapere, Come orientarsi, Come arrivare, Come spostarsi, Cosa vedere, Cosa fare,
  Eventi e feste, Acquisti, Come divertirsi, Dove mangiare, Dove alloggiare, Sicurezza, Come restare in contatto, Nei dintorni, Informazioni utili.
- **Normalizzazione di `sezione`:** senza distinzione di maiuscole e accenti. **"Da vedere" è accettato come sinonimo di "Cosa vedere"**:
  la descrizione del tool del collega cita "Da vedere", ma nelle pagine reali la sezione si chiama "Cosa vedere". Nei risultati compare sempre
  il nome reale. Si propone al collega di aggiornare l'esempio nella descrizione del tool.
- **Normalizzazione di `localita`:** `localita_canonica` del collega (nome esatto, alias "Aurisina"/"Arzene", o inizio univoco: "Cividale", "Lignano").

### 3.2 Payload Qdrant (collezione `wikivoyage_fvg`)

Campi per chunk: `source` (URL della pagina con ancora), `title` (titolo Wikivoyage), `localita` (nome canonico del README, chiave di filtro),
`section` (H2), `subsection` (H3, opzionale), `version` (`lastrevid` della pagina), `chunk_index`, `text`,
`doc_type` (tipo di documento: `guida_turistica` per tutto il corpus).
Si assume che "action" nell'elenco di campi della traccia sia un refuso per `section`.
Vettore a 768 dimensioni (lette dalla prima risposta, non fissate a mano), distanza coseno, indici di payload su `localita`, `section`, `doc_type` (keyword) e `version` (intero).
Ogni record del risultato porta il testo del chunk e i suoi metadati (`id`, `titolo`, `sottosezione`, `versione`, `indice_chunk` in più rispetto ai cinque
del README); l'agente legge solo `localita`, `sezione` e `url`. `k` oltre 10 è ridotto a 10 e la riduzione è scritta nel risultato.
I filtri `versione` e `tipo_documento` sono parametri facoltativi della ricerca (non di `cerca_luoghi`, la cui firma resta quella concordata).
Traccia di ogni chiamata: la ricerca aggiunge a ogni risultato, anche d'errore, `chiamata_id` (UUID), `eseguita_il` (UTC), `n_risultati` e
`punteggio_massimo`; le voci di `tool_calls` dell'agente portano `id` (assegnato dal modello), `eseguita_il` e `dettaglio` (blocchi di
collegamento, file del collega); la riga di log del server MCP riporta `chiamata_id`. Il criterio di uso corretto è una funzione con test
(`verifica_uso_strumento.py`) ed è scritto in `docs/valutazione.md`. Il salvataggio di `tool_calls` nel database spetta a `dev/Tom`.
Gli alias delle località non sono nel payload:
li risolve `localita_canonica`.

### 3.3 Variabili `.env`

| Variabile | Default | Funzione |
|---|---|---|
| `WIKI_USER_AGENT` | nessuno, obbligatoria | User-Agent identificativo per l'API di Wikivoyage, fornito dal team |
| `WIKI_PAUSA_S` | 5 | Pausa in secondi tra le richieste all'API di Wikivoyage |
| `DATA_DIR` | `/data` | Cartella dati: cache delle pagine in `raw/wikivoyage/`, chunk prodotti in `processed/` (entrambe già escluse da `.gitignore`) |
| `EMBEDDING_DOC_PREFIX` | `search_document:` | Prefisso dei chunk in ingestione; il codice aggiunge lo spazio (docker compose toglie gli spazi finali ai valori); vuoto = modello senza prefissi |
| `EMBEDDING_QUERY_PREFIX` | `search_query:` | Prefisso delle query, stesse regole |
| `CHUNK_MIN_CHARS` | 250 | Sotto questa lunghezza si fonde con le sezioni sorelle |
| `CHUNK_MAX_CHARS` | 2000 | Sopra questa lunghezza si spezza ai confini di paragrafo |
| `CHUNK_OVERLAP_CHARS` | 200 | Overlap, solo se si taglia dentro un paragrafo |
| `CHUNK_MERGE_CHARS` | 1200 | Sottosezioni e paragrafi vicini della stessa sezione si accorpano finché il totale resta entro questo valore |
| `RAG_SCORE_THRESHOLD` | 0.5 | Pavimento sul punteggio coseno: sotto, il passaggio si scarta (decisione dell'utente, 2026-12-01). Dal 2026-12-02 il punteggio è dichiarato come somiglianza, non pertinenza: su 80 casi nessuna soglia separa pertinenti ed estranee. Dal 2026-12-11 la pertinenza la decide il piano filtri: accettazione con sezione indicata e punteggio ≥ 0,74, altrimenti affinamento e poi reindirizzamento ai filtri (`REPORT-D-R.md` §5) |
| `RICERCA_FINTA` | 1 | Già del collega; `0` attiva la ricerca vera. In `.env.example` va resa esplicita |

Già presenti in `.env.example` e riusate: `QDRANT_URL`, `QDRANT_COLLECTION`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`.

## 4. Pipeline di ingestione (`ingestion/`)

Struttura prevista: `ingestion/ingestion/{localita,wikivoyage,pulizia,chunking,embedding,payload,indicizza,config}.py` più `__main__.py`
con opzioni `--localita`, `--refresh` e `--solo-chunk` (download e chunking senza embedding né Qdrant), Dockerfile e requirements.
Il codice è in `docs/superpowers/plans/2026-11-30-rag-integrazione.md`. L'ingestione usa `qdrant-client` (immagine propria,
indipendente dal server MCP).

1. **Input.** `localita.py` associa a ognuna delle 20 località nome canonico, titolo Wikivoyage e alias (usati dalla CLI).
   Titoli diversi dal README: Grado → "Grado (Italia)", Duino-Aurisina → "Duino", Valvasone Arzene → "Valvasone".
2. **Acquisizione.** API MediaWiki, estratti in testo semplice e `lastrevid`. Pausa di 5 s tra le richieste,
   backoff esponenziale sugli errori 429, cache JSON in `/data/raw/wikivoyage/`. Un rilancio non riscarica senza `--refresh`. Il client usa **HTTP/2** (`crea_client_http`): Wikimedia risponde 403 ("robot policy") alle richieste `httpx` in HTTP/1.1 anche con uno User-Agent valido, mentre HTTP/2, `curl` e `urllib` passano (verificato dal vivo il 2026-12-01). Lo `WIKI_USER_AGENT` scelto è generico, senza dati del progetto.
3. **Pulizia.** Normalizzazione di spazi e righe vuote, rimozione del marcatore numerico delle voci **solo quando è
   preceduto da uno spazio** (come in "Cosa vedere"), scarto di "Altri progetti"; restano nome, indirizzo, prezzi e orari.
   Residuo noto, verificato sui dati reali: nelle liste brevi (Poste, Farmacia, Dove mangiare) il marcatore non ha spazio
   iniziale e resta nel testo; rimuoverlo corromperebbe testi come "25 Aprile: festa della Liberazione".
4. **Chunking.** Confine: H2 → `section`, H3 → `subsection`, poi paragrafo (una voce "Cosa vedere" è un paragrafo, quindi
   spezzare ai confini di paragrafo equivale a spezzare ai confini di voce). Il testo che precede la prima intestazione va
   nella sezione `Da sapere`.
   - **Accorpamento** (decisione del 2026-12-01): sottosezioni e paragrafi vicini dello stesso H2 si uniscono finché il totale
     resta entro `CHUNK_MERGE_CHARS` (1200, mai oltre `CHUNK_MAX_CHARS`); un pezzo sotto `CHUNK_MIN_CHARS` si unisce al successivo
     anche oltre quel limite, purché entro `CHUNK_MAX_CHARS`. Con 1000 "Come arrivare" di Aquileia (1161 caratteri) restava in 2 chunk;
     con 1200 diventa 1.
   - **Divisione:** un paragrafo sopra `CHUNK_MAX_CHARS` si spezza per riga e poi per frase, con overlap.
   - **Voci lunghe** (decisione del 2026-12-01): nelle sezioni `Cosa vedere` e `Cosa fare`, ogni pezzo successivo al primo di una voce
     spezzata comincia con `{nome della voce} (continua): `. Il nome è il testo iniziale fino alla prima virgola o al primo punto
     (al più 8 parole). Nelle altre sezioni non si ripete nulla.
   - `CHUNK_MAX_CHARS` vale prima di overlap e nome ripetuto: un chunk può superarlo di `CHUNK_OVERLAP_CHARS` più la lunghezza del nome.
5. **Embedding.** Testo = `EMBEDDING_DOC_PREFIX` + `{località} › {sezione} › {sottosezione}` + corpo; nel payload resta il testo pulito.
6. **Indicizzazione.** Ricreazione della collezione a ogni esecuzione (con `--localita` l'indice contiene solo quelle località).
   ID dei punti deterministici (UUID5 di URL della pagina senza ancora, `version` e `chunk_index`). Report finale (chunk per
   località, minimo, mediana e massimo di lunghezza) ed exit code ≠ 0 se una località non produce chunk. Un avviso `ATTENZIONE`
   segnala le sezioni fuori da `SEZIONI_ATTESE`. Il dump dei chunk è sempre scritto in `processed/chunks.jsonl`.

**Misurato** (2026-12-01, regole definitive su tutte le 20 pagine reali): 300 chunk, mediana di 632 caratteri, 73 chunk sotto i 250 e 33 sotto i 100
(voci legittime: Poste, Farmacia, elenchi "Nei dintorni"), 4 sopra i 2000 per effetto di overlap e nome ripetuto, nessuna sezione fuori da
`SEZIONI_ATTESE`. Nelle 87 voci di `Cosa vedere` e `Cosa fare` il nome si estrae in 81 casi, compresi tutti i 13 paragrafi sopra i 2000
caratteri. La ricreazione rende la ricerca indisponibile durante l'ingestione: accettabile per un job una tantum.

**Mappa del corpus** (misurata): la documentazione è concentrata in `Da sapere` (narrativa) e `Cosa vedere` (72% di voci numerate;
74 voci in tutto, mediana 820 caratteri, massimo 4758). Sono sottili 7 località su 20 (meno di 800 parole: Palmanova, Spilimbergo, Duino,
Sacile, Cividale, San Daniele, Pordenone): per loro mancano le fonti, non il chunking. Trieste ha `Cosa vedere` sotto le 100 parole e
Pordenone una sola sezione sopra le 100. I documenti leggibili e l'anteprima dei chunk sono in `data/raw/corpus_leggibile/` e
`data/processed/anteprima_chunk/` (ignorate da git).

## 5. Interrogazione (`mcp_server/mcp_server/ricerca_qdrant.py`)

`cerca(query, localita, sezione, k)` restituisce il dict del contratto; non solleva mai eccezioni. Riusa dal pacchetto del collega
`LOCALITA_CORPUS`, `localita_canonica`, `K_MIN`/`K_MAX`, `normalizza` e le costanti e funzioni di `errori.py`.

1. Valida `k` (intero 1–10) e `query` non vuota; altrimenti `argomento_non_valido`.
2. `localita` non vuota → `localita_canonica`; ignota → `localita_non_coperta`. `sezione` non vuota → normalizzata (alias "Da vedere");
   ignota → `argomento_non_valido`, con l'elenco delle valide nel `messaggio`.
3. Embedding della query con `EMBEDDING_QUERY_PREFIX` (endpoint `/embeddings` di LM Studio), stesso modello dell'ingestione.
4. `POST {QDRANT_URL}/collections/{QDRANT_COLLECTION}/points/search` con `vector`, `limit=k`, `with_payload=true` e, se ci sono filtri,
   `filter.must` su `localita` e `section`.
5. Scarta i punti con payload incompleto o `punteggio` sotto `RAG_SCORE_THRESHOLD`; se non resta nulla → `nessun_risultato`.
6. Qdrant o LM Studio non raggiungibili, in timeout, 4xx/5xx o con risposta non valida → `ricerca_non_disponibile`, senza stack trace
   al modello (il dettaglio va nel log su stderr). Un errore imprevisto produce lo stesso risultato.

**Nessun allargamento automatico dei filtri**: se `localita` + `sezione` non producono risultati la risposta è `nessun_risultato`;
l'agente può riprovare senza filtro.

**Fasce di pertinenza** (decisione dell'utente, 2026-12-01), sul punteggio coseno (scala 0–10 = punteggio × 10, assunzione da confermare):

| Punteggio | Scala | Fascia |
|---|---|---|
| ≥ 0,8 | 8–10 | molto pertinente |
| da 0,6 a 0,8 | 6–8 | utilizzabile |
| da 0,5 a 0,6 | 5 | documentazione in più |
| < 0,5 | sotto 5 | non pertinente: è la soglia, il passaggio si scarta |

La soglia 0,5 è fissata, non calibrata: il test controlla che separi le query con fonte attesa da quelle fuori corpus. Se non le separa si riportano i numeri all'utente e la decisione è sua, perché i punteggi coseno non hanno la stessa scala in modelli diversi. Lo script di verifica mostra punteggio e fascia del primo risultato e un riepilogo per fascia; non cambia il formato del risultato del tool.

**Top-k, rank fusion e reranking.** Il top-k è `k` (1–10, predefinito 5) con `limit=k` su Qdrant. Rank fusion (che richiede una seconda classifica, per esempio BM25 accanto agli embedding) e reranking sono **fuori dal piano base**: nel gate del Task 11 si misura l'hit@10 oltre all'hit@5 (`verifica_retrieval.py --k 10`). Hit@5 sotto l'80% con hit@10 sopra indica un problema di ordine (reranking); hit@10 anch'esso sotto indica un problema di recupero (ricerca ibrida con RRF). In entrambi i casi si propone un task all'utente prima di implementare.

Il collegamento a `server.py` è `_ricerca_qdrant.cerca(query, localita, sezione, k)` dentro `_ricerca_vera` (due punti del file e un test).

## 6. Verifica del retrieval

- `mcp_server/tests/casi_retrieval.json`: per ogni caso id, query, filtri opzionali, `k`, fonti attese (`localita` e `sezione`) ed
  eventuale errore atteso.
- `mcp_server/tests/verifica_retrieval.py`: script semplice, senza pytest. Chiama `cerca`, stampa una tabella, calcola l'hit@k ed esce
  con codice ≠ 0 sotto i criteri.
- 22 casi in italiano scritti leggendo i chunk reali: 16 con fonte attesa (tra cui l'alias "Da vedere" e due con filtro `sezione`),
  3 fuori corpus, 1 località non coperta, 1 sezione sconosciuta, 1 Qdrant irraggiungibile.
- **Criteri di accettazione:** hit@5 ≥ 80% sui casi con fonte attesa, 100% sugli errori attesi.
- Alimentano i casi 1, 4 e 5 di `docs/valutazione.md`; per il caso 3 si fornisce solo la parte di ricerca.

## 7. Piano per fasi

Giorni relativi, perché la data di inizio non è fissata.

| Fase | Giorni | Contenuto | Ramo | Dipendenza dai colleghi |
|---|---|---|---|---|
| 0. Allineamento | G1 | Risposta al collega sul contratto; decisioni su unione dei rami e `WIKI_USER_AGENT`. | — | Risposta del team |
| 1. Fetta verticale: ingestione | G1–G3 | `localita.py` con 20 località, fetch con cache, pulizia, chunking, embedding, indicizzazione di Aquileia, Cividale e Duino. | `rag` | Nessuna |
| 2. Ricerca reale | G3–G4 | `ricerca_qdrant.py`, ~11 casi della fetta, controllo della soglia 0,5 e delle fasce. | `rag-ricerca` | `dev/gg` (già disponibile) |
| 3. Scala e taratura | G5–G6 | 20 località, chunking e soglia tarati, 22 casi. Decisione sul modello di embedding se l'hit@5 è sotto il criterio. | entrambi | Nessuna |
| 4. Integrazione | G7–G8 | Commit isolato di collegamento, README, `valutazione.md`, prova end-to-end dopo l'unione dei rami. | entrambi | Applicazione del collegamento; unione dei rami |
| Buffer | G9–G10 | Imprevisti e rifiniture | | |

I test di coerenza tra `SEZIONI`/`LOCALITA_CORPUS` e l'ingestione si saltano finché `ingestion/` non è nello stesso albero:
vanno eseguiti senza skip dopo l'unione dei rami.

## 8. Rischi e punti aperti

Rischi in ordine di impatto:
1. **Qualità del retrieval su testo italiano.** La model card ufficiale di nomic-embed-text-v1.5 dichiara `language: en`.
   Mitigazione: test hit@k già in Fase 2, con gate sul modello in Fase 3.
2. **Il collegamento dipende dal collega.** Il commit isolato va rivisto e applicato da lui; senza, `cerca_luoghi` resta sulla ricerca finta.
3. **Corpus sottile su alcune località** (Cividale 493 parole, Pordenone 358). I casi di prova ne tengono conto e "Limiti noti" lo dichiara.
4. **Rate limit di Wikimedia.** Mitigazione: pausa di 5 s, backoff, cache.
5. **Conflitti di merge:** `dev/gg` e `dev/Tom` aggiungono entrambi `backend/app/__init__.py` e `backend/app/agent/__init__.py`;
   `.env.example` è condiviso (lo modifico nei Task 7 e 11).

Punti aperti: strategia di unione dei rami in `main`; assegnazione di `WIKI_USER_AGENT`; data di inizio e di consegna;
se il collega aggiorna l'esempio "Da vedere" nella descrizione del tool.

## 9. Fatti verificati e non verificati

**Verificati**
- Model card ufficiale `nomic-ai/nomic-embed-text-v1.5` su Hugging Face: il prefisso di task è obbligatorio
  (`search_document:` per i documenti, `search_query:` per le query); dimensione predefinita 768; metadato `language: en`.
- API MediaWiki di it.wikivoyage, 20 pagine su 20 misurate: ~36.000 parole nelle sezioni informative; 245 sezioni in 14 pagine con mediana di 30 parole
  (il 49% sotto le 30, 20 sopra le 300, massimo 1.650); 14 H2 presenti in tutte le pagine.
- Esistenza e titoli di "Grado (Italia)", "Duino" e "Valvasone". "Duino-Aurisina" e "Valvasone Arzene" risultano mancanti.
- Gli estratti conservano nome, indirizzo, prezzi e orari delle voci (verificato su Aquileia, "Cosa vedere").
- Ramo `origin/dev/gg` (lettura del codice, nulla eseguito): `cerca_luoghi` registrato in `server.py` con parametri `string`/`integer`;
  `_ricerca_vera` è un segnaposto; `ricerca.py` espone `LOCALITA_CORPUS`, `localita_canonica`, `K_MIN`/`K_MAX`; `errori.py` ha i quattro
  codici di ricerca; `requirements.txt` fissa `httpx==0.28.1` ed è verificato su Python 3.11 e 3.14.
- **Versioni allineate (2026-12-01):** `qdrant-client` 1.20.0 contro il server 1.12.4 emetteva un avviso di incompatibilità (le versioni maggiori devono coincidere e le minori differire al massimo di 1); fissato `qdrant-client==1.12.2`: 62 test e ingestione reale senza avvisi, stessi 33 ID. Il client porta con sé `grpcio-tools` e, su Windows, `pywin32`.
- **Task 8 dal vivo (2026-12-01):** 33 chunk di Aquileia, Cividale e Duino scaricati e indicizzati; endpoint `/embeddings` di LM Studio con vettori da **768** dimensioni già normalizzati; collezione con distanza coseno e indici `keyword` su `localita` e `section`; rilancio con gli stessi 33 ID; `POST /collections/{nome}/points/search` restituisce `result` (con `id`, `payload`, `score`, `version`), `status`, `time` e i filtri `must` funzionano. Punteggi coseno osservati con nomic: domande pertinenti 0,74–0,79 sul primo risultato corretto; domande fuori corpus (pizza, Colosseo) 0,63–0,68 sul primo risultato, quindi **una soglia di 0,5 non scarterebbe nulla**: il Task 10 misura la distribuzione su 22 casi e la decisione sulla soglia resta all'utente.
- Il codice di `ricerca_qdrant.py` e dei suoi test è stato eseguito contro il pacchetto reale estratto da `dev/gg`; le sette modifiche
  di collegamento si applicano esattamente ai file del collega.

**Non verificati**
- Qualità effettiva di nomic su testo italiano (la misura è il test di Fase 2).
- `test_server.py` del collega e le sue modifiche non sono stati eseguiti (manca `fastmcp`); `ricerca_qdrant.py` non è ancora stato provato contro il Qdrant reale.
- Policy completa di Wikimedia (la pagina della robot policy non è stata letta): è verificato solo che lo User-Agent generico scelto funziona con HTTP/2 e che con `httpx` in HTTP/1.1 si riceve 403.
- Disponibilità e comportamento in LM Studio di un eventuale modello multilingue; LM Studio che serve modello chat ed embedding insieme.
