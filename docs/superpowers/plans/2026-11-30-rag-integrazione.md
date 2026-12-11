# RAG: ingestione, ricerca e integrazione — Piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consegnare la parte RAG di ChatbotFVG: indice Qdrant ripetibile delle pagine Wikivoyage e ricerca su Qdrant pronta da collegare a `cerca_luoghi` (già registrato dal collega), con verifica del retrieval e documentazione.

**Architecture:** Due flussi su due rami. Ingestione (`ingestion/`, ramo `rag`, job una tantum): download con cache → pulizia → chunking strutturale → embedding con prefisso → ricreazione della collezione Qdrant `wikivoyage_fvg`. Ricerca (`mcp_server/mcp_server/ricerca_qdrant.py`, ramo `rag-ricerca` basato su `origin/dev/gg`): validazione → alias di località e sezione → embedding della query → `POST` REST a Qdrant → soglia → risultato con `messaggio`. Il collegamento a `server.py` è un commit isolato che il collega rivede e applica. Si lavora per fetta verticale su 3 località (Aquileia, Cividale, Duino), poi si scala a 20.

**Tech Stack:** Python 3.11 nei container (3.12 nel venv locale); ingestione: `httpx`, `qdrant-client`; ricerca nel server MCP: solo `httpx` (nessuna dipendenza nuova); `pytest`; Qdrant v1.12.4; LM Studio con `text-embedding-nomic-embed-text-v1.5`; API MediaWiki di it.wikivoyage.

**Spec:** `docs/superpowers/specs/2026-11-30-rag-integrazione-design.md`

## Global Constraints

- Due cartelle di lavoro. `$rag` = `C:\Users\Marco\Desktop\ChatbotFVG\ChatbotFVG`, ramo `rag` (da `main`): ingestione, README, valutazione, `.env.example`. `$ric` = `C:\Users\Marco\Desktop\ChatbotFVG\ChatbotFVG-ricerca`, worktree del ramo `rag-ricerca` (da `origin/dev/gg`, creato nel Task 9): `mcp_server/`. I Task 1–8 e 13 lavorano in `$rag`; i Task 9, 10 e 12 in `$ric`; il Task 11 usa entrambi.
- Stile (`.editorconfig`): UTF-8, fine riga LF, newline finale, 4 spazi in Python, 2 spazi in JSON e Markdown. Nel pacchetto `mcp_server/mcp_server/` si segue lo stile del collega: commenti con `#` sopra la riga, senza docstring.
- Lingua: commenti, messaggi e docstring in italiano; nomi di variabili, funzioni e campi esattamente come nel piano.
- Nessun nome di funzione, classe o variabile esportato da un modulo `src` deve cominciare con `test`: `pytest` lo raccoglierebbe come test se un file di test lo importa (è già successo con `testo_per_embedding`, ora `prepara_testo_embedding`).
- Collezione Qdrant `wikivoyage_fvg`: distanza coseno, dimensione del vettore letta dalla prima risposta del modello (768 per nomic, da confermare nel Task 8), indici di payload su `localita` e `section`.
- Payload di ogni punto: `source`, `title`, `localita`, `section`, `subsection`, `version`, `chunk_index`, `text`.
- Contratto di `cerca`: `cerca(query: str, localita: str, sezione: str, k: int) -> dict`; `""` = nessun filtro; risultato `{"risultati": [{"testo","localita","sezione","url","punteggio"}], "errore": null | codice, "messaggio": null | testo italiano}`; **mai eccezioni**. Codici (costanti di `mcp_server/errori.py`): `nessun_risultato`, `localita_non_coperta`, `argomento_non_valido`, `ricerca_non_disponibile`.
- `sezione`: nomi reali delle pagine Wikivoyage (15, in `SEZIONI`); "Da vedere" è un sinonimo accettato di "Cosa vedere"; una sezione sconosciuta dà `argomento_non_valido` con l'elenco delle valide nel `messaggio`.
- Nessuna dipendenza nuova nel server MCP: Qdrant e LM Studio si interrogano con `httpx` (già fissato a `0.28.1` dal collega) via API REST.
- Prefissi di task di nomic: `search_document:` (chunk) e `search_query:` (query); modello `text-embedding-nomic-embed-text-v1.5`.
- Chunking in caratteri: minimo 250, massimo 2000, overlap 200, accorpamento fino a 1200 (`CHUNK_MIN_CHARS`, `CHUNK_MAX_CHARS`, `CHUNK_OVERLAP_CHARS`, `CHUNK_MERGE_CHARS`). Le voci lunghe di `Cosa vedere` e `Cosa fare` ripetono il loro nome in ogni pezzo.
- API Wikivoyage: pausa di 5 s tra le richieste di rete, backoff esponenziale sugli errori 429, cache in `data/raw/wikivoyage/`, User-Agent da `WIKI_USER_AGENT` (obbligatoria, nessun default).
- Criteri di accettazione del retrieval: hit@5 ≥ 80% sui casi con fonte attesa; 100% sugli errori attesi.
- Soglia e fasce di pertinenza (decisione dell'utente, 2026-12-01): `RAG_SCORE_THRESHOLD=0.5`; sul punteggio coseno, da 0,8 **molto pertinente**, da 0,6 **utilizzabile**, da 0,5 **documentazione in più**, sotto 0,5 **non pertinente** (scartato). La scala 0-10 dell'utente è intesa come punteggio × 10 (assunzione da confermare con i punteggi reali).
  **Aggiornamento 2026-12-02 (decisione dell'utente):** su 80 casi etichettati (`casi_scala.json`) il coseno non separa pertinenti ed estranee (margine −0,109 sulla metà di taratura; il gruppo "località valida, tema non turistico" arriva a 0,787) e nessuna misura derivata lo porta sopra zero (migliore −0,075). Il requisito "pertinenti ≥ 8/10, estranee < 5/10" è ritirato: il punteggio è **somiglianza** dichiarata, le fasce sono solo descrittive, `RAG_SCORE_THRESHOLD=0.5` resta come pavimento di sicurezza e il giudizio di pertinenza spetta all'agente. Reranker in sospeso fino alle prove reali dell'agente.
  **Aggiornamento 2026-12-11 (decisione dell'utente):** opzione 3 (giudizio all'agente) **sostituita** dal piano filtri approvato (variante A, `REPORT-D-R.md` §5): accettazione solo con sezione indicata e punteggio ≥ 0,74; senza sezione o sotto 0,74 un solo affinamento, poi reindirizzamento dell'utente ai filtri località → sezione (catalogo località → sezioni ricavato da Qdrant dal server MCP, opzione A). Reranker e giudice LLM **esclusi**.
- Né rank fusion né reranking nel piano base: solo passi condizionali nel gate del Task 11 (hit@10 contro hit@5).
- **Nessun commit né push senza ordine esplicito dell'utente.** Gli step "Commit" si eseguono solo se autorizzati; mai `git add -A` o `git add .`, solo i file elencati.
- **Nessuna installazione di pacchetti senza il consenso dell'utente** (si scaricano da PyPI): i Task 1 e 12 lo richiedono in modo esplicito.
- Non modificare i file dei colleghi: nel ramo `rag` non ci sono; nel ramo `rag-ricerca` `server.py`, `test_server.py` e `mcp_server/README.md` si toccano **solo** nel commit isolato del Task 12, mai prima, e senza toccare `backend/`, `frontend/`, `docker-compose.yml`.

## Convenzioni dei comandi

Tutti i comandi sono PowerShell. All'inizio di ogni finestra definisci:

```powershell
$rag = "C:\Users\Marco\Desktop\ChatbotFVG\ChatbotFVG"
$ric = "C:\Users\Marco\Desktop\ChatbotFVG\ChatbotFVG-ricerca"
$py  = "$rag\venv\Scripts\python.exe"
```

I comandi dei Task 1–8 e 13 si eseguono con `Set-Location $rag`; quelli dei Task 9, 10 e 12 con `Set-Location $ric`. `$py` è il venv unico, creato nel Task 1 (stessa convenzione `venv/` del collega, già in `.gitignore`).

## Stato di verifica del codice di questo piano

Eseguito **in fase di redazione**:

- **Ingestione (Task 1–7):** 65 test passati con **`pytest 9.2.0` e `qdrant-client 1.12.2` reali** (Qdrant in modalità in memoria), compresi `esegui` e la configurazione. I Task 1–7 sono eseguiti nel repository (65 test). L'esecuzione con `pytest` reale ha trovato un errore che il mio mini-runner non vedeva: una funzione importata nei test il cui nome comincia con `test` veniva raccolta come test (rinominata in `prepara_testo_embedding`).
- **Ricerca nel server MCP (Task 9–10):** 56 test passati e 3 saltati contro il **pacchetto reale estratto da `origin/dev/gg`** (34 su `ricerca_qdrant.py`, 8 sulla verifica del retrieval, 14 sul criterio di uso corretto), con `httpx.MockTransport`; i tre test di coerenza con l'ingestione (sezioni, località, tipo di documento) si saltano senza `ingestion/` e con `ingestion/` copiata accanto passano tutti (37 + 8 + 14 = 59).
- **Collegamento (Task 12):** le modifiche a `server.py`, `test_server.py`, `uscita.py`, `graph.py`, ai due file di test dell'agente e ai tre README (server MCP, agente, radice) sono state applicate a copie dei file reali (testo trovato una sola volta, sintassi Python valida). I test di `test_server.py` e quelli del grafo dell'agente **non sono stati eseguiti**: mancano `fastmcp`, `langgraph`, `langchain-core` e `openai` (installazione da autorizzare); è stato eseguito in isolamento solo `test_uscita.py` con la modifica (13 passati: `uscita.py` importa solo `json`).
- **Task 8 eseguito dal vivo (2026-12-01):** download da it.wikivoyage di Aquileia, Cividale e Duino (33 chunk), embedding con LM Studio (768 dimensioni, vettori normalizzati), indicizzazione nel Qdrant 1.12.4 locale con indici di payload veri, rilancio con gli stessi ID, richiesta REST `POST /points/search` con filtri verificata. Ha trovato due problemi che nessun test simulato poteva vedere: Wikimedia risponde 403 alle richieste `httpx` in HTTP/1.1 (corretto con HTTP/2: `crea_client_http`) e `qdrant-client` 1.20.0 era incompatibile con il server 1.12.4 (avviso; corretto fissando `qdrant-client==1.12.2`, stessa versione minore del server: 62 test e ingestione reale senza avvisi).
- **Requisiti dello strumento (richiesta esplicita, 2026-12-01):** ogni record restituito porta il testo del chunk e i suoi metadati (`id`, `titolo`, `sottosezione`, `versione`, `indice_chunk` oltre ai cinque del README); `k` oltre 10 è ridotto a 10 con la riduzione scritta nel `messaggio` (`k_richiesto`, `k_usato`); i filtri `versione` e `tipo_documento` (payload `doc_type`, valore `guida_turistica`) sono parametri facoltativi **della ricerca**, non di `cerca_luoghi`, la cui firma concordata non cambia; località e sezione sbagliate elencano i valori validi; collezione assente e servizi non raggiungibili sono errori dello strumento senza traceback; la descrizione dello strumento (quando usarlo, come citare, cosa significa una lista vuota) è un blocco del commit di collegamento.
- **Traccia delle chiamate e criterio di uso corretto (richiesta esplicita, 2026-12-01):** ogni risultato della ricerca, anche d'errore, porta `chiamata_id` (UUID), `eseguita_il` (UTC), `n_risultati` e `punteggio_massimo`; le voci di `tool_calls` ricevono `id` (assegnato dal modello), `eseguita_il` e `dettaglio` (blocchi per `uscita.py` e `graph.py`, più i loro test e README); la riga di log del server MCP riporta `chiamata_id`. Il criterio di uso corretto è una funzione con test (`verifica_uso_strumento.py`: `ok`, `ko` o `da_verificare`) ed è scritto in `docs/valutazione.md`. Il salvataggio di `tool_calls` nel database spetta a `dev/Tom`.
- **Task 10–11 eseguiti dal vivo (2026-12-01):** indice completo (20 località, 300 chunk, 4 indici di payload), 27 casi di prova (17 con fonte attesa): hit@5 = hit@10 = 94% (16 su 17); `CHUNK_MAX_CHARS` 600, 1200 e 2000 danno lo stesso risultato (resta 2000); i casi fuori corpus raggiungono 0,713 contro un minimo atteso di 0,699, quindi nessuna soglia separa le due fasce (decisione dell'utente in sospeso); `li-dormire` (sezione-elenco senza filtro) è l'unico caso con fonte mancato.
- **Chunking:** provato su **tutte le 20 pagine reali** di it.wikivoyage (2026-12-01), con le regole definitive: 300 chunk (mediana 632 caratteri, 73 sotto i 250, 33 sotto i 100, 4 sopra i 2000 per overlap e nome ripetuto), nessuna sezione fuori da `SEZIONI_ATTESE`; il nome della voce si estrae in 81 dei 87 paragrafi di `Cosa vedere` e `Cosa fare`, compresi tutti i 13 sopra i 2000 caratteri.

**Non eseguito, da verificare nei task indicati:** `test_server.py` con le modifiche di collegamento (manca `fastmcp`); l'immagine e il compose completi dello stack (Task 13).

## Fasi e task

| Fase (spec §7) | Giorni | Task |
|---|---|---|
| 0. Allineamento | G1 | Task 0 |
| 1. Fetta verticale: ingestione | G1–G3 | Task 1–8 |
| 2. Ricerca reale | G3–G4 | Task 9–10 |
| 3. Scala e taratura | G5–G6 | Task 11 |
| 4. Integrazione | G7–G8 | Task 12–13 |
| Buffer | G9–G10 | — |

## Struttura dei file

Creati da questo piano. Nulla di ciò che appartiene ai colleghi viene modificato, se non nel commit isolato del Task 12.

| File | Ramo | Responsabilità |
|---|---|---|
| `ingestion/ingestion/localita.py` | `rag` | Le 20 località (nome canonico, titolo Wikivoyage, alias per la CLI) e `normalizza` |
| `ingestion/ingestion/pulizia.py` | `rag` | Pulizia del testo estratto |
| `ingestion/ingestion/chunking.py` | `rag` | Chunking strutturale, `Chunk`, `SEZIONI_ATTESE` |
| `ingestion/ingestion/wikivoyage.py` | `rag` | Download con cache, pausa e backoff |
| `ingestion/ingestion/embedding.py` | `rag` | Client degli embedding (LM Studio) |
| `ingestion/ingestion/payload.py` | `rag` | URL, ID deterministici e payload (funzioni pure) |
| `ingestion/ingestion/indicizza.py` | `rag` | Scrittura della collezione Qdrant |
| `ingestion/ingestion/config.py`, `__main__.py` | `rag` | Configurazione, orchestrazione e CLI |
| `ingestion/Dockerfile`, `.dockerignore`, `requirements*.txt`, `pytest.ini` | `rag` | Immagine e dipendenze |
| `mcp_server/mcp_server/ricerca_qdrant.py` | `rag-ricerca` | `cerca` reale su Qdrant (REST), con la firma della ricerca finta |
| `mcp_server/tests/test_ricerca_qdrant.py` | `rag-ricerca` | Test della ricerca |
| `mcp_server/tests/verifica_retrieval.py`, `casi_retrieval.json`, `test_verifica_retrieval.py` | `rag-ricerca` | Verifica del retrieval su casi con fonti ed errori attesi |
| `mcp_server/mcp_server/server.py`, `tests/test_server.py`, `mcp_server/README.md` (solo Task 12) | `rag-ricerca` | Collegamento: commit isolato per il collega |

---

### Task 0: Allineamento con il collega (nessun codice)

**Fase 0 · G1.** Il collega ha già indicato dove agganciare la ricerca e ha posto tre domande. Le risposte e le scelte già fatte sono qui.

**Interfaces:**
- Consumes: messaggio del collega (ramo `dev/gg`), spec §3 e §5.
- Produces: risposta inviata; decisioni su unione dei rami e `WIKI_USER_AGENT` riportate in spec §8.

- [ ] **Step 1: Invia questa risposta al collega**

```text
Risposte alle tre domande (dettagli: docs/superpowers/specs/2026-11-30-rag-integrazione-design.md, §3 e §5).

1. Firma e formato: vanno bene. Implemento cerca(query, localita, sezione, k) con "" per nessun filtro, campo "messaggio",
   codici nessun_risultato, localita_non_coperta, ricerca_non_disponibile, argomento_non_valido, e mai eccezioni. Riuso da
   ricerca.py LOCALITA_CORPUS, localita_canonica e K_MIN/K_MAX, e da errori.py le costanti. Due precisazioni:
   a) sezione usa i nomi reali delle pagine Wikivoyage, che compaiono nei risultati: "Cosa vedere" (non "Da vedere"),
      "Dove mangiare", "Dove alloggiare", "Come arrivare", ecc. (15 sezioni, elenco in spec §3.1). Accetto "Da vedere" come
      sinonimo di "Cosa vedere", ma l'esempio nella descrizione di cerca_luoghi in server.py andrebbe aggiornato con
      "Cosa vedere"; i tuoi dati di prova possono restare "Da vedere".
   b) Una sezione sconosciuta, una query vuota o un k fuori da 1-10 restituiscono argomento_non_valido; per la sezione il
      messaggio elenca quelle valide.
2. Collegamento: preparo io un commit isolato che tocca solo l'import e il corpo di _ricerca_vera in server.py, il test
   test_ricerca_vera_assente (sostituito da due test) e le righe del README del server. Lo provo prima con Qdrant acceso.
   Tu lo rivedi e lo applichi (o lo scarti): ti mando i commit quando la ricerca passa i test.
3. Dipendenze: nessuna. Uso httpx (già fissato a 0.28.1) con l'API REST di Qdrant, quindi requirements.txt non cambia. Il
   codice è in mcp_server/mcp_server/ricerca_qdrant.py, con test in mcp_server/tests/. Le variabili QDRANT_URL,
   QDRANT_COLLECTION ed EMBEDDING_* sono già in .env.example; aggiungo EMBEDDING_QUERY_PREFIX, RAG_SCORE_THRESHOLD e
   RICERCA_FINTA.

Nota sui rami: il mio codice del server MCP importa moduli del tuo pacchetto (errori, geocoding, ricerca), quindi lo sviluppo
su un ramo basato su dev/gg (rag-ricerca). L'ingestione sta su rag. dev/gg e dev/Tom aggiungono entrambi
backend/app/__init__.py e backend/app/agent/__init__.py: attenzione al conflitto quando uniamo i rami.
```

- [ ] **Step 2: Registra le decisioni ancora aperte**

Chiedi al team e annota in `docs/superpowers/specs/2026-11-30-rag-integrazione-design.md` §8: (a) strategia e ordine di unione di `dev/Tom`, `dev/gg`, `rag` e `rag-ricerca` in `main`; (b) chi sceglie lo `WIKI_USER_AGENT` (nome del progetto e contatto del team); (c) data di inizio e di consegna. Se (a) non è decisa, i Task 1–12 procedono comunque: dipendono solo da `main` (ingestione) e da `origin/dev/gg` (ricerca).

- [ ] **Step 3: Nessun commit**

Questo task non modifica file di codice; l'aggiornamento della spec va committato insieme al Task 13.

---

### Task 1: Ambiente di test, scaffold dell'ingestione e `localita.py`

**Fase 1 · G1.**

**Files:**
- Create: `ingestion/requirements.txt`, `ingestion/requirements-dev.txt`, `ingestion/pytest.ini`
- Create: `ingestion/ingestion/__init__.py`, `ingestion/ingestion/localita.py`
- Test: `ingestion/tests/test_localita.py`

**Interfaces:**
- Consumes: nulla.
- Produces: `Localita(nome: str, titolo: str, alias: tuple[str, ...] = ())`; `LOCALITA: tuple[Localita, ...]` (20 elementi, nell'ordine del README); `normalizza(testo: str) -> str`; `trova_localita(nome: str) -> Localita | None`.

- [ ] **Step 1: Crea l'ambiente virtuale e installa le dipendenze (richiede il consenso dell'utente: scarica pacchetti da PyPI)**

```powershell
py -3.12 -m venv venv
& $py -m pip install --upgrade pip
```

Crea prima i file dello Step 2, poi:

```powershell
& $py -m pip install -r ingestion\requirements-dev.txt
```

Atteso: installazione senza errori di `httpx`, `qdrant-client`, `pytest`. Se `qdrant-client` non si installa su Python 3.12, riporta l'errore all'utente: non cambiare versione di Python senza chiedere. `venv/` è già in `.gitignore`.

- [ ] **Step 2: Crea i file di configurazione e il pacchetto**

`ingestion/requirements.txt`:

```text
# Dipendenze dell'ingestione (immagine python:3.11-slim). Versioni fissate: quelle con cui sono stati eseguiti i test.
# httpx è la stessa versione del server MCP (mcp_server/requirements.txt); l'extra http2 serve per it.wikivoyage
# (Wikimedia blocca le richieste httpx in HTTP/1.1, vedi ingestion/wikivoyage.py::crea_client_http).
# qdrant-client 1.12.x: stessa versione minore del server (qdrant/qdrant:v1.12.4 nel compose); con altre versioni
# il client segnala un'incompatibilità.
httpx[http2]==0.28.1
qdrant-client==1.12.2
```

`ingestion/requirements-dev.txt`:

```text
-r requirements.txt
pytest>=8.0
```

`ingestion/pytest.ini`:

```ini
[pytest]
pythonpath = .
testpaths = tests
filterwarnings =
    ignore:Payload indexes have no effect:UserWarning
```

`ingestion/ingestion/__init__.py`:

```python
"""Pipeline di ingestione del corpus Wikivoyage in Qdrant."""
```

- [ ] **Step 3: Scrivi il test che fallisce**

`ingestion/tests/test_localita.py`:

```python
from ingestion.localita import LOCALITA, normalizza, trova_localita

NOMI_README = [
    "Trieste",
    "Udine",
    "Pordenone",
    "Gorizia",
    "Cividale del Friuli",
    "Aquileia",
    "Grado",
    "Lignano Sabbiadoro",
    "Palmanova",
    "San Daniele del Friuli",
    "Venzone",
    "Gemona del Friuli",
    "Tarvisio",
    "Sauris",
    "Spilimbergo",
    "Sacile",
    "Duino-Aurisina",
    "Muggia",
    "Tolmezzo",
    "Valvasone Arzene",
]


def test_il_corpus_ha_le_venti_localita_del_readme():
    assert [loc.nome for loc in LOCALITA] == NOMI_README


def test_nomi_e_titoli_sono_unici():
    assert len({normalizza(loc.nome) for loc in LOCALITA}) == 20
    assert len({loc.titolo for loc in LOCALITA}) == 20


def test_titoli_wikivoyage_diversi_dal_nome_canonico():
    diversi = {loc.nome: loc.titolo for loc in LOCALITA if loc.nome != loc.titolo}
    assert diversi == {
        "Grado": "Grado (Italia)",
        "Duino-Aurisina": "Duino",
        "Valvasone Arzene": "Valvasone",
    }


def test_normalizza_toglie_accenti_punteggiatura_e_maiuscole():
    assert normalizza("  Duino-Aurisina ") == "duino aurisina"
    assert normalizza("Friûli  Venezia-Giulia") == "friuli venezia giulia"


def test_trova_localita_per_nome_alias_e_titolo():
    assert trova_localita("cividale").nome == "Cividale del Friuli"
    assert trova_localita("DUINO").nome == "Duino-Aurisina"
    assert trova_localita("Valvasone Arzene").titolo == "Valvasone"
    assert trova_localita("grado (italia)").nome == "Grado"


def test_trova_localita_ignota():
    assert trova_localita("Venezia") is None
```

- [ ] **Step 4: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_localita.py -v
```

Atteso: errore di raccolta con `ModuleNotFoundError: No module named 'ingestion.localita'`.

- [ ] **Step 5: Implementa `localita.py`**

`ingestion/ingestion/localita.py`:

```python
"""Elenco delle località del corpus e normalizzazione dei nomi."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Localita:
    nome: str  # nome canonico (README); è anche la chiave di filtro in Qdrant
    titolo: str  # titolo della pagina su it.wikivoyage
    alias: tuple[str, ...] = ()


LOCALITA: tuple[Localita, ...] = (
    Localita("Trieste", "Trieste"),
    Localita("Udine", "Udine"),
    Localita("Pordenone", "Pordenone"),
    Localita("Gorizia", "Gorizia"),
    Localita("Cividale del Friuli", "Cividale del Friuli", ("Cividale",)),
    Localita("Aquileia", "Aquileia"),
    Localita("Grado", "Grado (Italia)"),
    Localita("Lignano Sabbiadoro", "Lignano Sabbiadoro", ("Lignano",)),
    Localita("Palmanova", "Palmanova"),
    Localita("San Daniele del Friuli", "San Daniele del Friuli", ("San Daniele",)),
    Localita("Venzone", "Venzone"),
    Localita("Gemona del Friuli", "Gemona del Friuli", ("Gemona",)),
    Localita("Tarvisio", "Tarvisio"),
    Localita("Sauris", "Sauris"),
    Localita("Spilimbergo", "Spilimbergo"),
    Localita("Sacile", "Sacile"),
    Localita("Duino-Aurisina", "Duino", ("Duino", "Aurisina")),
    Localita("Muggia", "Muggia"),
    Localita("Tolmezzo", "Tolmezzo"),
    Localita("Valvasone Arzene", "Valvasone", ("Valvasone", "Arzene")),
)


def normalizza(testo: str) -> str:
    """Minuscolo, senza accenti né punteggiatura, con spazi singoli."""
    senza_accenti = "".join(
        c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", senza_accenti.lower()).strip()


def trova_localita(nome: str) -> Localita | None:
    """Cerca una località per nome canonico, titolo Wikivoyage o alias."""
    chiave = normalizza(nome)
    for loc in LOCALITA:
        nomi = {normalizza(loc.nome), normalizza(loc.titolo), *map(normalizza, loc.alias)}
        if chiave in nomi:
            return loc
    return None
```

- [ ] **Step 6: Esegui il test e verifica che passi**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_localita.py -v
```

Atteso: `6 passed`.

- [ ] **Step 7: Commit (solo se autorizzato)**

```powershell
git add ingestion/requirements.txt ingestion/requirements-dev.txt ingestion/pytest.ini ingestion/ingestion/__init__.py ingestion/ingestion/localita.py ingestion/tests/test_localita.py
git commit -m "feat(ingestion): elenco delle 20 località e normalizzazione dei nomi" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Pulizia del testo (`pulizia.py`)

**Fase 1 · G1.**

**Files:**
- Create: `ingestion/ingestion/pulizia.py`
- Test: `ingestion/tests/test_pulizia.py`

**Interfaces:**
- Consumes: nulla.
- Produces: `pulisci(testo: str) -> str`: normalizza fine riga, spazi e righe vuote; rimuove il marcatore numerico delle voci solo se preceduto da spazio (es. `" 1 Basilica"`). Residuo noto: nelle liste brevi (Farmacia, Poste) il marcatore non ha spazio iniziale e **resta**, per non corrompere testi come "25 Aprile".

- [ ] **Step 1: Scrivi il test che fallisce**

`ingestion/tests/test_pulizia.py`:

```python
from ingestion.pulizia import pulisci


def test_rimuove_il_marcatore_numerico_delle_voci():
    grezzo = "== Cosa vedere ==\n\n 1 Basilica patriarcale, Piazza Capitolo.\n\n 2 Battistero, Piazza Capitolo."
    assert pulisci(grezzo) == (
        "== Cosa vedere ==\n\nBasilica patriarcale, Piazza Capitolo.\n\nBattistero, Piazza Capitolo."
    )


def test_non_tocca_i_numeri_a_inizio_paragrafo_senza_spazio_iniziale():
    assert pulisci("12 comuni formano la valle.") == "12 comuni formano la valle."


def test_marcatori_senza_spazio_iniziale_restano_per_non_corrompere_il_testo():
    # Nelle liste brevi (Farmacia, Poste...) il marcatore non ha spazio iniziale: resta (rumore innocuo).
    assert pulisci("Farmacia\n\n4 Marcon, Via Mistruzzi 18.") == "Farmacia\n\n4 Marcon, Via Mistruzzi 18."
    assert pulisci("25 Aprile: festa della Liberazione.") == "25 Aprile: festa della Liberazione."


def test_normalizza_spazi_righe_vuote_e_spazi_non_separabili():
    grezzo = "Riga con   spazi  \r\n\r\n\r\n\r\nAltra riga\t\tfinale  "
    assert pulisci(grezzo) == "Riga con spazi\n\nAltra riga finale"


def test_e_idempotente():
    grezzo = "== A ==\n\n 1 Voce uno.\n\n\n\n 2 Voce due.  "
    assert pulisci(pulisci(grezzo)) == pulisci(grezzo)
```

- [ ] **Step 2: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_pulizia.py -v
```

Atteso: `ModuleNotFoundError: No module named 'ingestion.pulizia'`.

- [ ] **Step 3: Implementa `pulizia.py`**

`ingestion/ingestion/pulizia.py`:

```python
"""Pulizia del testo estratto da Wikivoyage prima del chunking."""
from __future__ import annotations

import re

# Le voci "Cosa vedere" iniziano con un marcatore numerico preceduto da spazio (" 1 Basilica...").
_MARCATORE_VOCE = re.compile(r"^[ \t]+\d{1,3}[ \t]+(?=\S)", re.MULTILINE)


def pulisci(testo: str) -> str:
    testo = testo.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    testo = _MARCATORE_VOCE.sub("", testo)
    righe = [re.sub(r"[ \t]+", " ", riga).strip() for riga in testo.split("\n")]
    testo = "\n".join(righe)
    testo = re.sub(r"\n{3,}", "\n\n", testo)
    return testo.strip()
```

- [ ] **Step 4: Esegui il test e verifica che passi**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_pulizia.py -v
```

Atteso: `5 passed`.

- [ ] **Step 5: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/pulizia.py ingestion/tests/test_pulizia.py
git commit -m "feat(ingestion): pulizia del testo estratto da Wikivoyage" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Chunking strutturale (`chunking.py`)

**Fase 1 · G1–G2.**

**Files:**
- Create: `ingestion/ingestion/chunking.py`
- Test: `ingestion/tests/test_chunking.py`

**Interfaces:**
- Consumes: testo già pulito (`pulisci`), con intestazioni nel formato `== H2 ==`, `=== H3 ===`.
- Produces:
  - `Chunk(section: str, subsection: str | None, text: str, chunk_index: int = 0)` (dataclass immutabile).
  - `spezza_in_chunk(testo: str, min_chars: int = 250, max_chars: int = 2000, overlap_chars: int = 200, merge_chars: int = 1200) -> list[Chunk]`. `chunk_index` progressivo su tutta la pagina. `max_chars` è la dimensione prima di overlap e nome ripetuto: un chunk può superarla di `overlap_chars` più la lunghezza del nome della voce.
  - `SEZIONI_ATTESE: frozenset[str]` (15 sezioni H2 informative), `SEZIONE_INTRO = "Da sapere"`, `SEZIONI_SCARTATE = frozenset({"Altri progetti"})`.
- Decisioni di implementazione: (1) il testo che precede la prima intestazione va nella sezione `Da sapere`; (2) una voce "Cosa vedere" è un paragrafo, quindi spezzare ai confini di paragrafo equivale a spezzare ai confini di voce; (3) **accorpamento** (decisione del 2026-12-01): sottosezioni e paragrafi vicini dello stesso H2 si uniscono finché il totale resta entro `merge_chars` (mai oltre `max_chars`), e un pezzo sotto `min_chars` si unisce al successivo anche oltre quel limite se resta entro `max_chars`; (4) **voci lunghe** (decisione del 2026-12-01): nelle sezioni `Cosa vedere` e `Cosa fare` ogni pezzo successivo al primo di una voce spezzata comincia con `{nome} (continua): `, dove il nome è il testo iniziale fino alla prima virgola o al primo punto (al più 8 parole); nelle altre sezioni non si ripete nulla. Con `merge_chars` = 1000 "Come arrivare" di Aquileia (1161 caratteri) resterebbe in 2 chunk; con 1200 diventa 1.

- [ ] **Step 1: Scrivi il test che fallisce**

`ingestion/tests/test_chunking.py`:

```python
from ingestion.chunking import SEZIONI_ATTESE, SEZIONE_INTRO, _nome_voce, spezza_in_chunk


def _chunk(testo, min_chars=250, max_chars=2000, overlap_chars=200, merge_chars=1200):
    return spezza_in_chunk(testo, min_chars, max_chars, overlap_chars, merge_chars)


def _come_arrivare(n):
    # n sottosezioni da 300 caratteri ciascuna
    nomi = ["In aereo", "In auto", "In treno", "In bici"]
    return "== Come arrivare ==\n" + "\n".join(f"=== {nome} ===\n{'x' * 300}" for nome in nomi[:n])


def _voce_lunga():
    frasi = " ".join(f"Questa è la frase {i} della descrizione." for i in range(1, 80))
    return "Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo, 1. " + frasi


def test_sezioni_e_sottosezioni_abbastanza_lunghe_restano_separate():
    testo = "== Cosa vedere ==\n" + "A" * 700 + "\n\n=== Chiese ===\n" + "B" * 700
    chunk = _chunk(testo)
    assert [(c.section, c.subsection) for c in chunk] == [
        ("Cosa vedere", None),
        ("Cosa vedere", "Chiese"),
    ]


def test_sottosezioni_piccole_dello_stesso_h2_si_fondono_con_il_titolo():
    testo = (
        "== Come arrivare ==\n"
        "=== In auto ===\nSi prende la A4 fino all'uscita.\n"
        "=== In treno ===\nStazione FS a 2 km.\n"
        "=== In aereo ===\nAeroporto di Ronchi."
    )
    chunk = _chunk(testo)
    assert len(chunk) == 1
    assert chunk[0].section == "Come arrivare"
    assert chunk[0].subsection is None
    assert "In treno\nStazione FS a 2 km." in chunk[0].text
    assert "In aereo\nAeroporto di Ronchi." in chunk[0].text


def test_sottosezioni_si_accorpano_fino_al_limite_di_accorpamento():
    assert len(_chunk(_come_arrivare(3))) == 1  # 930 caratteri, entro 1200
    assert len(_chunk(_come_arrivare(4))) == 2  # 1240 caratteri: la quarta resta a parte
    assert len(_chunk(_come_arrivare(3), merge_chars=500)) == 3  # limite più basso: nessun accorpamento


def test_il_limite_di_accorpamento_non_supera_il_massimo():
    testo = "== Come arrivare ==\n=== In auto ===\n" + "a" * 400 + "\n=== In treno ===\n" + "b" * 400
    assert len(spezza_in_chunk(testo, 250, 700, 100, 5000)) == 2  # il limite effettivo è 700
    assert len(spezza_in_chunk(testo, 250, 2000, 100, 5000)) == 1


def test_sezione_lunga_si_spezza_ai_confini_di_voce():
    voci = [lettera * 700 for lettera in "ABCDE"]
    chunk = _chunk("== Cosa vedere ==\n" + "\n\n".join(voci))
    assert len(chunk) == 3
    assert all(len(c.text) <= 2000 for c in chunk)
    for voce in voci:  # ogni voce compare intera in uno e un solo chunk
        assert sum(voce in c.text for c in chunk) == 1
    assert all(c.subsection is None for c in chunk)


def test_paragrafo_oltre_il_massimo_si_spezza_per_frase_con_overlap():
    s1 = ("alfa " * 130).strip() + "."
    s2 = ("beta " * 130).strip() + "."
    s3 = ("gamma " * 130).strip() + "."
    chunk = _chunk(f"== Cosa vedere ==\n{s1} {s2} {s3}")
    assert len(chunk) == 2
    assert chunk[0].text == f"{s1} {s2}"
    assert chunk[1].text.endswith(s3)
    assert chunk[1].text.startswith("beta")  # overlap: coda del primo chunk
    assert "alfa" not in chunk[1].text
    assert len(chunk[1].text) <= 2000 + 200 + 1


def test_voce_lunga_spezzata_ripete_il_nome_in_ogni_pezzo():
    chunk = _chunk("== Cosa vedere ==\n" + _voce_lunga())
    assert len(chunk) >= 2
    assert chunk[0].text.startswith("Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo")
    for c in chunk[1:]:
        assert c.text.startswith("Basilica patriarcale di Santa Maria Assunta (continua): ")
    assert all(len(c.text) <= 2000 + 200 + 60 for c in chunk)


def test_il_nome_non_si_ripete_nelle_sezioni_narrative():
    storia = " ".join(f"Questa è la frase {i} della storia." for i in range(1, 90))
    chunk = _chunk("== Da sapere ==\nMuggia, città di confine. " + storia)
    assert len(chunk) >= 2
    assert all("(continua)" not in c.text for c in chunk)


def test_nome_voce():
    assert (
        _nome_voce("Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo, 1. Testo.")
        == "Basilica patriarcale di Santa Maria Assunta"
    )
    assert _nome_voce("14 Castello di Gorizia, Borgo Castello, 36. Chi viene") == "Castello di Gorizia"
    assert _nome_voce("Duomo. Dedicato a Santa Maria Assunta.") == "Duomo"
    assert (
        _nome_voce("Cattedrale (Cattedrale Metropolitana di Santa Maria Annunziata). Edificio.")
        == "Cattedrale (Cattedrale Metropolitana di Santa Maria Annunziata)"
    )
    assert _nome_voce("Questa è una frase molto lunga che non è il nome di un luogo, ma testo.") is None
    assert _nome_voce("Nessun separatore qui") is None


def test_taglio_duro_se_non_ci_sono_confini_di_frase():
    chunk = _chunk("== Cosa vedere ==\n" + "x" * 5000)
    assert len(chunk) == 3
    assert sum(c.text.count("x") for c in chunk) >= 5000
    assert all(len(c.text) <= 2000 + 200 + 1 for c in chunk)


def test_testo_prima_della_prima_intestazione_va_in_da_sapere():
    testo = (
        "Duino è un centro del Friuli-Venezia Giulia.\n\n"
        "== Da sapere ==\n=== Cenni geografici ===\nSul litorale giuliano."
    )
    chunk = _chunk(testo)
    assert SEZIONE_INTRO == "Da sapere"
    assert len(chunk) == 1
    assert chunk[0].section == "Da sapere"
    assert chunk[0].text == (
        "Duino è un centro del Friuli-Venezia Giulia.\n\nCenni geografici\nSul litorale giuliano."
    )


def test_altri_progetti_e_scartata():
    chunk = _chunk("== Cosa vedere ==\n" + "x" * 300 + "\n\n== Altri progetti ==\nLink a Wikipedia.")
    assert [c.section for c in chunk] == ["Cosa vedere"]


def test_sezioni_vuote_sono_ignorate():
    chunk = _chunk("== Sicurezza ==\n\n\n== Acquisti ==\n" + "y" * 300)
    assert [c.section for c in chunk] == ["Acquisti"]


def test_h4_resta_nel_corpo_come_riga():
    chunk = _chunk("== Dove mangiare ==\n=== Locali ===\n==== Bar ====\nCaffè storico in piazza.")
    assert len(chunk) == 1
    assert chunk[0].subsection == "Locali"
    assert chunk[0].text == "Bar\nCaffè storico in piazza."


def test_coda_piccola_si_fonde_con_il_pezzo_precedente():
    chunk = _chunk("== Cosa vedere ==\n=== Chiese ===\n" + "C" * 1500 + "\n=== Altro ===\nPoco.")
    assert len(chunk) == 1
    assert chunk[0].subsection is None
    assert "Altro\nPoco." in chunk[0].text


def test_chunk_index_e_progressivo_su_tutta_la_pagina():
    testo = "== Cosa vedere ==\n" + "A" * 300 + "\n\n== Dove mangiare ==\n" + "B" * 300
    assert [c.chunk_index for c in _chunk(testo)] == [0, 1]


def test_le_sezioni_attese_sono_quindici_e_senza_altri_progetti():
    assert len(SEZIONI_ATTESE) == 15
    assert "Altri progetti" not in SEZIONI_ATTESE
    assert SEZIONE_INTRO in SEZIONI_ATTESE
```

- [ ] **Step 2: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_chunking.py -v
```

Atteso: `ModuleNotFoundError: No module named 'ingestion.chunking'`.

- [ ] **Step 3: Implementa `chunking.py`**

`ingestion/ingestion/chunking.py`:

```python
"""Chunking strutturale delle pagine Wikivoyage.

Confine = intestazione (H2 -> section, H3 -> subsection), poi paragrafo (una voce
"Cosa vedere" e' un paragrafo). Le unita' piccole si fondono con le sorelle dello
stesso H2; i paragrafi troppo lunghi si spezzano per frase, con overlap.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

INTESTAZIONE = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$")
FINE_FRASE = re.compile(r"(?<=[.!?])\s+")

# Il testo che precede la prima intestazione (frase introduttiva) va in questa sezione.
SEZIONE_INTRO = "Da sapere"
SEZIONI_SCARTATE = frozenset({"Altri progetti"})
# Sezioni H2 informative osservate sulle 20 pagine; stessa lista di SEZIONI in mcp_server/mcp_server/ricerca_qdrant.py
# (un test del server MCP le confronta).
SEZIONI_ATTESE = frozenset(
    {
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
    }
)


# Sezioni i cui paragrafi sono voci con il nome del luogo in apertura ("Basilica patriarcale di Santa Maria Assunta, Piazza...").
# Quando una voce lunga si spezza, ogni pezzo successivo ripete il nome: senza, il pezzo non dice di quale luogo parla.
SEZIONI_CON_VOCI = frozenset({"Cosa vedere", "Cosa fare"})
_NOME_VOCE = re.compile(r"^(?:\d{1,3}\s+)?(?P<nome>[^,.\n]{2,80}?(?:\s*\([^)\n]{1,100}\))?)\s*[,.]")


def _nome_voce(paragrafo: str) -> str | None:
    """Nome del luogo con cui comincia una voce (fino alla prima virgola o al primo punto), o None."""
    m = _NOME_VOCE.match(paragrafo.lstrip())
    if not m:
        return None
    nome = m.group("nome").strip()
    return nome if 1 <= len(nome.split()) <= 8 else None


@dataclass(frozen=True)
class Chunk:
    section: str
    subsection: str | None
    text: str
    chunk_index: int = 0


@dataclass
class _Unita:
    section: str
    subsection: str | None
    righe: list[str]


def _dividi_in_unita(testo: str) -> list[_Unita]:
    unita: list[_Unita] = []
    corrente = _Unita(SEZIONE_INTRO, None, [])
    for riga in testo.split("\n"):
        m = INTESTAZIONE.match(riga)
        if m and len(m.group(1)) == 2:
            unita.append(corrente)
            corrente = _Unita(m.group(2), None, [])
        elif m and len(m.group(1)) == 3:
            unita.append(corrente)
            corrente = _Unita(corrente.section, m.group(2), [])
        elif m:  # H4 o piu': il titolo resta nel corpo come riga
            corrente.righe.append(m.group(2))
        else:
            corrente.righe.append(riga)
    unita.append(corrente)
    return [u for u in unita if "".join(u.righe).strip()]


def _paragrafi(righe: list[str]) -> list[str]:
    paragrafi: list[str] = []
    corrente: list[str] = []
    for riga in righe:
        if riga.strip():
            corrente.append(riga.strip())
        elif corrente:
            paragrafi.append("\n".join(corrente))
            corrente = []
    if corrente:
        paragrafi.append("\n".join(corrente))
    return paragrafi


def _taglio_duro(testo: str, max_chars: int) -> list[str]:
    return [testo[i : i + max_chars] for i in range(0, len(testo), max_chars)]


def _atomi(paragrafo: str, max_chars: int) -> list[tuple[str, str]]:
    """Spezza un paragrafo troppo lungo in (separatore, testo): righe, poi frasi, poi tagli duri."""
    atomi: list[tuple[str, str]] = []
    for i, riga in enumerate(paragrafo.split("\n")):
        sep_riga = "\n" if i else ""
        frasi = [riga] if len(riga) <= max_chars else FINE_FRASE.split(riga)
        for j, frase in enumerate(frasi):
            sep = sep_riga if j == 0 else " "
            if len(frase) <= max_chars:
                atomi.append((sep, frase))
            else:
                for k, pezzo in enumerate(_taglio_duro(frase, max_chars)):
                    atomi.append((sep if k == 0 else " ", pezzo))
    return atomi


def _impacchetta(atomi: list[tuple[str, str]], max_chars: int) -> list[str]:
    pezzi: list[str] = []
    corrente = ""
    for sep, testo in atomi:
        candidato = f"{corrente}{sep}{testo}" if corrente else testo
        if corrente and len(candidato) > max_chars:
            pezzi.append(corrente)
            corrente = testo
        else:
            corrente = candidato
    if corrente:
        pezzi.append(corrente)
    return pezzi


def _con_overlap(pezzi: list[str], overlap_chars: int) -> list[str]:
    """Antepone a ogni pezzo (tranne il primo) la coda del precedente, da confine di parola."""
    if overlap_chars <= 0 or len(pezzi) < 2:
        return pezzi
    risultato = [pezzi[0]]
    for precedente, pezzo in zip(pezzi, pezzi[1:]):
        coda = precedente[-overlap_chars:]
        if " " in coda:
            coda = coda.split(" ", 1)[1]
        risultato.append(f"{coda} {pezzo}")
    return risultato


def _spezza_unita(unita: _Unita, max_chars: int, overlap_chars: int) -> list[str]:
    pezzi: list[str] = []
    buffer = ""
    for paragrafo in _paragrafi(unita.righe):
        if len(paragrafo) > max_chars:
            if buffer:
                pezzi.append(buffer)
                buffer = ""
            sotto = _con_overlap(_impacchetta(_atomi(paragrafo, max_chars), max_chars), overlap_chars)
            nome = _nome_voce(paragrafo) if unita.section in SEZIONI_CON_VOCI else None
            if nome:
                sotto = [sotto[0]] + [f"{nome} (continua): {pezzo}" for pezzo in sotto[1:]]
            pezzi.extend(sotto)
            continue
        candidato = f"{buffer}\n\n{paragrafo}" if buffer else paragrafo
        if buffer and len(candidato) > max_chars:
            pezzi.append(buffer)
            buffer = paragrafo
        else:
            buffer = candidato
    if buffer:
        pezzi.append(buffer)
    return pezzi


def _unisci(gruppo: list[Chunk]) -> Chunk:
    if len(gruppo) == 1:
        return gruppo[0]
    sottosezioni = {c.subsection for c in gruppo}
    if len(sottosezioni) == 1:
        return Chunk(gruppo[0].section, sottosezioni.pop(), "\n\n".join(c.text for c in gruppo))
    parti = [f"{c.subsection}\n{c.text}" if c.subsection else c.text for c in gruppo]
    return Chunk(gruppo[0].section, None, "\n\n".join(parti))


def _fondi(pezzi: list[Chunk], min_chars: int, max_chars: int, merge_chars: int) -> list[Chunk]:
    """Accorpa i pezzi vicini dello stesso H2 finché il totale resta entro merge_chars (mai oltre max_chars).

    Un pezzo sotto min_chars si accorpa al successivo anche oltre merge_chars, purché entro max_chars.
    """
    limite = min(merge_chars, max_chars)
    gruppi: list[list[Chunk]] = []
    for pezzo in pezzi:
        if gruppi:
            corrente = _unisci(gruppi[-1]).text
            unito = _unisci([*gruppi[-1], pezzo]).text
            if len(unito) <= limite or (len(corrente) < min_chars and len(unito) <= max_chars):
                gruppi[-1].append(pezzo)
                continue
        gruppi.append([pezzo])
    if len(gruppi) > 1 and len(_unisci(gruppi[-1]).text) < min_chars:
        if len(_unisci([*gruppi[-2], *gruppi[-1]]).text) <= max_chars:
            gruppi[-2].extend(gruppi.pop())
    return [_unisci(g) for g in gruppi]


def spezza_in_chunk(
    testo: str,
    min_chars: int = 250,
    max_chars: int = 2000,
    overlap_chars: int = 200,
    merge_chars: int = 1200,
) -> list[Chunk]:
    """Trasforma il testo pulito di una pagina in chunk con section/subsection.

    merge_chars: le sottosezioni e i paragrafi vicini dello stesso H2 si accorpano finche' il totale resta entro questo valore.
    max_chars e' la dimensione prima dell'overlap: un chunk con overlap puo' superarla di al piu' overlap_chars,
    piu' la lunghezza del nome ripetuto nei pezzi successivi di una voce lunga ("Nome (continua): ...").
    """
    per_sezione: dict[str, list[Chunk]] = {}
    for unita in _dividi_in_unita(testo):
        if unita.section in SEZIONI_SCARTATE:
            continue
        for pezzo in _spezza_unita(unita, max_chars, overlap_chars):
            per_sezione.setdefault(unita.section, []).append(
                Chunk(unita.section, unita.subsection, pezzo)
            )
    chunk: list[Chunk] = []
    for pezzi in per_sezione.values():
        chunk.extend(_fondi(pezzi, min_chars, max_chars, merge_chars))
    return [replace(c, chunk_index=i) for i, c in enumerate(chunk)]
```

- [ ] **Step 4: Esegui il test e verifica che passi**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_chunking.py -v
```

Atteso: `17 passed`.

- [ ] **Step 5: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/chunking.py ingestion/tests/test_chunking.py
git commit -m "feat(ingestion): chunking strutturale per sezione con fusione, split e overlap" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Download con cache, pausa e backoff (`wikivoyage.py`)

**Fase 1 · G2.**

**Files:**
- Create: `ingestion/ingestion/wikivoyage.py`
- Test: `ingestion/tests/test_wikivoyage.py`

**Interfaces:**
- Consumes: `httpx.Client` con `User-Agent` già impostato, creato da `crea_client_http`.
- Produces:
  - `Pagina(titolo: str, version: int, testo: str)`; `titolo` è il titolo restituito dall'API (dopo i redirect), `version` è `lastrevid`.
  - `ErroreWikivoyage(RuntimeError)`.
  - `crea_client_http(user_agent: str) -> httpx.Client`: client con `User-Agent`, timeout di 30 s e **HTTP/2**. Scoperto dal vivo nel Task 8 (2026-12-01): Wikimedia risponde 403 ("robot policy") alle richieste `httpx` in HTTP/1.1, anche con uno User-Agent valido, mentre HTTP/2, `curl` e `urllib` passano. Richiede il pacchetto `h2` (`httpx[http2]` in `requirements.txt`).
  - `ottieni_pagina(titolo: str, *, client: httpx.Client, cache_dir: Path, refresh: bool = False, pausa_s: float = 5.0, max_tentativi: int = 5, dormi: Callable[[float], None] = time.sleep) -> Pagina`. Pausa di `pausa_s` dopo ogni richiesta di rete; su 429 attende `max(Retry-After, pausa_s * 2**(tentativo+1))`.

- [ ] **Step 1: Scrivi il test che fallisce**

`ingestion/tests/test_wikivoyage.py`:

```python
import httpx
import pytest

from ingestion import wikivoyage
from ingestion.wikivoyage import ErroreWikivoyage, Pagina, crea_client_http, ottieni_pagina


def _risposta_ok(titolo="Aquileia", testo="== Cosa vedere ==\nBasilica.", revisione=123):
    return {
        "query": {
            "pages": [
                {"pageid": 1, "ns": 0, "title": titolo, "lastrevid": revisione, "extract": testo}
            ]
        }
    }


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_scarica_salva_in_cache_e_non_riscarica(tmp_path):
    richieste = []

    def handler(request):
        richieste.append(request)
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    kwargs = dict(client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append)
    pagina = ottieni_pagina("Aquileia", **kwargs)
    assert pagina == Pagina("Aquileia", 123, "== Cosa vedere ==\nBasilica.")
    assert richieste[0].url.params["titles"] == "Aquileia"
    assert richieste[0].url.params["prop"] == "extracts|info"
    assert attese == [5.0]  # pausa dopo la richiesta di rete

    seconda = ottieni_pagina("Aquileia", **kwargs)
    assert seconda == pagina
    assert len(richieste) == 1  # servita dalla cache
    assert attese == [5.0]  # nessuna pausa per la cache


def test_refresh_forza_un_nuovo_download(tmp_path):
    richieste = []

    def handler(request):
        richieste.append(request)
        return httpx.Response(200, json=_risposta_ok(revisione=len(richieste)))

    kwargs = dict(client=_client(handler), cache_dir=tmp_path, dormi=lambda s: None)
    assert ottieni_pagina("Aquileia", **kwargs).version == 1
    assert ottieni_pagina("Aquileia", refresh=True, **kwargs).version == 2


def test_nome_file_di_cache_per_titolo_con_parentesi(tmp_path):
    client = _client(lambda r: httpx.Response(200, json=_risposta_ok("Grado (Italia)")))
    ottieni_pagina("Grado (Italia)", client=client, cache_dir=tmp_path, dormi=lambda s: None)
    assert (tmp_path / "Grado_Italia.json").exists()


def test_rate_limit_429_riprova_con_backoff_esponenziale(tmp_path):
    risposte = iter([429, 429, 200])

    def handler(request):
        stato = next(risposte)
        if stato == 429:
            return httpx.Response(429, text="You are making too many requests to the API.")
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    ottieni_pagina(
        "Aquileia", client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append
    )
    assert attese == [10.0, 20.0, 5.0]


def test_rate_limit_rispetta_retry_after(tmp_path):
    risposte = iter([429, 200])

    def handler(request):
        if next(risposte) == 429:
            return httpx.Response(429, headers={"Retry-After": "60"}, text="troppe richieste")
        return httpx.Response(200, json=_risposta_ok())

    attese = []
    ottieni_pagina(
        "Aquileia", client=_client(handler), cache_dir=tmp_path, pausa_s=5.0, dormi=attese.append
    )
    assert attese[0] == 60.0


def test_troppi_429_sollevano_errore(tmp_path):
    client = _client(lambda r: httpx.Response(429, text="troppe richieste"))
    with pytest.raises(ErroreWikivoyage, match="rate limit"):
        ottieni_pagina(
            "Aquileia", client=client, cache_dir=tmp_path, max_tentativi=2, dormi=lambda s: None
        )


def test_pagina_mancante_solleva_errore(tmp_path):
    corpo = {"query": {"pages": [{"ns": 0, "title": "Duino-Aurisina", "missing": True}]}}
    client = _client(lambda r: httpx.Response(200, json=corpo))
    with pytest.raises(ErroreWikivoyage, match="mancante"):
        ottieni_pagina("Duino-Aurisina", client=client, cache_dir=tmp_path, dormi=lambda s: None)


def test_il_client_di_wikivoyage_usa_http2_e_lo_user_agent(monkeypatch):
    # Wikimedia risponde 403 ("robot policy") alle richieste httpx in HTTP/1.1, anche con uno User-Agent
    # valido, mentre HTTP/2, curl e urllib passano (verificato dal vivo il 2026-12-01).
    chiamate = []

    class ClientFinto:
        def __init__(self, **kwargs):
            chiamate.append(kwargs)

    monkeypatch.setattr(wikivoyage.httpx, "Client", ClientFinto)
    crea_client_http("agente-di-prova/1.0")
    assert chiamate[0]["http2"] is True
    assert chiamate[0]["headers"]["User-Agent"] == "agente-di-prova/1.0"


def test_http2_richiede_il_pacchetto_h2():
    import h2  # noqa: F401  (dichiarato in requirements.txt come httpx[http2])


def test_errore_http_diverso_da_429_solleva_errore(tmp_path):
    client = _client(lambda r: httpx.Response(500, text="errore"))
    with pytest.raises(ErroreWikivoyage, match="errore scaricando"):
        ottieni_pagina("Aquileia", client=client, cache_dir=tmp_path, dormi=lambda s: None)
```

- [ ] **Step 2: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_wikivoyage.py -v
```

Atteso: `ModuleNotFoundError: No module named 'ingestion.wikivoyage'`.

- [ ] **Step 3: Implementa `wikivoyage.py`**

`ingestion/ingestion/wikivoyage.py`:

```python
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
```

- [ ] **Step 4: Esegui il test e verifica che passi**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_wikivoyage.py -v
```

Atteso: `10 passed`.

- [ ] **Step 5: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/wikivoyage.py ingestion/tests/test_wikivoyage.py
git commit -m "feat(ingestion): download delle pagine Wikivoyage con cache, pausa e backoff" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Client degli embedding (`embedding.py`)

**Fase 1 · G2.**

**Files:**
- Create: `ingestion/ingestion/embedding.py`
- Test: `ingestion/tests/test_embedding.py`

**Interfaces:**
- Consumes: endpoint `POST {base_url}/embeddings` compatibile OpenAI (LM Studio): corpo `{"model", "input": [...]}`, risposta `{"data": [{"index", "embedding"}]}`.
- Produces: `ErroreEmbedding(RuntimeError)`; `Embedder(base_url: str, modello: str, *, client: httpx.Client | None = None, dimensione_batch: int = 16, timeout_s: float = 120.0)` con `embed(testi: list[str]) -> list[list[float]]`, che mantiene l'ordine dei testi.

- [ ] **Step 1: Scrivi il test che fallisce**

`ingestion/tests/test_embedding.py`:

```python
import json

import httpx
import pytest

from ingestion.embedding import Embedder, ErroreEmbedding


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_embed_invia_a_batch_e_ordina_per_indice():
    richieste = []

    def handler(request):
        corpo = json.loads(request.content)
        richieste.append((str(request.url), corpo))
        dati = [{"index": i, "embedding": [float(len(t))]} for i, t in enumerate(corpo["input"])]
        return httpx.Response(200, json={"data": list(reversed(dati))})

    embedder = Embedder("http://lm/v1/", "modello-x", client=_client(handler), dimensione_batch=2)
    assert embedder.embed(["a", "bb", "ccc"]) == [[1.0], [2.0], [3.0]]
    assert [len(corpo["input"]) for _, corpo in richieste] == [2, 1]
    assert richieste[0][0] == "http://lm/v1/embeddings"
    assert richieste[0][1]["model"] == "modello-x"


def test_embed_lista_vuota_non_chiama_il_server():
    def handler(request):
        raise AssertionError("non deve chiamare il server")

    assert Embedder("http://lm/v1", "m", client=_client(handler)).embed([]) == []


def test_errore_http_diventa_errore_embedding():
    embedder = Embedder("http://lm/v1", "m", client=_client(lambda r: httpx.Response(500)))
    with pytest.raises(ErroreEmbedding, match="non disponibile"):
        embedder.embed(["a"])


def test_risposta_senza_data_diventa_errore_embedding():
    embedder = Embedder(
        "http://lm/v1", "m", client=_client(lambda r: httpx.Response(200, json={"errore": "x"}))
    )
    with pytest.raises(ErroreEmbedding):
        embedder.embed(["a"])


def test_numero_di_vettori_diverso_dal_numero_di_testi():
    corpo = {"data": [{"index": 0, "embedding": [1.0]}]}
    embedder = Embedder("http://lm/v1", "m", client=_client(lambda r: httpx.Response(200, json=corpo)))
    with pytest.raises(ErroreEmbedding, match="attesi 2"):
        embedder.embed(["a", "b"])
```

- [ ] **Step 2: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_embedding.py -v
```

Atteso: `ModuleNotFoundError: No module named 'ingestion.embedding'`.

- [ ] **Step 3: Implementa `embedding.py`**

`ingestion/ingestion/embedding.py`:

```python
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
```

- [ ] **Step 4: Esegui il test e verifica che passi**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_embedding.py -v
```

Atteso: `5 passed`.

- [ ] **Step 5: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/embedding.py ingestion/tests/test_embedding.py
git commit -m "feat(ingestion): client degli embedding compatibile OpenAI per LM Studio" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Payload, ID deterministici e indicizzazione (`payload.py`, `indicizza.py`)

**Fase 1 · G2–G3.**

**Files:**
- Create: `ingestion/ingestion/payload.py`, `ingestion/ingestion/indicizza.py`
- Test: `ingestion/tests/test_payload.py`, `ingestion/tests/test_indicizza.py`

**Interfaces:**
- Consumes: `Chunk` (Task 3), `Localita` (Task 1).
- Produces:
  - `url_pagina(titolo: str, sezione: str | None = None) -> str`.
  - `punto_id(titolo: str, version: int, chunk_index: int) -> str` (UUID5, deterministico).
  - `prepara_testo_embedding(prefisso: str, localita_nome: str, chunk: Chunk) -> str` (`prefisso` già con lo spazio finale).
  - `costruisci_payload(loc: Localita, titolo: str, version: int, chunk: Chunk) -> dict`, con i nove campi del contratto.
  - `ricrea_collezione(client: QdrantClient, nome: str, dimensione: int) -> None`.
  - `carica_punti(client: QdrantClient, nome: str, punti: list[tuple[str, list[float], dict]], dimensione_batch: int = 64) -> None`.

- [ ] **Step 1: Scrivi i test che falliscono**

`ingestion/tests/test_payload.py`:

```python
import uuid

from ingestion.chunking import Chunk
from ingestion.localita import trova_localita
from ingestion.payload import (
    TIPO_DOCUMENTO,
    costruisci_payload,
    prepara_testo_embedding,
    punto_id,
    url_pagina,
)


def test_url_pagina_con_e_senza_ancora():
    assert url_pagina("Aquileia") == "https://it.wikivoyage.org/wiki/Aquileia"
    assert (
        url_pagina("Grado (Italia)", "Cosa vedere")
        == "https://it.wikivoyage.org/wiki/Grado_(Italia)#Cosa_vedere"
    )
    assert url_pagina("San Daniele del Friuli").endswith("/San_Daniele_del_Friuli")


def test_punto_id_e_un_uuid_deterministico():
    primo = punto_id("Aquileia", 123, 0)
    assert uuid.UUID(primo)
    assert punto_id("Aquileia", 123, 0) == primo
    assert punto_id("Aquileia", 123, 1) != primo
    assert punto_id("Aquileia", 124, 0) != primo
    assert punto_id("Udine", 123, 0) != primo


def test_prepara_testo_embedding_con_e_senza_sottosezione():
    con = Chunk("Cosa vedere", "Castelli", "Testo.")
    senza = Chunk("Cosa vedere", None, "Testo.")
    assert (
        prepara_testo_embedding("search_document: ", "Duino-Aurisina", con)
        == "search_document: Duino-Aurisina › Cosa vedere › Castelli\nTesto."
    )
    assert (
        prepara_testo_embedding("search_document: ", "Duino-Aurisina", senza)
        == "search_document: Duino-Aurisina › Cosa vedere\nTesto."
    )


def test_payload_contiene_i_campi_concordati():
    loc = trova_localita("Duino-Aurisina")
    chunk = Chunk("Cosa vedere", "Castelli", "Testo.", chunk_index=4)
    payload = costruisci_payload(loc, "Duino", 777, chunk)
    assert payload == {
        "source": "https://it.wikivoyage.org/wiki/Duino#Cosa_vedere",
        "title": "Duino",
        "localita": "Duino-Aurisina",
        "section": "Cosa vedere",
        "subsection": "Castelli",
        "version": 777,
        "chunk_index": 4,
        "text": "Testo.",
        "doc_type": "guida_turistica",
    }


def test_il_tipo_di_documento_e_uno_solo_per_tutto_il_corpus():
    # filtro "tipo di documento": il corpus è fatto solo di guide Wikivoyage
    assert TIPO_DOCUMENTO == "guida_turistica"
    for nome in ("Aquileia", "Udine"):
        payload = costruisci_payload(trova_localita(nome), nome, 1, Chunk("Da sapere", None, "t"))
        assert payload["doc_type"] == TIPO_DOCUMENTO


def test_localita_e_il_nome_canonico_anche_se_il_titolo_wikivoyage_differisce():
    payload = costruisci_payload(trova_localita("Grado"), "Grado (Italia)", 1, Chunk("Cosa vedere", None, "t"))
    assert payload["localita"] == "Grado"
    assert payload["title"] == "Grado (Italia)"
    assert payload["source"] == "https://it.wikivoyage.org/wiki/Grado_(Italia)#Cosa_vedere"
```

`ingestion/tests/test_indicizza.py`:

```python
from qdrant_client import QdrantClient, models

from ingestion.indicizza import INDICI, carica_punti, ricrea_collezione

ID_1 = "00000000-0000-0000-0000-000000000001"
ID_2 = "00000000-0000-0000-0000-000000000002"


def test_ricrea_collezione_parte_sempre_da_zero():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    carica_punti(client, "c", [(ID_1, [1.0, 0.0, 0.0], {"localita": "Aquileia"})])
    assert client.count("c").count == 1
    ricrea_collezione(client, "c", 3)
    assert client.count("c").count == 0


def test_carica_punti_con_lo_stesso_id_non_duplica():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    punti = [
        (ID_1, [1.0, 0.0, 0.0], {"localita": "Aquileia"}),
        (ID_2, [0.0, 1.0, 0.0], {"localita": "Udine"}),
    ]
    carica_punti(client, "c", punti)
    carica_punti(client, "c", punti)
    assert client.count("c").count == 2


def test_i_filtri_per_sezione_versione_e_tipo_usano_le_chiavi_del_payload():
    # chiavi e valori del payload reale, interrogati con la libreria vera (modalità in memoria)
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    base = {"doc_type": "guida_turistica", "section": "Cosa vedere", "localita": "Aquileia"}
    carica_punti(client, "c", [
        (ID_1, [1.0, 0.0, 0.0], {**base, "version": 111}),
        (ID_2, [1.0, 0.1, 0.0], {**base, "version": 222}),
    ])

    def conta(chiave, valore):
        filtro = models.Filter(must=[models.FieldCondition(key=chiave, match=models.MatchValue(value=valore))])
        return len(client.scroll("c", scroll_filter=filtro, limit=10)[0])

    assert conta("version", 111) == 1
    assert conta("version", 999) == 0
    assert conta("doc_type", "guida_turistica") == 2
    assert conta("doc_type", "altro") == 0
    assert conta("section", "Cosa vedere") == 2


def test_gli_indici_coprono_localita_sezione_tipo_e_versione():
    assert set(INDICI) == {"localita", "section", "doc_type", "version"}
    assert INDICI["version"] == models.PayloadSchemaType.INTEGER
    assert all(INDICI[c] == models.PayloadSchemaType.KEYWORD for c in ("localita", "section", "doc_type"))


def test_carica_punti_a_batch():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 2)
    punti = [
        (f"00000000-0000-0000-0000-{i:012d}", [1.0, float(i)], {"n": i}) for i in range(1, 6)
    ]
    carica_punti(client, "c", punti, dimensione_batch=2)
    assert client.count("c").count == 5
```

- [ ] **Step 2: Esegui i test e verifica che falliscano**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_payload.py ingestion\tests\test_indicizza.py -v
```

Atteso: `ModuleNotFoundError` per `ingestion.payload` e `ingestion.indicizza`.

- [ ] **Step 3: Implementa `payload.py`**

`ingestion/ingestion/payload.py`:

```python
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
```

- [ ] **Step 4: Implementa `indicizza.py`**

`ingestion/ingestion/indicizza.py`:

```python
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
```

- [ ] **Step 5: Esegui i test e verifica che passino**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_payload.py ingestion\tests\test_indicizza.py -v
```

Atteso: `8 passed`. Se `test_indicizza.py` fallisce per un attributo o una firma di `qdrant-client` (primo contatto con l'API reale, vedi "Stato di verifica"), correggi **solo** `indicizza.py`, senza cambiare il comportamento verificato dai test, e annota la differenza.

- [ ] **Step 6: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/payload.py ingestion/ingestion/indicizza.py ingestion/tests/test_payload.py ingestion/tests/test_indicizza.py
git commit -m "feat(ingestion): payload dei chunk, ID deterministici e indicizzazione Qdrant" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Configurazione, CLI e immagine Docker (`config.py`, `__main__.py`, `Dockerfile`)

**Fase 1 · G3.**

**Files:**
- Create: `ingestion/ingestion/config.py`, `ingestion/ingestion/__main__.py`, `ingestion/Dockerfile`, `ingestion/.dockerignore`
- Modify: `.env.example` (aggiunta in coda)
- Test: `ingestion/tests/test_config.py`, `ingestion/tests/test_main.py`

**Interfaces:**
- Consumes: tutto ciò che producono i Task 1–6.
- Produces:
  - `ConfigMancante(RuntimeError)`; `Config.da_env(env: Mapping[str, str] | None = None) -> Config` (campi: `embedding_base_url`, `embedding_model`, `embedding_doc_prefix` con spazio finale oppure vuoto, `qdrant_url`, `qdrant_collection`, `data_dir`, `wiki_user_agent`, `wiki_pausa_s`, `chunk_min_chars`, `chunk_max_chars`, `chunk_overlap_chars`, `chunk_merge_chars`).
  - `esegui(config, localita, *, scarica, embed, qdrant, solo_chunk=False, stampa=print) -> int`: exit code 0 se tutto ok, 1 se una località non produce chunk. Scrive sempre `data_dir/processed/chunks.jsonl`. Stampa `ATTENZIONE` se compaiono sezioni fuori da `SEZIONI_ATTESE`.
  - CLI: `python -m ingestion [--localita NOME ...] [--refresh] [--solo-chunk]`. Exit code 2 per località ignote o configurazione mancante. **Un'esecuzione con `--localita` produce un indice con solo quelle località** (la collezione viene ricreata).

- [ ] **Step 1: Scrivi i test che falliscono**

`ingestion/tests/test_config.py`:

```python
from pathlib import Path

import pytest

from ingestion.config import Config, ConfigMancante


def test_user_agent_e_obbligatorio():
    with pytest.raises(ConfigMancante, match="WIKI_USER_AGENT"):
        Config.da_env({})
    with pytest.raises(ConfigMancante, match="WIKI_USER_AGENT"):
        Config.da_env({"WIKI_USER_AGENT": "   "})


def test_valori_di_default():
    config = Config.da_env({"WIKI_USER_AGENT": "prova/0.1 (contatto)"})
    assert config.wiki_user_agent == "prova/0.1 (contatto)"
    assert config.embedding_model == "text-embedding-nomic-embed-text-v1.5"
    assert config.embedding_doc_prefix == "search_document: "
    assert config.qdrant_collection == "wikivoyage_fvg"
    assert config.data_dir == Path("/data")
    assert (config.chunk_min_chars, config.chunk_max_chars, config.chunk_overlap_chars) == (250, 2000, 200)
    assert config.chunk_merge_chars == 1200
    assert config.wiki_pausa_s == 5.0


def test_il_prefisso_perde_gli_spazi_di_compose_e_ne_riceve_uno_solo():
    config = Config.da_env({"WIKI_USER_AGENT": "x", "EMBEDDING_DOC_PREFIX": "search_document:"})
    assert config.embedding_doc_prefix == "search_document: "


def test_prefisso_vuoto_significa_modello_senza_prefissi():
    config = Config.da_env({"WIKI_USER_AGENT": "x", "EMBEDDING_DOC_PREFIX": ""})
    assert config.embedding_doc_prefix == ""


def test_override_da_env_e_url_senza_slash_finale():
    config = Config.da_env(
        {
            "WIKI_USER_AGENT": "x",
            "EMBEDDING_BASE_URL": "http://localhost:1234/v1/",
            "CHUNK_MAX_CHARS": "900",
            "CHUNK_MERGE_CHARS": "800",
            "WIKI_PAUSA_S": "2.5",
            "DATA_DIR": "./data",
        }
    )
    assert config.embedding_base_url == "http://localhost:1234/v1"
    assert config.chunk_max_chars == 900
    assert config.chunk_merge_chars == 800
    assert config.wiki_pausa_s == 2.5
    assert config.data_dir == Path("./data")
```

`ingestion/tests/test_main.py`:

```python
import json

from qdrant_client import QdrantClient

from ingestion.__main__ import esegui
from ingestion.config import Config
from ingestion.localita import trova_localita
from ingestion.wikivoyage import Pagina

TESTO = (
    "Frase introduttiva.\n\n"
    "== Cosa vedere ==\n" + "Basilica antica. " * 30 + "\n\n"
    "== Dove mangiare ==\n" + "Trattoria tipica. " * 30
)


def _config(tmp_path):
    return Config.da_env({"WIKI_USER_AGENT": "test", "DATA_DIR": str(tmp_path)})


def _embed(testi):
    return [[1.0, 0.0, 0.0] for _ in testi]


def _scarica(titolo):
    return Pagina(titolo, 7, TESTO)


def _localita():
    return [trova_localita("Aquileia"), trova_localita("Duino-Aurisina")]


def _punti(client, collezione="wikivoyage_fvg"):
    punti, _ = client.scroll(collezione, limit=1000, with_payload=True)
    return punti


def test_indicizza_i_chunk_con_il_payload_concordato(tmp_path):
    client = QdrantClient(":memory:")
    uscite = []
    rc = esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=uscite.append
    )
    assert rc == 0
    punti = _punti(client)
    assert len(punti) == 6  # 3 chunk per pagina: intro, Cosa vedere, Dove mangiare
    campi = {"source", "title", "localita", "section", "subsection", "version", "chunk_index", "text", "doc_type"}
    assert all(set(p.payload) == campi for p in punti)
    assert {p.payload["doc_type"] for p in punti} == {"guida_turistica"}
    assert {p.payload["localita"] for p in punti} == {"Aquileia", "Duino-Aurisina"}
    assert any("Indicizzati 6 chunk" in riga for riga in uscite)


def test_rilanciare_produce_lo_stesso_indice(tmp_path):
    client = QdrantClient(":memory:")
    config = _config(tmp_path)
    esegui(config, _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=lambda r: None)
    primi = sorted(p.id for p in _punti(client))
    esegui(config, _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=lambda r: None)
    secondi = sorted(p.id for p in _punti(client))
    assert primi == secondi
    assert len(secondi) == 6


def test_scrive_il_dump_dei_chunk(tmp_path):
    esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=_embed,
        qdrant=QdrantClient(":memory:"), stampa=lambda r: None,
    )
    righe = (tmp_path / "processed" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(righe) == 6
    primo = json.loads(righe[0])
    assert primo["localita"] == "Aquileia" and primo["chunk_index"] == 0


def test_localita_senza_chunk_fallisce_e_non_tocca_qdrant(tmp_path):
    client = QdrantClient(":memory:")
    uscite = []
    rc = esegui(
        _config(tmp_path),
        [trova_localita("Aquileia")],
        scarica=lambda titolo: Pagina(titolo, 1, "== Altri progetti ==\nSolo link."),
        embed=_embed,
        qdrant=client,
        stampa=uscite.append,
    )
    assert rc == 1
    assert any("nessun chunk per: Aquileia" in riga for riga in uscite)
    assert not client.collection_exists("wikivoyage_fvg")


def test_solo_chunk_non_richiede_embedding_ne_qdrant(tmp_path):
    rc = esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=None, qdrant=None,
        solo_chunk=True, stampa=lambda r: None,
    )
    assert rc == 0
    assert (tmp_path / "processed" / "chunks.jsonl").exists()


def test_sezione_non_prevista_produce_un_avviso_senza_fallire(tmp_path):
    uscite = []
    rc = esegui(
        _config(tmp_path),
        [trova_localita("Aquileia")],
        scarica=lambda titolo: Pagina(titolo, 1, "== Sezione inventata ==\n" + "x" * 300),
        embed=_embed,
        qdrant=QdrantClient(":memory:"),
        stampa=uscite.append,
    )
    assert rc == 0
    assert any("ATTENZIONE" in riga and "Sezione inventata" in riga for riga in uscite)
```

- [ ] **Step 2: Esegui i test e verifica che falliscano**

```powershell
& $py -m pytest -c ingestion\pytest.ini ingestion\tests\test_config.py ingestion\tests\test_main.py -v
```

Atteso: `ModuleNotFoundError` per `ingestion.config` e `ingestion.__main__`.

- [ ] **Step 3: Implementa `config.py`**

`ingestion/ingestion/config.py`:

```python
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
```

- [ ] **Step 4: Implementa `__main__.py`**

`ingestion/ingestion/__main__.py`:

```python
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
```

- [ ] **Step 5: Esegui l'intera suite dell'ingestione**

```powershell
& $py -m pytest -c ingestion\pytest.ini -v
```

Atteso: `65 passed` (6 + 5 + 17 + 10 + 5 + 11 + 11).

- [ ] **Step 6: Crea Dockerfile e `.dockerignore`**

`ingestion/Dockerfile`:

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingestion ./ingestion
# ENTRYPOINT (non CMD): gli argomenti di "docker compose run ingestion ..." si accodano.
ENTRYPOINT ["python", "-m", "ingestion"]
```

`ingestion/.dockerignore`:

```text
tests/
__pycache__/
*.pyc
.pytest_cache/
venv/
.venv/
```

- [ ] **Step 7: Verifica che l'immagine si costruisca e mostri l'aiuto**

```powershell
docker build -t chatbotfvg-ingestion ingestion
docker run --rm chatbotfvg-ingestion --help
```

Atteso: build completata; l'aiuto elenca `--localita`, `--refresh`, `--solo-chunk`. Poi `docker image rm chatbotfvg-ingestion` se non serve.

- [ ] **Step 8: Aggiungi le variabili a `.env.example`**

Accoda in fondo a `.env.example` (dopo `BACKEND_PORT=8000`) esattamente:

```text

# --- Ingestione Wikivoyage e ricerca RAG ---
# User-Agent per l'API di it.wikivoyage: nome del progetto e un contatto del team
# (obbligatorio; es. "NomeProgetto/0.1 (contatto del team)"). Finisce nei log di Wikimedia.
WIKI_USER_AGENT=
WIKI_PAUSA_S=5
# Cartella dati dell'ingestione (cache pagine in raw/, chunk in processed/)
DATA_DIR=/data
# Prefissi di task del modello di embedding (nomic: obbligatori). Vuoti = modello senza prefissi.
EMBEDDING_DOC_PREFIX=search_document:
EMBEDDING_QUERY_PREFIX=search_query:
# Chunking, in caratteri
CHUNK_MIN_CHARS=250
CHUNK_MAX_CHARS=2000
CHUNK_OVERLAP_CHARS=200
# Sottosezioni e paragrafi vicini della stessa sezione si accorpano finché il totale resta entro questo valore
CHUNK_MERGE_CHARS=1200
# Soglia sul punteggio coseno: sotto, il passaggio è non pertinente e viene scartato.
# Fasce: da 0.8 molto pertinente, da 0.6 utilizzabile, da 0.5 documentazione in più (da verificare con i test)
RAG_SCORE_THRESHOLD=0.5
# Server MCP: 1 = cerca_luoghi usa i passaggi di prova; 0 = ricerca vera su Qdrant (dopo l'ingestione)
RICERCA_FINTA=1
```

- [ ] **Step 9: Commit (solo se autorizzato)**

```powershell
git add ingestion/ingestion/config.py ingestion/ingestion/__main__.py ingestion/Dockerfile ingestion/.dockerignore ingestion/tests/test_config.py ingestion/tests/test_main.py .env.example
git commit -m "feat(ingestion): configurazione, CLI, immagine Docker e variabili .env" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Fetta verticale reale: Aquileia, Cividale, Duino (ingestione)

**Fase 1 · G3.** Primo contatto con servizi reali. Nessun file di codice nuovo; il risultato è un indice reale e i dati per i Task successivi.

**Files:** nessuno creato nel repository (`data/raw/` e `data/processed/` sono ignorati da git).

**Interfaces:**
- Consumes: ingestione completa (Task 1–7), LM Studio con il modello di embedding caricato, Docker.
- Produces: collezione `wikivoyage_fvg` su un Qdrant locale con i chunk delle 3 località; `data/processed/chunks.jsonl`; conferma empirica della dimensione del vettore.

- [ ] **Step 1: Imposta le variabili nella finestra PowerShell di lavoro**

```powershell
$env:PYTHONPATH = "ingestion"
$env:DATA_DIR = ".\data"
$env:WIKI_USER_AGENT = "ingestione-corpus-wikivoyage/0.1"   # scelto dall'utente: generico, senza dati del progetto
$env:EMBEDDING_BASE_URL = "http://localhost:1234/v1"
$env:QDRANT_URL = "http://localhost:6333"
```

Le variabili valgono solo per questa finestra. Lo User-Agent finisce nei log di Wikimedia: l'utente ha scelto una stringa generica, senza nome del progetto né contatti. Il 2026-12-01 il download con questa stringa funziona; se Wikimedia la rifiutasse, cambiala solo con il consenso dell'utente.

- [ ] **Step 2: Verifica LM Studio e avvia un Qdrant locale**

```powershell
Invoke-RestMethod http://localhost:1234/v1/models | ConvertTo-Json -Depth 3
# Volume con nome e riavvio automatico (dal 2026-12-11): i dati sopravvivono a docker rm e al riavvio del PC
docker run -d --name qdrant-dev -p 6333:6333 -v qdrant_fvg:/qdrant/storage --restart unless-stopped qdrant/qdrant:v1.12.4
Invoke-RestMethod http://localhost:6333/collections
```

Atteso: l'elenco dei modelli di LM Studio contiene `text-embedding-nomic-embed-text-v1.5`. Se l'id è diverso, imposta `$env:EMBEDDING_MODEL` con l'id mostrato. Qdrant risponde con `result.collections` vuoto.

- [ ] **Step 3: Esegui solo download e chunking (senza embedding)**

```powershell
& $py -m ingestion --localita Aquileia "Cividale del Friuli" Duino-Aurisina --solo-chunk
$LASTEXITCODE
```

Atteso: una riga di report per ciascuna località e `Solo chunk: scritto ...chunks.jsonl`; `$LASTEXITCODE` = 0; nessuna riga `ATTENZIONE`. Durata ~20 s per la pausa di 5 s tra le richieste. Chunk misurati il 2026-12-01: Aquileia 18, Cividale 8, Duino 7, in tutto 33 (variano se le pagine cambiano). Se compare `403 Forbidden` ("robot policy"), il client non usa HTTP/2: vedi `crea_client_http` (Task 4).

- [ ] **Step 4: Ispeziona i chunk**

```powershell
Get-Content data\processed\chunks.jsonl -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json } | Group-Object localita,section | Select-Object Count,Name | Format-Table -AutoSize
Get-Content data\processed\chunks.jsonl -Encoding utf8 -TotalCount 3
```

Controlla a mano: (a) nessun chunk con `section` "Altri progetti"; (b) i testi sono leggibili, senza marcatori numerici ` 1 ` residui nelle voci di "Cosa vedere"; (c) esiste un chunk `Cividale del Friuli` / `Dove mangiare`, necessario al caso `ci-mangiare-con-filtro`. Se (c) manca, **non** forzare: annotalo e sostituisci quel caso nel Task 10.

- [ ] **Step 5: Verifica a campione tre URL con ancora**

Verifica che l'identificatore della sezione esista nell'HTML della pagina (equivale ad aprire l'URL nel browser):

```powershell
$ua = "ingestione-corpus-wikivoyage/0.1"
foreach ($coppia in @(@("Aquileia","Cosa_vedere"), @("Cividale_del_Friuli","Dove_mangiare"), @("Duino","Cosa_vedere"))) {
    $html = curl.exe -s -A $ua ("https://it.wikivoyage.org/wiki/" + $coppia[0])
    "{0}#{1}: {2}" -f $coppia[0], $coppia[1], $(if ($html -match ('id="' + $coppia[1] + '"')) { "ancora presente" } else { "ANCORA ASSENTE" })
    Start-Sleep -Seconds 5
}
```

Atteso: "ancora presente" per tutte e tre. Se un'ancora manca, correggi `url_pagina` in `payload.py` (con un test) prima di proseguire.

- [ ] **Step 6: Esegui l'ingestione completa sulle 3 località (con embedding e indicizzazione)**

```powershell
& $py -m ingestion --localita Aquileia "Cividale del Friuli" Duino-Aurisina
$LASTEXITCODE
```

Atteso: ultima riga `Indicizzati N chunk in 'wikivoyage_fvg' (vettori a 768 dimensioni)`; `$LASTEXITCODE` = 0. Questa è la conferma empirica della dimensione 768 (verificata il 2026-12-01: 33 chunk, vettori a 768 dimensioni). Se compare un avviso di incompatibilità tra `qdrant-client` e il server, allinea `qdrant-client` alla versione minore del server (1.12.x per `v1.12.4`).

- [ ] **Step 7: Verifica l'indice in Qdrant**

```powershell
(Invoke-RestMethod http://localhost:6333/collections/wikivoyage_fvg).result | Select-Object points_count, @{n="dim";e={$_.config.params.vectors.size}}
Invoke-RestMethod -Method Post -Uri http://localhost:6333/collections/wikivoyage_fvg/points/scroll -ContentType "application/json" -Body '{"limit":2,"with_payload":true,"with_vector":false}' | ConvertTo-Json -Depth 6
```

Atteso: `points_count` uguale a N dello Step 6; `dim` = 768; il payload dei due punti contiene i nove campi del contratto.

Prova anche la richiesta REST di ricerca, la stessa che userà il server MCP (Task 9), con un filtro su località:

```powershell
$script = @'
import json, sys, urllib.request
sys.path.insert(0, "ingestion")
from ingestion.embedding import Embedder

e = Embedder("http://localhost:1234/v1", "text-embedding-nomic-embed-text-v1.5")
vettore = e.embed(["search_query: Quali sono gli orari della Basilica di Aquileia?"])[0]
corpo = {"vector": vettore, "limit": 3, "with_payload": True,
         "filter": {"must": [{"key": "localita", "match": {"value": "Aquileia"}}]}}
rich = urllib.request.Request("http://localhost:6333/collections/wikivoyage_fvg/points/search",
                              data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"}, method="POST")
r = json.loads(urllib.request.urlopen(rich, timeout=30).read())
print(sorted(r), sorted(r["result"][0]))
for p in r["result"]:
    print("%.3f  %s  %s" % (p["score"], p["payload"]["section"], p["payload"]["text"][:60].replace("\n", " ")))
'@
$script | & $py -X utf8 -
```

Atteso (verificato il 2026-12-01): chiavi `['result', 'status', 'time']` e `['id', 'payload', 'score', 'version']`; il primo risultato è il chunk della Basilica con punteggio intorno a 0,78 e il secondo è il suo pezzo successivo con il nome ripetuto (`… (continua)`).

- [ ] **Step 8: Verifica la ripetibilità**

Rilancia il comando dello Step 6 (usa la cache, nessun download) e ripeti lo Step 7. Atteso: stesso `points_count`, stessi ID dei punti. Lascia acceso `qdrant-dev` per i Task 10 e 11.

- [ ] **Step 9: Nessun commit**

Questo task non modifica file tracciati. Verifica con `git status --short`: non devono comparire `data/`.

---

### Task 9: Worktree e ricerca su Qdrant (`ricerca_qdrant.py`)

**Fase 2 · G3–G4.** Si lavora in `$ric`, su un ramo basato su `origin/dev/gg`, perché il codice importa moduli del pacchetto del collega.

**Files (in `$ric`):**
- Create: `mcp_server/mcp_server/ricerca_qdrant.py`
- Test: `mcp_server/tests/test_ricerca_qdrant.py`

**Interfaces:**
- Consumes: dal pacchetto del collega `mcp_server.errori` (`ARGOMENTO_NON_VALIDO`, `LOCALITA_NON_COPERTA`, `NESSUN_RISULTATO`, `RICERCA_NON_DISPONIBILE`, `ErroreStrumento`, `risultato_errore`), `mcp_server.geocoding.normalizza`, `mcp_server.ricerca` (`K_MIN`, `K_MAX`, `LOCALITA_CORPUS`, `localita_canonica`); la collezione `wikivoyage_fvg` con il payload del contratto; l'endpoint `/embeddings` di LM Studio.
- Produces:
  - `cerca(query: str, localita: str = "", sezione: str = "", k: int = 5, versione: int | None = None, tipo_documento: str = "") -> dict`: i primi quattro parametri sono quelli concordati con il collega; formato e codici del contratto, mai eccezioni. Ogni record ha `id`, `testo`, `localita`, `titolo`, `sezione`, `sottosezione`, `url`, `versione`, `indice_chunk`, `punteggio`; il risultato ha anche `k_richiesto` e `k_usato`, e `messaggio` dice se `k` è stato ridotto. Ogni risultato, anche d'errore, porta `chiamata_id` (UUID), `eseguita_il` (UTC), `n_risultati` e `punteggio_massimo`.
  - `Ricerca(qdrant_url, collezione, embed_query, soglia=0.0, client=None)` con il metodo `cerca(query, localita="", sezione="", k=5, versione=None, tipo_documento="")`.
  - `crea_ricerca(env=None, qdrant_url=None) -> Ricerca`; `crea_embed_query(base_url, modello, prefisso, client=None) -> Callable[[str], list[float]]`; `sezione_canonica(sezione: str) -> str | None`; `tipo_documento_canonico(tipo: str) -> str | None`; `SEZIONI: tuple[str, ...]` (15); `TIPI_DOCUMENTO: tuple[str, ...]` (`("guida_turistica",)`); `ErroreEmbedding`, `ErroreQdrant`.
  - Variabili lette alla prima chiamata: `QDRANT_URL`, `QDRANT_COLLECTION`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_QUERY_PREFIX`, `RAG_SCORE_THRESHOLD`.

- [ ] **Step 1: Crea il worktree del ramo `rag-ricerca`**

```powershell
git -C $rag fetch origin dev/gg
git -C $rag worktree add --no-track -b rag-ricerca $ric origin/dev/gg
Set-Location $ric
git status --short
git log --oneline -n 3
```

Atteso: `git status` vuoto; il ramo è `rag-ricerca`; l'ultimo commit è quello di `origin/dev/gg` (al 2026-11-30: `644e00a docs: chiarisce dove collegare la ricerca vera di cerca_luoghi`; può essere più recente se il collega ha pubblicato). `--no-track` evita che un `git push` del ramo punti a `dev/gg`.

- [ ] **Step 2: Controlla i moduli del collega che si riusano**

```powershell
Select-String -Path mcp_server\mcp_server\ricerca.py -Pattern "^LOCALITA_CORPUS|^def localita_canonica|^K_MIN"
Select-String -Path mcp_server\mcp_server\errori.py -Pattern "^(ARGOMENTO_NON_VALIDO|LOCALITA_NON_COPERTA|NESSUN_RISULTATO|RICERCA_NON_DISPONIBILE) "
Select-String -Path mcp_server\mcp_server\geocoding.py -Pattern "^def normalizza"
```

Atteso: tutte le righe presenti. Se manca un nome (il collega ha rinominato qualcosa), fermati e aggiorna il piano: non duplicare il codice.

- [ ] **Step 3: Scrivi il test che fallisce**

`mcp_server/tests/test_ricerca_qdrant.py`:

```python
# Test di ricerca_qdrant: Qdrant e LM Studio simulati con httpx.MockTransport (nessuna rete).
import importlib.util
import json
import re
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from mcp_server import ricerca_qdrant as modulo
from mcp_server.ricerca import LOCALITA_CORPUS
from mcp_server.ricerca_qdrant import (
    SEZIONI,
    TIPI_DOCUMENTO,
    ErroreEmbedding,
    Ricerca,
    crea_embed_query,
    crea_ricerca,
    sezione_canonica,
)

RADICE = Path(__file__).resolve().parents[2]  # radice del repository (due livelli sopra tests/)


def _punto(localita="Aquileia", sezione="Cosa vedere", testo="La Basilica.", score=0.91234):
    pagina = localita.replace(" ", "_")
    return {
        "id": "00000000-0000-0000-0000-000000000001",
        "version": 1,
        "score": score,
        "payload": {
            "text": testo,
            "localita": localita,
            "section": sezione,
            "source": f"https://it.wikivoyage.org/wiki/{pagina}#{sezione.replace(' ', '_')}",
            "title": localita,
            "subsection": None,
            "version": 123,
            "chunk_index": 4,
        },
    }


def _qdrant(*punti):
    return httpx.Response(200, json={"result": list(punti), "status": "ok", "time": 0.001})


def _ricerca(handler, soglia=0.0, embed=lambda query: [1.0, 0.0, 0.0]):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Ricerca("http://qdrant:6333/", "c", embed, soglia=soglia, client=client)


def _corpo(richiesta):
    return json.loads(richiesta.content)


def test_formato_del_risultato_e_richiesta_a_qdrant():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto(), _punto("Duino-Aurisina", "Cosa vedere", "Il castello.", 0.5))

    risposta = _ricerca(handler).cerca("basilica", "", "", 5)
    id_punto = "00000000-0000-0000-0000-000000000001"
    traccia = {c: risposta.pop(c) for c in ("chiamata_id", "eseguita_il", "n_risultati", "punteggio_massimo")}
    assert traccia["n_risultati"] == 2 and traccia["punteggio_massimo"] == 0.912
    assert risposta == {
        "risultati": [
            {
                "id": id_punto,
                "testo": "La Basilica.",
                "localita": "Aquileia",
                "titolo": "Aquileia",
                "sezione": "Cosa vedere",
                "sottosezione": None,
                "url": "https://it.wikivoyage.org/wiki/Aquileia#Cosa_vedere",
                "versione": 123,
                "indice_chunk": 4,
                "punteggio": 0.912,
            },
            {
                "id": id_punto,
                "testo": "Il castello.",
                "localita": "Duino-Aurisina",
                "titolo": "Duino-Aurisina",
                "sezione": "Cosa vedere",
                "sottosezione": None,
                "url": "https://it.wikivoyage.org/wiki/Duino-Aurisina#Cosa_vedere",
                "versione": 123,
                "indice_chunk": 4,
                "punteggio": 0.5,
            },
        ],
        "errore": None,
        "messaggio": None,
        "k_richiesto": 5,
        "k_usato": 5,
    }
    assert richieste[0].method == "POST"
    assert str(richieste[0].url) == "http://qdrant:6333/collections/c/points/search"
    assert _corpo(richieste[0]) == {"vector": [1.0, 0.0, 0.0], "limit": 5, "with_payload": True}


def test_filtri_con_alias_di_localita_e_di_sezione():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto("Cividale del Friuli", "Cosa vedere"))

    risposta = _ricerca(handler).cerca("tempietto", "Cividale", "Da vedere", 3)
    assert risposta["errore"] is None
    assert _corpo(richieste[0])["limit"] == 3
    assert _corpo(richieste[0])["filter"] == {
        "must": [
            {"key": "localita", "match": {"value": "Cividale del Friuli"}},
            {"key": "section", "match": {"value": "Cosa vedere"}},
        ]
    }


FORMATO_ORARIO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def test_ogni_risultato_porta_id_orario_e_riepilogo():
    # traccia della chiamata: serve a dire quale chiamata è stata eseguita, quando e con che esito
    risposta = _ricerca(lambda r: _qdrant(_punto(score=0.8), _punto("Grado", score=0.6))).cerca("basilica")
    assert str(uuid.UUID(risposta["chiamata_id"])) == risposta["chiamata_id"]
    assert FORMATO_ORARIO.match(risposta["eseguita_il"])
    assert risposta["n_risultati"] == 2
    assert risposta["punteggio_massimo"] == 0.8


def test_ogni_errore_porta_id_orario_e_riepilogo_vuoto():
    casi = {
        "localita_non_coperta": lambda ric: ric.cerca("x", "Venezia"),
        "argomento_non_valido": lambda ric: ric.cerca("", "", "", 5),
        "nessun_risultato": lambda ric: ric.cerca("x"),
    }
    for atteso, chiama in casi.items():
        risposta = chiama(_ricerca(lambda r: _qdrant()))
        assert risposta["errore"] == atteso
        assert uuid.UUID(risposta["chiamata_id"]) and FORMATO_ORARIO.match(risposta["eseguita_il"]), atteso
        assert risposta["n_risultati"] == 0 and risposta["punteggio_massimo"] is None, atteso
    # servizi non raggiungibili e collezione assente
    for stato in (500, 404):
        risposta = _ricerca(lambda r, s=stato: httpx.Response(s, json={})).cerca("x")
        assert risposta["errore"] == "ricerca_non_disponibile"
        assert uuid.UUID(risposta["chiamata_id"]) and risposta["n_risultati"] == 0


def test_gli_id_delle_chiamate_sono_tutti_diversi():
    ricerca = _ricerca(lambda r: _qdrant(_punto()))
    id_chiamate = {ricerca.cerca("basilica")["chiamata_id"] for _ in range(20)}
    assert len(id_chiamate) == 20


def test_la_funzione_del_server_aggiunge_la_traccia_anche_con_configurazione_non_valida(monkeypatch):
    monkeypatch.setattr(modulo, "_istanza", None)
    monkeypatch.setenv("RAG_SCORE_THRESHOLD", "non-un-numero")
    risposta = modulo.cerca("basilica")
    assert risposta["errore"] == "ricerca_non_disponibile"
    assert uuid.UUID(risposta["chiamata_id"]) and FORMATO_ORARIO.match(risposta["eseguita_il"])


def test_filtri_su_versione_e_tipo_di_documento():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    risposta = _ricerca(handler).cerca("basilica", "Aquileia", "Cosa vedere", 5, versione=912378, tipo_documento="guida_turistica")
    assert risposta["errore"] is None
    assert _corpo(richieste[0])["filter"] == {
        "must": [
            {"key": "localita", "match": {"value": "Aquileia"}},
            {"key": "section", "match": {"value": "Cosa vedere"}},
            {"key": "doc_type", "match": {"value": "guida_turistica"}},
            {"key": "version", "match": {"value": 912378}},
        ]
    }


def test_tipo_di_documento_accetta_maiuscole_e_spazi():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    _ricerca(handler).cerca("basilica", tipo_documento="  Guida Turistica ")
    assert _corpo(richieste[0])["filter"]["must"] == [{"key": "doc_type", "match": {"value": "guida_turistica"}}]


def test_tipo_di_documento_inesistente_elenca_quelli_validi():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", tipo_documento="articolo")
    assert risposta["errore"] == "argomento_non_valido"
    assert "articolo" in risposta["messaggio"] and "guida_turistica" in risposta["messaggio"]


def test_versione_non_intera_e_un_errore_e_vuota_significa_nessun_filtro():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    ricerca = _ricerca(handler)
    for versione in ("912378", 1.5, True, [1]):
        risposta = ricerca.cerca("basilica", versione=versione)
        assert risposta["errore"] == "argomento_non_valido", versione
        assert "versione" in risposta["messaggio"] and "intero" in risposta["messaggio"]
    assert richieste == []  # nessuna chiamata a Qdrant per i valori non validi
    ricerca.cerca("basilica", versione=None, tipo_documento="")
    assert "filter" not in _corpo(richieste[0])


def test_versione_senza_chunk_corrispondenti_e_nessun_risultato():
    risposta = _ricerca(lambda r: _qdrant()).cerca("basilica", versione=1)
    assert risposta["errore"] == "nessun_risultato" and risposta["risultati"] == []


def test_la_funzione_del_server_mantiene_i_primi_quattro_parametri_e_aggiunge_i_filtri_in_coda():
    import inspect

    from mcp_server import ricerca_qdrant

    parametri = list(inspect.signature(ricerca_qdrant.cerca).parameters)
    assert parametri[:4] == ["query", "localita", "sezione", "k"]  # firma concordata con il collega
    assert parametri[4:] == ["versione", "tipo_documento"]


def test_senza_filtri_la_richiesta_non_ha_il_campo_filter():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    _ricerca(handler).cerca("basilica", "  ", "", 5)
    assert "filter" not in _corpo(richieste[0])


def test_localita_non_coperta_non_chiama_qdrant():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", "Venezia", "", 5)
    assert risposta["risultati"] == []
    assert risposta["errore"] == "localita_non_coperta"
    assert "Venezia" in risposta["messaggio"]
    # il messaggio elenca i valori validi: il modello può correggersi
    assert "Cividale del Friuli" in risposta["messaggio"] and "Valvasone Arzene" in risposta["messaggio"]


def test_sezione_sconosciuta_elenca_quelle_valide():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", "", "Attrazioni", 5)
    assert risposta["errore"] == "argomento_non_valido"
    assert "Cosa vedere" in risposta["messaggio"] and "Dove mangiare" in risposta["messaggio"]


def test_k_oltre_il_massimo_viene_ridotto_e_la_riduzione_e_scritta_nel_risultato():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    risposta = _ricerca(handler).cerca("basilica", "", "", 15)
    assert _corpo(richieste[0])["limit"] == 10  # il limite lo impone il codice
    assert risposta["errore"] is None and len(risposta["risultati"]) == 1
    assert (risposta["k_richiesto"], risposta["k_usato"]) == (15, 10)
    assert "15" in risposta["messaggio"] and "10" in risposta["messaggio"] and "ridotto" in risposta["messaggio"]


def test_k_sotto_il_minimo_viene_portato_a_uno():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    for k in (0, -3):
        risposta = _ricerca(handler).cerca("basilica", "", "", k)
        assert _corpo(richieste[-1])["limit"] == 1
        assert (risposta["k_richiesto"], risposta["k_usato"]) == (k, 1)
        assert "portato a 1" in risposta["messaggio"]


def test_k_nei_limiti_non_ha_avvisi():
    risposta = _ricerca(lambda r: _qdrant(_punto())).cerca("basilica", "", "", 10)
    assert risposta["messaggio"] is None
    assert (risposta["k_richiesto"], risposta["k_usato"]) == (10, 10)


def test_k_non_intero_e_un_errore():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    ricerca = _ricerca(handler)
    for k in ("5", 2.5, True, None):
        risposta = ricerca.cerca("basilica", "", "", k)
        assert risposta["errore"] == "argomento_non_valido", k
        assert "numero intero tra 1 e 10" in risposta["messaggio"]


def test_i_metadati_mancanti_nel_payload_diventano_none_senza_scartare_il_passaggio():
    punto = _punto()
    for chiave in ("title", "subsection", "version", "chunk_index"):
        del punto["payload"][chiave]
    risposta = _ricerca(lambda r: _qdrant(punto)).cerca("basilica", "", "", 5)
    record = risposta["risultati"][0]
    assert record["testo"] == "La Basilica." and record["localita"] == "Aquileia"
    assert (record["titolo"], record["sottosezione"], record["versione"], record["indice_chunk"]) == (None,) * 4


def test_collezione_assente_ha_un_messaggio_dedicato():
    risposta = _ricerca(lambda r: httpx.Response(404, json={"status": {"error": "Not found"}})).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"
    assert risposta["risultati"] == []
    assert "indice dei documenti non è stato ancora creato" in risposta["messaggio"]
    assert "'c'" in risposta["messaggio"]  # nome della collezione


def test_query_vuota():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    for query in ("", "   ", None):
        assert _ricerca(handler).cerca(query, "", "", 5)["errore"] == "argomento_non_valido"


def test_nessun_risultato_se_qdrant_non_trova_nulla():
    risposta = _ricerca(lambda r: _qdrant()).cerca("pizza", "", "", 5)
    assert risposta["risultati"] == []
    assert risposta["errore"] == "nessun_risultato"
    assert risposta["messaggio"]


def test_la_soglia_scarta_i_passaggi_poco_pertinenti():
    def handler(richiesta):
        return _qdrant(_punto(score=0.9), _punto("Udine", score=0.6), _punto("Grado", score=0.4))

    assert [r["localita"] for r in _ricerca(handler, soglia=0.5).cerca("x", "", "", 5)["risultati"]] == [
        "Aquileia",
        "Udine",
    ]
    assert _ricerca(handler, soglia=0.95).cerca("x", "", "", 5)["errore"] == "nessun_risultato"


def test_punti_con_payload_incompleto_sono_scartati():
    senza_url = _punto("Udine")
    del senza_url["payload"]["source"]
    risposta = _ricerca(lambda r: _qdrant(senza_url, _punto("Grado"))).cerca("x", "", "", 5)
    assert [r["localita"] for r in risposta["risultati"]] == ["Grado"]
    assert _ricerca(lambda r: _qdrant(senza_url)).cerca("x", "", "", 5)["errore"] == "nessun_risultato"


def test_qdrant_non_disponibile_diventa_risultato_con_messaggio():
    casi = {
        "errore_http": lambda r: httpx.Response(500, text="errore"),
        "collezione_assente": lambda r: httpx.Response(404, json={"status": {"error": "Not found"}}),
        "risposta_non_json": lambda r: httpx.Response(200, text="non json"),
        "senza_result": lambda r: httpx.Response(200, json={"status": "ok"}),
    }
    for nome, handler in casi.items():
        risposta = _ricerca(handler).cerca("x", "", "", 5)
        assert risposta["errore"] == "ricerca_non_disponibile", nome
        assert risposta["risultati"] == [] and risposta["messaggio"], nome


def test_connessione_rifiutata_diventa_ricerca_non_disponibile():
    def handler(richiesta):
        raise httpx.ConnectError("connessione rifiutata")

    assert _ricerca(handler).cerca("x", "", "", 5)["errore"] == "ricerca_non_disponibile"


def test_embedding_non_disponibile_diventa_ricerca_non_disponibile():
    def embed_giu(query):
        raise ErroreEmbedding("LM Studio spento")

    risposta = _ricerca(lambda r: _qdrant(), embed=embed_giu).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"


def test_mai_eccezioni_neanche_per_errori_imprevisti():
    def embed_rotto(query):
        raise RuntimeError("boom")

    risposta = _ricerca(lambda r: _qdrant(), embed=embed_rotto).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"


def test_sezione_canonica():
    assert sezione_canonica("Cosa vedere") == "Cosa vedere"
    assert sezione_canonica("  COSA   vedere ") == "Cosa vedere"
    assert sezione_canonica("Da vedere") == "Cosa vedere"
    assert sezione_canonica("dove mangiare") == "Dove mangiare"
    assert sezione_canonica("Attrazioni") is None
    assert len(SEZIONI) == 15 and len(set(SEZIONI)) == 15
    assert "Altri progetti" not in SEZIONI


def test_crea_embed_query_aggiunge_il_prefisso_di_task():
    richieste = []

    def handler(richiesta):
        richieste.append((str(richiesta.url), json.loads(richiesta.content)))
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.5, 0.5]}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    embed = crea_embed_query("http://lm/v1/", "modello", "search_query:", client=client)
    assert embed("Cosa vedere") == [0.5, 0.5]
    assert richieste[0][0] == "http://lm/v1/embeddings"
    assert richieste[0][1] == {"model": "modello", "input": ["search_query: Cosa vedere"]}
    crea_embed_query("http://lm/v1", "m", "", client=client)("Cosa vedere")
    assert richieste[1][1]["input"] == ["Cosa vedere"]


def test_crea_embed_query_errore_http():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(ErroreEmbedding, match="non disponibile"):
        crea_embed_query("http://lm/v1", "m", "search_query:", client=client)("x")


def test_crea_ricerca_dall_ambiente():
    assert isinstance(crea_ricerca({}), Ricerca)
    with pytest.raises(ValueError):
        crea_ricerca({"RAG_SCORE_THRESHOLD": "abc"})


def test_cerca_con_configurazione_non_valida_non_solleva():
    with patch.object(modulo, "_istanza", None), patch.dict("os.environ", {"RAG_SCORE_THRESHOLD": "abc"}):
        risposta = modulo.cerca("basilica")
    assert risposta["errore"] == "ricerca_non_disponibile"


def _carica(percorso: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, percorso)
    modulo_caricato = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo_caricato  # necessario ai @dataclass con annotazioni testuali
    spec.loader.exec_module(modulo_caricato)
    return modulo_caricato


def test_sezioni_coincidono_con_quelle_dell_ingestione():
    percorso = RADICE / "ingestion" / "ingestion" / "chunking.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    assert set(SEZIONI) == set(_carica(percorso, "chunking_ingestione").SEZIONI_ATTESE)


def test_tipo_di_documento_coincide_con_quello_dell_ingestione():
    import re

    percorso = RADICE / "ingestion" / "ingestion" / "payload.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    trovato = re.search(r'^TIPO_DOCUMENTO\s*=\s*"([^"]+)"', percorso.read_text(encoding="utf-8"), re.M)
    assert trovato is not None
    assert (trovato.group(1),) == TIPI_DOCUMENTO


def test_localita_coincidono_con_quelle_dell_ingestione():
    percorso = RADICE / "ingestion" / "ingestion" / "localita.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    nomi = [loc.nome for loc in _carica(percorso, "localita_ingestione").LOCALITA]
    assert nomi == list(LOCALITA_CORPUS)
```

- [ ] **Step 4: Esegui il test e verifica che fallisca**

```powershell
& $py -m pytest mcp_server\tests\test_ricerca_qdrant.py -v
```

Atteso: errore di raccolta `ImportError: cannot import name 'ricerca_qdrant' from 'mcp_server'`. Non servono pacchetti nuovi: i test usano solo `httpx` e `pytest`, già nel venv del Task 1.

- [ ] **Step 5: Implementa `ricerca_qdrant.py`**

`mcp_server/mcp_server/ricerca_qdrant.py`:

```python
# Ricerca semantica su Qdrant per cerca_luoghi con RICERCA_FINTA=0.
# Stessa firma e stesso formato della ricerca finta (ricerca.py):
#   cerca(query, localita, sezione, k) -> {"risultati": [...], "errore": None | codice, "messaggio": None | testo}
# Mai eccezioni: ogni problema diventa un risultato con `errore` e `messaggio` in italiano.
# Qdrant e LM Studio si interrogano solo con httpx (API REST): nessuna dipendenza in più.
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
    ) -> None:
        self._url = qdrant_url.rstrip("/")
        self._collezione = collezione
        self._embed_query = embed_query
        self._soglia = soglia  # punteggi sotto questo valore sono scartati
        self._client = client or httpx.Client(timeout=TIMEOUT_S)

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

        punti = self._cerca_punti(self._embed_query(query), condizioni, k)
        risultati = [
            r
            for r in (_in_risultato(p) for p in punti)
            if r is not None and r["punteggio"] >= self._soglia
        ]
        if not risultati:
            raise ErroreStrumento(NESSUN_RISULTATO, "Nessun passaggio trovato nei documenti per questa richiesta.")
        return {
            "risultati": risultati,
            "errore": None,
            "messaggio": nota_k,  # None, oppure la riduzione di k
            "k_richiesto": k_richiesto,
            "k_usato": k,
        }

    def _cerca_punti(self, vettore: list[float], condizioni: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
        corpo: dict[str, Any] = {"vector": vettore, "limit": k, "with_payload": True}
        if condizioni:
            corpo["filter"] = {"must": condizioni}
        try:
            risposta = self._client.post(f"{self._url}/collections/{self._collezione}/points/search", json=corpo)
            if risposta.status_code == 404:  # collezione assente: l'ingestione non è stata ancora eseguita
                raise ErroreStrumento(
                    RICERCA_NON_DISPONIBILE,
                    "La ricerca non è disponibile: l'indice dei documenti non è stato ancora creato "
                    f"(collezione '{self._collezione}' assente).",
                )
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
    except ValueError as errore:  # es. RAG_SCORE_THRESHOLD non numerica
        log.error("configurazione della ricerca non valida: %s", errore)
        return _con_traccia(_non_disponibile())
    return _istanza.cerca(query, localita, sezione, k, versione, tipo_documento)
```

- [ ] **Step 6: Esegui il test e verifica che passi**

```powershell
& $py -m pytest mcp_server\tests\test_ricerca_qdrant.py -v
```

Atteso: `34 passed, 3 skipped`. I tre test saltati confrontano `SEZIONI`, `LOCALITA_CORPUS` e `TIPI_DOCUMENTO` con l'ingestione, che in questo ramo non c'è.

- [ ] **Step 7: Esegui anche i tre test di coerenza con l'ingestione**

```powershell
Copy-Item -Recurse "$rag\ingestion" "$ric\ingestion"
& $py -m pytest mcp_server\tests\test_ricerca_qdrant.py -v
Remove-Item -Recurse -Force "$ric\ingestion"
git status --short
```

Atteso: `37 passed`; dopo la rimozione `git status` non mostra `ingestion/`. Se `test_sezioni_coincidono_con_quelle_dell_ingestione` fallisce, `SEZIONI` (qui) e `SEZIONI_ATTESE` (`ingestion/ingestion/chunking.py`) divergono: allinea le due liste e rilancia.

- [ ] **Step 8: Commit (solo se autorizzato)**

```powershell
git add mcp_server/mcp_server/ricerca_qdrant.py mcp_server/tests/test_ricerca_qdrant.py
git commit -m "feat(mcp_server): ricerca semantica su Qdrant via REST con filtri, soglia ed errori strutturati" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 10: Verifica del retrieval e controllo della soglia

**Fase 2 · G4.**

**Files:**
- Create (in `$ric`): `mcp_server/tests/verifica_retrieval.py`, `mcp_server/tests/casi_retrieval.json`, `mcp_server/tests/verifica_uso_strumento.py`
- Test (in `$ric`): `mcp_server/tests/test_verifica_retrieval.py`, `mcp_server/tests/test_verifica_uso_strumento.py`
- Modify (in `$rag`, solo se la soglia cambia per decisione dell'utente): `.env.example`

**Interfaces:**
- Consumes: `crea_ricerca` (Task 9); l'indice reale del Task 8.
- Produces: `valuta_caso(caso, risposta) -> (bool, str)`; `riassumi(esiti) -> dict` (`hit_rate`, `n_con_fonte`, `errori_ok`, `n_errori`); `accettato(riassunto, soglia_hit) -> bool`; `fascia(punteggio) -> str` e `conta_fasce(punteggi) -> dict` (fasce di pertinenza: da 0,8 molto pertinente, da 0,6 utilizzabile, da 0,5 documentazione in più, sotto 0,5 non pertinente); script eseguibile con `--punteggi`, `--soglia-hit`, `--casi`, `--k`; file dei casi (11 casi sulla fetta).

- [ ] **Step 1: Scrivi il test che fallisce**

`mcp_server/tests/test_verifica_retrieval.py`:

```python
# Test delle funzioni pure di verifica_retrieval e del formato del file dei casi (nessuna rete).
import json
from pathlib import Path

from tests.verifica_retrieval import CASI_PREDEFINITI, accettato, conta_fasce, fascia, riassumi, valuta_caso

CASO = {"id": "x", "query": "q", "attese": [{"localita": "Aquileia", "sezione": "Cosa vedere"}]}
CODICI_ERRORE = {"nessun_risultato", "localita_non_coperta", "ricerca_non_disponibile", "argomento_non_valido"}


def _risposta(*fonti, errore=None):
    risultati = [{"localita": loc, "sezione": sez} for loc, sez in fonti]
    return {"risultati": risultati, "errore": errore}


def test_hit_se_la_fonte_attesa_e_nei_risultati():
    ok, motivo = valuta_caso(CASO, _risposta(("Udine", "Cosa vedere"), ("Aquileia", "Cosa vedere")))
    assert ok and "posizione 2" in motivo


def test_miss_se_la_fonte_attesa_manca():
    ok, motivo = valuta_caso(CASO, _risposta(("Udine", "Cosa vedere")))
    assert not ok and "nessuna fonte attesa" in motivo


def test_errore_inatteso_e_un_fallimento():
    ok, motivo = valuta_caso(CASO, _risposta(errore="nessun_risultato"))
    assert not ok and "errore inatteso" in motivo


def test_errore_atteso():
    caso = {"id": "y", "query": "q", "errore_atteso": "nessun_risultato"}
    assert valuta_caso(caso, _risposta(errore="nessun_risultato"))[0]
    assert not valuta_caso(caso, _risposta(("Udine", "Cosa vedere")))[0]
    assert not valuta_caso(caso, _risposta(errore="ricerca_non_disponibile"))[0]


def test_riassunto_e_criteri_di_accettazione():
    caso_errore = {"id": "e", "query": "q", "errore_atteso": "localita_non_coperta"}
    esiti = [(CASO, True), (CASO, True), (CASO, True), (CASO, True), (CASO, False), (caso_errore, True)]
    riassunto = riassumi(esiti)
    assert riassunto["hit_rate"] == 0.8 and riassunto["n_con_fonte"] == 5
    assert riassunto["errori_ok"] and riassunto["n_errori"] == 1
    assert accettato(riassunto, 0.8)
    assert not accettato(riassunto, 0.9)
    assert not accettato(riassumi([(CASO, True), (caso_errore, False)]), 0.8)


def test_fasce_di_pertinenza_sul_punteggio():
    assert fascia(0.95) == "molto pertinente"
    assert fascia(0.8) == "molto pertinente"
    assert fascia(0.79) == "utilizzabile"
    assert fascia(0.6) == "utilizzabile"
    assert fascia(0.59) == "documentazione in più"
    assert fascia(0.5) == "documentazione in più"
    assert fascia(0.49) == "non pertinente"
    assert fascia(0.0) == "non pertinente"


def test_conta_fasce():
    assert conta_fasce([0.9, 0.85, 0.7, 0.55, 0.3]) == {
        "molto pertinente": 2,
        "utilizzabile": 1,
        "documentazione in più": 1,
        "non pertinente": 1,
    }
    assert sum(conta_fasce([]).values()) == 0


def test_il_file_dei_casi_e_ben_formato():
    casi = json.loads(Path(CASI_PREDEFINITI).read_text(encoding="utf-8"))
    assert len({c["id"] for c in casi}) == len(casi)
    for caso in casi:
        assert caso["query"].strip()
        assert ("attese" in caso) != ("errore_atteso" in caso), caso["id"]
        for fonte in caso.get("attese", []):
            assert set(fonte) == {"localita", "sezione"}
        if "errore_atteso" in caso:
            assert caso["errore_atteso"] in CODICI_ERRORE, caso["id"]
```

- [ ] **Step 2: Esegui il test e verifica che fallisca**

```powershell
Set-Location $ric
& $py -m pytest mcp_server\tests\test_verifica_retrieval.py -v
```

Atteso: `ModuleNotFoundError: No module named 'tests.verifica_retrieval'`.

- [ ] **Step 3: Crea lo script e i casi di prova della fetta**

`mcp_server/tests/verifica_retrieval.py`:

```python
# Verifica del retrieval: hit@k sui casi con fonte attesa ed errori attesi.
#
# Uso (dalla radice del repository, con Qdrant e LM Studio raggiungibili e le variabili d'ambiente di .env):
#   python mcp_server/tests/verifica_retrieval.py                 # esito e tabella
#   python mcp_server/tests/verifica_retrieval.py --punteggi      # mostra punteggio e fascia del primo risultato
#   python mcp_server/tests/verifica_retrieval.py --soglia-hit 0.8
#   python mcp_server/tests/verifica_retrieval.py --k 10          # hit@10 invece dell'hit@5 dei casi
#
# Per controllare la soglia (0.5): eseguire con RAG_SCORE_THRESHOLD=0 e usare --punteggi.
import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cartella mcp_server/: contiene il pacchetto mcp_server

CASI_PREDEFINITI = Path(__file__).with_name("casi_retrieval.json")
QDRANT_IRRAGGIUNGIBILE = "http://127.0.0.1:9"

# Fasce di pertinenza sul punteggio coseno (scala 0-10 = punteggio x 10); sotto 0.5 è la soglia di scarto
FASCE = (
    (0.8, "molto pertinente"),
    (0.6, "utilizzabile"),
    (0.5, "documentazione in più"),
)
NON_PERTINENTE = "non pertinente"


def fascia(punteggio: float) -> str:
    for minimo, nome in FASCE:
        if punteggio >= minimo:
            return nome
    return NON_PERTINENTE


def conta_fasce(punteggi: list[float]) -> dict[str, int]:
    conteggio = {nome: 0 for _, nome in FASCE} | {NON_PERTINENTE: 0}
    for punteggio in punteggi:
        conteggio[fascia(punteggio)] += 1
    return conteggio


def valuta_caso(caso: dict[str, Any], risposta: dict[str, Any]) -> tuple[bool, str]:
    # (esito, motivo) di un caso: errore atteso oppure almeno una fonte attesa tra i risultati
    atteso = caso.get("errore_atteso")
    if atteso:
        return risposta.get("errore") == atteso, f"errore={risposta.get('errore')!r} (atteso {atteso!r})"
    if risposta.get("errore"):
        return False, f"errore inatteso: {risposta['errore']}"
    attese = {(a["localita"], a["sezione"]) for a in caso["attese"]}
    trovate = [(r["localita"], r["sezione"]) for r in risposta["risultati"]]
    for posizione, fonte in enumerate(trovate, start=1):
        if fonte in attese:
            return True, f"fonte attesa alla posizione {posizione}"
    return False, f"nessuna fonte attesa nei primi {caso.get('k', 5)}: {trovate}"


def riassumi(esiti: list[tuple[dict[str, Any], bool]]) -> dict[str, Any]:
    # hit rate sui casi con fonte attesa e stato dei casi con errore atteso
    con_fonte = [ok for caso, ok in esiti if not caso.get("errore_atteso")]
    con_errore = [ok for caso, ok in esiti if caso.get("errore_atteso")]
    return {
        "hit_rate": sum(con_fonte) / len(con_fonte) if con_fonte else 1.0,
        "n_con_fonte": len(con_fonte),
        "errori_ok": all(con_errore),
        "n_errori": len(con_errore),
    }


def accettato(riassunto: dict[str, Any], soglia_hit: float) -> bool:
    return riassunto["hit_rate"] >= soglia_hit and riassunto["errori_ok"]


def main(argv: list[str] | None = None) -> int:
    from mcp_server.ricerca_qdrant import crea_ricerca  # import locale: i test delle funzioni pure non lo richiedono

    parser = argparse.ArgumentParser(description="Verifica del retrieval su Qdrant")
    parser.add_argument("--casi", type=Path, default=CASI_PREDEFINITI)
    parser.add_argument("--soglia-hit", type=float, default=0.8)
    parser.add_argument("--punteggi", action="store_true")
    parser.add_argument("--k", type=int, default=None, help="usa questo k (1-10) invece di quello dei casi")
    args = parser.parse_args(argv)

    casi = json.loads(args.casi.read_text(encoding="utf-8"))
    ricerca = crea_ricerca()
    esiti: list[tuple[dict[str, Any], bool]] = []
    primi_con_fonte: list[float] = []
    for caso in casi:
        motore = crea_ricerca(qdrant_url=QDRANT_IRRAGGIUNGIBILE) if caso.get("qdrant_url_errato") else ricerca
        k = args.k or caso.get("k", 5)
        risposta = motore.cerca(
            caso["query"], caso.get("localita", ""), caso.get("sezione", ""), k,
            caso.get("versione"), caso.get("tipo_documento", ""),
        )
        ok, motivo = valuta_caso({**caso, "k": k}, risposta)
        esiti.append((caso, ok))
        primo = risposta["risultati"][0]["punteggio"] if risposta["risultati"] else None
        if primo is not None and not caso.get("errore_atteso"):
            primi_con_fonte.append(primo)
        extra = f" top1={primo} ({fascia(primo)})" if args.punteggi and primo is not None else ""
        print(f"{'OK  ' if ok else 'FAIL'} {caso['id']:<28} {motivo}{extra}")

    riassunto = riassumi(esiti)
    print(
        f"\nhit@k: {riassunto['hit_rate']:.0%} su {riassunto['n_con_fonte']} casi con fonte attesa | "
        f"errori attesi: {'tutti ok' if riassunto['errori_ok'] else 'ALCUNI FALLITI'} "
        f"({riassunto['n_errori']} casi)"
    )
    if args.punteggi:
        print("fasce del primo risultato (casi con fonte attesa): " + ", ".join(
            f"{nome} {n}" for nome, n in conta_fasce(primi_con_fonte).items()))
    return 0 if accettato(riassunto, args.soglia_hit) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

`mcp_server/tests/casi_retrieval.json`:

```json
[
  {
    "id": "aq-orari-basilica",
    "query": "Quali sono gli orari della Basilica di Aquileia?",
    "localita": "Aquileia",
    "attese": [
      {
        "localita": "Aquileia",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "aq-arrivare-treno",
    "query": "Come si arriva ad Aquileia in treno?",
    "localita": "Aquileia",
    "attese": [
      {
        "localita": "Aquileia",
        "sezione": "Come arrivare"
      }
    ]
  },
  {
    "id": "ci-cosa-vedere",
    "query": "Cosa vedere a Cividale del Friuli?",
    "localita": "Cividale del Friuli",
    "attese": [
      {
        "localita": "Cividale del Friuli",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "ci-mangiare-con-filtro",
    "query": "Dove si mangia a Cividale?",
    "localita": "Cividale",
    "sezione": "Dove mangiare",
    "attese": [
      {
        "localita": "Cividale del Friuli",
        "sezione": "Dove mangiare"
      }
    ]
  },
  {
    "id": "alias-da-vedere",
    "query": "Cosa c'è da vedere a Cividale?",
    "localita": "Cividale",
    "sezione": "Da vedere",
    "attese": [
      {
        "localita": "Cividale del Friuli",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "du-castelli-senza-filtro",
    "query": "Quali castelli si possono visitare a Duino?",
    "attese": [
      {
        "localita": "Duino-Aurisina",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "fuori-corpus-pizza",
    "query": "Come si prepara la pizza napoletana?",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "fuori-corpus-colosseo",
    "query": "Quanto costa il biglietto del Colosseo a Roma?",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "localita-non-coperta",
    "query": "Cosa vedere a Venezia?",
    "localita": "Venezia",
    "errore_atteso": "localita_non_coperta"
  },
  {
    "id": "sezione-sconosciuta",
    "query": "Cosa vedere ad Aquileia?",
    "localita": "Aquileia",
    "sezione": "Attrazioni",
    "errore_atteso": "argomento_non_valido"
  },
  {
    "id": "qdrant-non-raggiungibile",
    "query": "Cosa vedere ad Aquileia?",
    "qdrant_url_errato": true,
    "errore_atteso": "ricerca_non_disponibile"
  },
  {
    "id": "ts-spostarsi",
    "query": "Come ci si sposta a Trieste con i mezzi pubblici?",
    "localita": "Trieste",
    "attese": [
      {
        "localita": "Trieste",
        "sezione": "Come spostarsi"
      }
    ]
  },
  {
    "id": "ud-chiese",
    "query": "Quali chiese visitare a Udine?",
    "localita": "Udine",
    "attese": [
      {
        "localita": "Udine",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "go-architetture-religiose",
    "query": "Quali sono le architetture religiose di Gorizia?",
    "localita": "Gorizia",
    "attese": [
      {
        "localita": "Gorizia",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "sa-cosa-vedere",
    "query": "Cosa vedere a Sauris?",
    "localita": "Sauris",
    "attese": [
      {
        "localita": "Sauris",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "ge-arrivare-auto",
    "query": "Come arrivare a Gemona del Friuli in auto?",
    "localita": "Gemona del Friuli",
    "attese": [
      {
        "localita": "Gemona del Friuli",
        "sezione": "Come arrivare"
      }
    ]
  },
  {
    "id": "mu-storia",
    "query": "Qual è la storia di Muggia?",
    "localita": "Muggia",
    "attese": [
      {
        "localita": "Muggia",
        "sezione": "Da sapere"
      }
    ]
  },
  {
    "id": "pa-cosa-vedere",
    "query": "Cosa visitare a Palmanova?",
    "localita": "Palmanova",
    "attese": [
      {
        "localita": "Palmanova",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "ve-cosa-vedere",
    "query": "Cosa vedere a Venzone?",
    "localita": "Venzone",
    "attese": [
      {
        "localita": "Venzone",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "li-dormire",
    "query": "Dove dormire a Lignano Sabbiadoro?",
    "localita": "Lignano Sabbiadoro",
    "attese": [
      {
        "localita": "Lignano Sabbiadoro",
        "sezione": "Dove alloggiare"
      }
    ]
  },
  {
    "id": "li-eventi-con-filtro",
    "query": "Quali eventi e feste ci sono a Lignano?",
    "localita": "Lignano",
    "sezione": "Eventi e feste",
    "attese": [
      {
        "localita": "Lignano Sabbiadoro",
        "sezione": "Eventi e feste"
      }
    ]
  },
  {
    "id": "fuori-corpus-francia",
    "query": "Qual è la capitale della Francia?",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "duino-mangiare-sezione-vuota",
    "query": "Dove si mangia a Duino?",
    "localita": "Duino",
    "sezione": "Dove mangiare",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "sacile-alloggiare-sezione-vuota",
    "query": "Dove dormire a Sacile?",
    "localita": "Sacile",
    "sezione": "Dove alloggiare",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "tipo-documento-valido",
    "query": "Cosa vedere a Sauris?",
    "localita": "Sauris",
    "tipo_documento": "guida_turistica",
    "attese": [
      {
        "localita": "Sauris",
        "sezione": "Cosa vedere"
      }
    ]
  },
  {
    "id": "tipo-documento-sconosciuto",
    "query": "Cosa vedere a Sauris?",
    "tipo_documento": "articolo",
    "errore_atteso": "argomento_non_valido"
  },
  {
    "id": "versione-inesistente",
    "query": "Cosa vedere a Sauris?",
    "localita": "Sauris",
    "versione": 1,
    "errore_atteso": "nessun_risultato"
  }
]
```

- [ ] **Step 4: Esegui i test e verifica che passino**

```powershell
& $py -m pytest mcp_server\tests\test_ricerca_qdrant.py mcp_server\tests\test_verifica_retrieval.py -q
```

Atteso: `27 passed, 2 skipped` (19 + 8, più i due test di coerenza saltati senza `ingestion/`).

- [ ] **Step 5: Controlla le fonti attese contro i chunk reali**

Per ciascun caso con `attese` verifica che esista almeno un chunk con quella coppia (il dump è in `$rag\data\processed\chunks.jsonl`, scritto nel Task 8):

```powershell
Select-String -Path "$rag\data\processed\chunks.jsonl" -Pattern '"localita": "Aquileia".*"section": "Cosa vedere"' | Measure-Object | Select-Object Count
```

Ripeti per: `aq-arrivare-treno` (Aquileia / Come arrivare), `ci-cosa-vedere`, `ci-mangiare-con-filtro` e `alias-da-vedere` (Cividale del Friuli / Cosa vedere e Dove mangiare), `du-castelli-senza-filtro` (Duino-Aurisina / Cosa vedere). Atteso: `Count` ≥ 1 per ognuna. Se una coppia non esiste, correggi il caso (sezione realmente presente) o eliminalo: **non** inventare una fonte attesa.

- [ ] **Step 6: Esegui la verifica con soglia 0 per ottenere i punteggi**

```powershell
$env:QDRANT_URL = "http://localhost:6333"
$env:EMBEDDING_BASE_URL = "http://localhost:1234/v1"
$env:RAG_SCORE_THRESHOLD = "0"
& $py mcp_server\tests\verifica_retrieval.py --punteggi
```

Atteso: i casi con fonte attesa `OK`; `localita-non-coperta`, `sezione-sconosciuta` e `qdrant-non-raggiungibile` `OK`; i due `fuori-corpus-*` **`FAIL`** (con soglia 0 restituiscono comunque risultati: la soglia 0,5 serve a scartarli). Per ogni caso l'output mostra punteggio e fascia del primo risultato, e in fondo il riepilogo per fascia. Se **un caso con fonte attesa** fallisce, non toccare la soglia: annota query, punteggi e fonti trovate, e passa al gate sul modello del Task 11. Questo è anche il primo contatto con un Qdrant reale: se fallisce **ogni** caso con `ricerca_non_disponibile`, controlla il log su stderr (la forma della richiesta `POST /collections/{nome}/points/search` è documentata a memoria) e correggi `_cerca_punti` con un test che riproduca la risposta reale.

- [ ] **Step 7: Verifica la soglia `RAG_SCORE_THRESHOLD=0.5`**

La soglia è stata fissata dall'utente: sotto 0,5 (5 su 10) un passaggio è non pertinente. Le fasce, sul punteggio coseno, sono: da 0,8 **molto pertinente**, da 0,6 **utilizzabile**, da 0,5 **documentazione in più**. Dall'output dello Step 6 prendi `top1` dei due casi `fuori-corpus-*` (il più alto: `A`) e il `top1` minimo tra i casi con fonte attesa (`B`).
- Se `A < 0,5 ≤ B`: la soglia separa le due classi. Tienila.
- Altrimenti **non cambiarla da solo**: riporta all'utente `A`, `B` e il riepilogo per fascia (ultima riga dell'output). Una soglia diversa o fasce ritarate sono una sua decisione, perché i punteggi coseno non hanno la stessa scala in modelli diversi. Poi passa al gate del Task 11.

```powershell
$env:RAG_SCORE_THRESHOLD = "0.5"
& $py mcp_server\tests\verifica_retrieval.py --punteggi
$LASTEXITCODE
```

Atteso: tutti i casi `OK` e `$LASTEXITCODE` = 0. Il valore 0.5 è già in `$rag\.env.example`. Riporta nel rapporto la distribuzione per fascia dei primi risultati.

- [ ] **Step 7b: Criterio di uso corretto degli strumenti**

Il criterio con cui si giudica se un caso ha usato bene gli strumenti si applica al ritorno di `rispondi()` (`tool_calls`, `sources`, `error`) ed è una funzione pura (`ok`, `ko` o `da_verificare`). Prima il test:

`mcp_server/tests/test_verifica_uso_strumento.py`:

```python
# Test del criterio di uso corretto degli strumenti (funzione pura: nessuna rete, nessun modello).
from tests.verifica_uso_strumento import ATTESI, valuta_uso

FONTE = {"documento": "Aquileia", "sezione": "Cosa vedere", "url": "https://it.wikivoyage.org/wiki/Aquileia#Cosa_vedere"}


def _voce(nome="cerca_luoghi", esito="ok", **extra):
    return {"nome": nome, "argomenti": {"query": "q"}, "esito": esito, "durata_ms": 10, **extra}


def _risposta(*voci, fonti=(), errore=None):
    return {"content": "testo", "sources": list(fonti), "tool_calls": list(voci), "error": errore}


def test_documenti_ok_con_ricerca_riuscita_e_fonti():
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE]), "documenti")
    assert esito == "ok", motivo


def test_documenti_ko_senza_fonti():
    esito, motivo = valuta_uso(_risposta(_voce()), "documenti")
    assert esito == "ko" and "fonti" in motivo


def test_documenti_ko_senza_chiamata_a_cerca_luoghi():
    esito, motivo = valuta_uso(_risposta(fonti=[FONTE]), "documenti")
    assert esito == "ko" and "cerca_luoghi" in motivo


def test_documenti_ko_se_l_ultima_ricerca_ha_argomenti_non_validi():
    risposta = _risposta(_voce(), _voce(esito="argomento_non_valido"), fonti=[FONTE])
    esito, motivo = valuta_uso(risposta, "documenti")
    assert esito == "ko" and "argomento_non_valido" in motivo


def test_documenti_ok_se_il_modello_si_corregge_dopo_un_errore_di_argomenti():
    risposta = _risposta(_voce(esito="argomento_non_valido"), _voce(), fonti=[FONTE])
    assert valuta_uso(risposta, "documenti")[0] == "ok"


def test_documenti_ko_se_il_dettaglio_contraddice_l_esito():
    # esito ok ma 0 passaggi: la traccia della chiamata è incoerente
    risposta = _risposta(_voce(dettaglio={"n_risultati": 0}), fonti=[FONTE])
    esito, motivo = valuta_uso(risposta, "documenti")
    assert esito == "ko" and "n_risultati" in motivo


def test_assenza_ok_con_nessun_risultato_e_senza_fonti():
    esito, _ = valuta_uso(_risposta(_voce(esito="nessun_risultato")), "assenza")
    assert esito == "ok"


def test_assenza_da_verificare_se_la_ricerca_ha_restituito_passaggi():
    # fuori corpus la ricerca restituisce comunque il passaggio meno lontano: l'assenza si legge nella risposta
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE]), "assenza")
    assert esito == "da_verificare" and "a mano" in motivo


def test_errore_di_uno_strumento_gestito_dall_agente():
    esito, _ = valuta_uso(_risposta(_voce(esito="ricerca_non_disponibile")), "errore")
    assert esito == "ok"
    esito, motivo = valuta_uso(_risposta(_voce()), "errore")
    assert esito == "ko" and "errore" in motivo


def test_servizio_esterno_con_lo_strumento_atteso():
    risposta = _risposta(_voce("meteo"))
    assert valuta_uso(risposta, "servizio", strumento="meteo")[0] == "ok"
    assert valuta_uso(risposta, "servizio", strumento="distanza")[0] == "ko"


def test_nessuno_strumento_per_richieste_estranee_o_ambigue():
    assert valuta_uso(_risposta(), "nessuno")[0] == "ok"
    esito, motivo = valuta_uso(_risposta(_voce()), "nessuno")
    assert esito == "ko" and "nessuno strumento" in motivo


def test_errore_dell_agente_e_sempre_ko():
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE], errore="LM Studio non risponde"), "documenti")
    assert esito == "ko" and "error" in motivo


def test_voce_malformata_e_ko_in_ogni_caso():
    esito, motivo = valuta_uso(_risposta({"nome": "cerca_luoghi", "esito": "ok"}, fonti=[FONTE]), "documenti")
    assert esito == "ko" and "argomenti" in motivo


def test_gli_attesi_ammessi():
    assert set(ATTESI) == {"documenti", "assenza", "servizio", "errore", "nessuno"}
    esito, motivo = valuta_uso(_risposta(), "boh")
    assert esito == "ko" and "atteso" in motivo
```

```powershell
& $py -m pytest mcp_server\tests\test_verifica_uso_strumento.py -v
```

Atteso: errore di raccolta (`ModuleNotFoundError: tests.verifica_uso_strumento`). Poi il modulo, con il criterio scritto nel commento in testa:

`mcp_server/tests/verifica_uso_strumento.py`:

```python
# Criterio di uso corretto degli strumenti, applicato al ritorno di rispondi() dell'agente:
#   {"content", "sources", "tool_calls": [{"nome", "argomenti", "esito", "durata_ms", ...}], "error", ...}
#
# Esito: "ok" (criterio soddisfatto), "ko" (non soddisfatto), "da_verificare" (la parte automatica è soddisfatta,
# ma l'ultima parola spetta alla lettura della risposta). Lo stesso criterio è scritto in docs/valutazione.md.
#
#   atteso "documenti": ultima chiamata a cerca_luoghi con esito "ok" (quindi argomenti validi), almeno una fonte,
#                       e se la voce porta il dettaglio, n_risultati >= 1.
#   atteso "assenza":   ultima chiamata a cerca_luoghi con esito "nessun_risultato" e nessuna fonte. Se la ricerca
#                       restituisce comunque passaggi (succede per domande fuori corpus: i punteggi non separano)
#                       l'esito è "da_verificare": la dichiarazione di assenza si legge nella risposta.
#   atteso "servizio":  almeno una chiamata riuscita allo strumento indicato (es. meteo, distanza).
#   atteso "errore":    almeno una chiamata con esito diverso da "ok", e l'agente ha risposto senza error.
#   atteso "nessuno":   nessuno strumento chiamato (richieste estranee all'ambito o ambigue).
# Sempre: error dell'agente assente e ogni voce di tool_calls con nome, argomenti, esito e durata_ms.
from typing import Any

ATTESI = ("documenti", "assenza", "servizio", "errore", "nessuno")
CHIAVI_VOCE = ("nome", "argomenti", "esito", "durata_ms")
STRUMENTO_RICERCA = "cerca_luoghi"


def _ultima(voci: list[dict[str, Any]], nome: str) -> dict[str, Any] | None:
    return next((v for v in reversed(voci) if v["nome"] == nome), None)


def valuta_uso(risposta: dict[str, Any], atteso: str, strumento: str = STRUMENTO_RICERCA) -> tuple[str, str]:
    # (esito, motivo) dell'uso degli strumenti in una risposta dell'agente
    if atteso not in ATTESI:
        return "ko", f"atteso sconosciuto: {atteso!r} (ammessi: {', '.join(ATTESI)})"
    if risposta.get("error"):
        return "ko", f"error dell'agente: {risposta['error']}"
    voci = risposta.get("tool_calls") or []
    for i, voce in enumerate(voci):
        mancanti = [c for c in CHIAVI_VOCE if c not in voce]
        if mancanti:
            return "ko", f"voce {i} di tool_calls senza {', '.join(mancanti)}"
    fonti = risposta.get("sources") or []

    if atteso == "nessuno":
        if voci:
            return "ko", f"attesi nessuno strumento, chiamati: {', '.join(v['nome'] for v in voci)}"
        return "ok", "nessuno strumento chiamato"

    if atteso == "servizio":
        if any(v["nome"] == strumento and v["esito"] == "ok" for v in voci):
            return "ok", f"{strumento} chiamato con esito ok"
        return "ko", f"nessuna chiamata riuscita a {strumento}"

    if atteso == "errore":
        errori = [v["esito"] for v in voci if v["esito"] != "ok"]
        if errori:
            return "ok", f"errore dello strumento gestito dall'agente: {', '.join(errori)}"
        return "ko", "nessuna chiamata con errore: atteso un errore dello strumento"

    ultima = _ultima(voci, STRUMENTO_RICERCA)
    if ultima is None:
        return "ko", f"nessuna chiamata a {STRUMENTO_RICERCA}"

    if atteso == "assenza":
        if ultima["esito"] == "nessun_risultato":
            if fonti:
                return "ko", "esito nessun_risultato ma la risposta ha fonti: incoerente"
            return "ok", "nessun_risultato e nessuna fonte"
        if ultima["esito"] == "ok":
            return "da_verificare", "la ricerca ha restituito passaggi: leggere a mano che la risposta dichiari l'assenza"
        return "ko", f"ultima chiamata a {STRUMENTO_RICERCA} con esito {ultima['esito']}"

    # atteso == "documenti"
    if ultima["esito"] != "ok":
        return "ko", f"ultima chiamata a {STRUMENTO_RICERCA} con esito {ultima['esito']}"
    dettaglio = ultima.get("dettaglio")
    if isinstance(dettaglio, dict) and dettaglio.get("n_risultati") == 0:
        return "ko", "esito ok ma n_risultati = 0: la traccia della chiamata è incoerente"
    if not fonti:
        return "ko", "sources vuoto: la risposta non ha fonti"
    return "ok", f"{STRUMENTO_RICERCA} ok con {len(fonti)} fonti"
```

```powershell
& $py -m pytest mcp_server\tests\test_verifica_uso_strumento.py -v
```

Atteso: `14 passed`. Lo stesso criterio è in `docs/valutazione.md` (sezione "Criterio di uso corretto degli strumenti"): le due descrizioni devono coincidere.

- [ ] **Step 8: Commit (solo se autorizzato)**

```powershell
Set-Location $ric
git add mcp_server/tests/verifica_retrieval.py mcp_server/tests/casi_retrieval.json mcp_server/tests/test_verifica_retrieval.py mcp_server/tests/verifica_uso_strumento.py mcp_server/tests/test_verifica_uso_strumento.py
git commit -m "test(mcp_server): verifica del retrieval con casi di prova, fasce di pertinenza ed errori attesi" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Se al passo precedente la soglia è cambiata per decisione dell'utente, committa anche `$rag\.env.example` con un messaggio proprio.

---

### Task 11: Scala a 20 località, taratura e gate sul modello di embedding

**Fase 3 · G5–G6.**

**Files:**
- Modify (in `$ric`): `mcp_server/tests/casi_retrieval.json` (da 11 a 22 casi)
- Modify (solo se serve): `$rag\ingestion\ingestion\chunking.py` (`SEZIONI_ATTESE`), `$ric\mcp_server\mcp_server\ricerca_qdrant.py` (`SEZIONI`), `$rag\ingestion\ingestion\localita.py`, `$rag\.env.example`

**Interfaces:**
- Consumes: ingestione completa; `verifica_retrieval.py` (Task 10).
- Produces: indice completo di 20 località; 22 casi di prova; l'elenco delle sezioni congelato; decisione documentata sul modello di embedding.

- [ ] **Step 1: Indicizza tutte le 20 località**

```powershell
Set-Location $rag
$env:PYTHONPATH = "ingestion"
$env:DATA_DIR = ".\data"
& $py -m ingestion
$LASTEXITCODE
```

Con le variabili `WIKI_USER_AGENT`, `EMBEDDING_BASE_URL` e `QDRANT_URL` ancora impostate come nel Task 8. Atteso: 20 righe di report; ultima riga `Indicizzati N chunk ...` con N intorno a 300 (misurati 300 sulle 20 pagine con le regole definitive); `$LASTEXITCODE` = 0. Durata ~2 minuti per la pausa di 5 s (le 3 pagine già in cache non si riscaricano).

- [ ] **Step 2: Congela l'elenco delle sezioni**

Controlla l'output dello Step 1: **nessuna riga `ATTENZIONE`**. Se compare, elenca le sezioni nuove; per ciascuna decidi se è informativa. Se sì, aggiungila a `SEZIONI_ATTESE` (`$rag\ingestion\ingestion\chunking.py`) **e** a `SEZIONI` (`$ric\mcp_server\mcp_server\ricerca_qdrant.py`), aggiorna "15" nei test (`len(SEZIONI) == 15` in `test_ricerca_qdrant.py`, `len(SEZIONI_ATTESE) == 15` in `test_chunking.py`) e nella spec §3.1, poi esegui le due suite. Se non è informativa, aggiungila a `SEZIONI_SCARTATE`.

- [ ] **Step 3: Controlla la pagina di Grado**

Nel report cerca la riga `Grado`. Atteso: `chunk` > 0. Se `Grado (Italia)` è mancante o vuota, l'ingestione termina con exit code 1: cerca il titolo corretto su it.wikivoyage e correggi `localita.py` (con test).

- [ ] **Step 4: Aggiungi 11 casi di prova**

In `$ric\mcp_server\tests\casi_retrieval.json` aggiungi una virgola dopo l'ultimo oggetto e incolla, prima della `]` finale, questi oggetti:

```json
  {
    "id": "ts-spostarsi",
    "query": "Come ci si sposta a Trieste con i mezzi pubblici?",
    "localita": "Trieste",
    "attese": [{ "localita": "Trieste", "sezione": "Come spostarsi" }]
  },
  {
    "id": "ud-chiese",
    "query": "Quali chiese visitare a Udine?",
    "localita": "Udine",
    "attese": [{ "localita": "Udine", "sezione": "Cosa vedere" }]
  },
  {
    "id": "go-architetture-religiose",
    "query": "Quali sono le architetture religiose di Gorizia?",
    "localita": "Gorizia",
    "attese": [{ "localita": "Gorizia", "sezione": "Cosa vedere" }]
  },
  {
    "id": "sa-cosa-vedere",
    "query": "Cosa vedere a Sauris?",
    "localita": "Sauris",
    "attese": [{ "localita": "Sauris", "sezione": "Cosa vedere" }]
  },
  {
    "id": "ge-arrivare-auto",
    "query": "Come arrivare a Gemona del Friuli in auto?",
    "localita": "Gemona del Friuli",
    "attese": [{ "localita": "Gemona del Friuli", "sezione": "Come arrivare" }]
  },
  {
    "id": "mu-storia",
    "query": "Qual è la storia di Muggia?",
    "localita": "Muggia",
    "attese": [{ "localita": "Muggia", "sezione": "Da sapere" }]
  },
  {
    "id": "pa-cosa-vedere",
    "query": "Cosa visitare a Palmanova?",
    "localita": "Palmanova",
    "attese": [{ "localita": "Palmanova", "sezione": "Cosa vedere" }]
  },
  {
    "id": "ve-cosa-vedere",
    "query": "Cosa vedere a Venzone?",
    "localita": "Venzone",
    "attese": [{ "localita": "Venzone", "sezione": "Cosa vedere" }]
  },
  {
    "id": "li-dormire",
    "query": "Dove dormire a Lignano Sabbiadoro?",
    "localita": "Lignano Sabbiadoro",
    "attese": [{ "localita": "Lignano Sabbiadoro", "sezione": "Dove alloggiare" }]
  },
  {
    "id": "li-eventi-con-filtro",
    "query": "Quali eventi e feste ci sono a Lignano?",
    "localita": "Lignano",
    "sezione": "Eventi e feste",
    "attese": [{ "localita": "Lignano Sabbiadoro", "sezione": "Eventi e feste" }]
  },
  {
    "id": "fuori-corpus-francia",
    "query": "Qual è la capitale della Francia?",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "duino-mangiare-sezione-vuota",
    "query": "Dove si mangia a Duino?",
    "localita": "Duino",
    "sezione": "Dove mangiare",
    "errore_atteso": "nessun_risultato"
  },
  {
    "id": "sacile-alloggiare-sezione-vuota",
    "query": "Dove dormire a Sacile?",
    "localita": "Sacile",
    "sezione": "Dove alloggiare",
    "errore_atteso": "nessun_risultato"
  }
```

Prima di usarli verifica ogni fonte attesa sui chunk reali, come nel Task 10 Step 5. In particolare `pa-cosa-vedere` (Palmanova) e `mu-storia` (Muggia, sezione `Da sapere`) sono ipotesi da confermare: se la coppia non esiste, correggi la sezione attesa in base al chunk che contiene la risposta.

```powershell
Set-Location $ric
& $py -m pytest mcp_server\tests\test_verifica_retrieval.py -v
```

Atteso: `8 passed` (il test di formato valida il JSON esteso: 22 casi, ID unici, codici di errore ammessi).

- [ ] **Step 5: Esegui la verifica completa**

```powershell
$env:QDRANT_URL = "http://localhost:6333"
$env:EMBEDDING_BASE_URL = "http://localhost:1234/v1"
$env:RAG_SCORE_THRESHOLD = "0"
& $py mcp_server\tests\verifica_retrieval.py --punteggi
```

Verifica la soglia 0,5 come nel Task 10 Step 7, ora su 22 casi (3 fuori corpus), con `$env:RAG_SCORE_THRESHOLD = "0.5"`, e rilancia senza `--punteggi`:

```powershell
& $py mcp_server\tests\verifica_retrieval.py
$LASTEXITCODE
```

- [ ] **Step 6: Confronto delle granularità (sempre eseguito)**

Il chunking è parametrico: la granularità si cambia con `CHUNK_MAX_CHARS` (600 = voci piccole, 1200, 2000 = voci raggruppate). Indicizza tre collezioni separate e confronta l'hit@5 sugli stessi 22 casi:

```powershell
foreach ($max in 600, 1200, 2000) {
    $env:CHUNK_MAX_CHARS = "$max"
    $env:QDRANT_COLLECTION = "wikivoyage_fvg_m$max"
    Set-Location $rag
    & $py -m ingestion
    Set-Location $ric
    $env:RAG_SCORE_THRESHOLD = "0"
    "--- CHUNK_MAX_CHARS=$max ---"
    & $py mcp_server\tests\verifica_retrieval.py | Select-Object -Last 2
}
Remove-Item Env:CHUNK_MAX_CHARS, Env:QDRANT_COLLECTION
```

Con la soglia a 0 i casi `fuori-corpus-*` falliscono sempre: confronta solo la riga `hit@k` (percentuale sui casi con fonte attesa). Regola di scelta: vince il valore con l'hit@5 più alto; a parità entro un caso si sceglie quello con meno chunk (`CHUNK_MAX_CHARS` più alto), perché è il più semplice. Se il migliore resta sotto l'80%, passa allo Step 7. Annota nel rapporto i tre hit@5 e il valore scelto; per i casi falliti guarda se la sezione o la località trovata è sbagliata (problema di ricerca o di modello) oppure se è quella giusta ma con un chunk sbagliato (problema di granularità). Poi ricrea la collezione definitiva `wikivoyage_fvg` con il valore scelto (Step 1) e verifica la soglia 0,5 come nel Task 10 Step 7.

- [ ] **Step 7: Gate sul modello di embedding**

- **Se `$LASTEXITCODE` = 0** (hit@5 ≥ 80% e tutti gli errori attesi ok): il modello nomic resta. Registra nel rapporto l'hit@5 ottenuto. Fine del gate.
- **Se ≠ 0**, procedi per ordine di costo:
  1. Leggi i casi `FAIL`. Se il problema sono chunk troppo grandi o troppo piccoli, prova `$env:CHUNK_MAX_CHARS = "1200"` (poi `1000`), rilancia l'ingestione (Step 1) e la verifica. Cambia un parametro per volta e annota i risultati.
  2. Se non basta, confronto con un modello multilingue. **Non verificato**: quali modelli multilingue siano disponibili in LM Studio sul tuo hardware. Chiedi all'utente quale caricare. Leggi dalla model card del modello scelto i prefissi di task (per esempio `query:` e `passage:` per i modelli E5; nessun prefisso per altri) e imposta `$env:EMBEDDING_MODEL`, `$env:EMBEDDING_DOC_PREFIX` ed `$env:EMBEDDING_QUERY_PREFIX` di conseguenza (vuoti se il modello non ne usa). Indicizza in una collezione separata con `$env:QDRANT_COLLECTION = "wikivoyage_fvg_ml"`, verifica se la soglia 0,5 vale ancora per quel modello (la scala dei punteggi può essere diversa: in caso contrario riporta i numeri all'utente) e confronta l'hit@5 con quello di nomic.
  3. Adotta il modello con l'hit@5 migliore. Se è il multilingue, aggiorna `$rag\.env.example` (`EMBEDDING_MODEL` e prefissi) **e informa i colleghi**: tocca anche il `.env` condiviso.
  4. **Ricerca avanzata, solo se serve** (decisione dell'utente del 2026-12-01: né rank fusion né reranking nel piano base). Misura anche l'hit@10: `& $py mcp_server\tests\verifica_retrieval.py --k 10`. Se l'hit@5 resta sotto l'80% ma l'hit@10 lo raggiunge, il problema è l'**ordine** dei risultati: si valuta un *reranking* (un secondo modello rilegge i primi 10 e li riordina). Se anche l'hit@10 è sotto l'80%, il problema è il **recupero**: si valuta la *ricerca ibrida* con *rank fusion* (embedding più BM25 in Python puro su ~300 chunk, fusione RRF, nessuna dipendenza nuova; la fusione nativa di Qdrant non è verificata). **Non implementare**: riporta all'utente i numeri (hit@5, hit@10, casi falliti per tipo) e proponi un task con stima e rischio.
- Registra nel rapporto di valutazione il modello scelto, l'hit@5 e i parametri finali.

- [ ] **Step 8: Aggiorna `.env.example` con i valori finali**

In `$rag\.env.example` imposta, solo se sono cambiati, `RAG_SCORE_THRESHOLD`, `CHUNK_MAX_CHARS`, `CHUNK_MERGE_CHARS`, `EMBEDDING_MODEL` e i prefissi.

- [ ] **Step 9: Commit (solo se autorizzato)**

```powershell
Set-Location $ric
git add mcp_server/tests/casi_retrieval.json
git add mcp_server/mcp_server/ricerca_qdrant.py mcp_server/tests/test_ricerca_qdrant.py   # solo se SEZIONI è cambiata
git commit -m "test(mcp_server): 22 casi di prova su tutte le località" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
Set-Location $rag
git add .env.example
git add ingestion/ingestion/chunking.py ingestion/ingestion/localita.py ingestion/tests   # solo i file effettivamente modificati
git commit -m "feat(rag): corpus completo di 20 località e parametri tarati" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Sotto-task del piano filtri (aggiunti il 2026-12-11, da eseguire prima del Task 12, in ordine)

Decisioni: soglia di accettazione 0,74 solo con sezione indicata (opzione C); piano filtri variante A (filtri località → sezione,
sottosezione solo informativa); catalogo ricavato da Qdrant (opzione A). Tutto in `$ric` (`rag-ricerca`), TDD.

- **12a — Catalogo.** `ricerca_qdrant.py`: località → sezioni con almeno un punto, letto da Qdrant (`points/scroll`, solo
  payload `localita` e `section`) al primo uso e tenuto in memoria dall'istanza; sezioni nell'ordine di `SEZIONI`.
- **12b — Affinamento e soglia.** `cerca` aggiunge `affinamento: {necessario, sezioni_disponibili, filtri_proposti}`:
  senza sezione → sempre necessario; con sezione → accettato se `punteggio_massimo` ≥ `RAG_SOGLIA_ACCETTAZIONE` (0.74),
  altrimenti necessario; sezione assente per la località → `nessun_risultato` con le sezioni valide del catalogo.
  Variante 1: solo sezione senza località → `motivo: senza_localita`. (Strada 2, nome della località aggiunto alla query,
  applicata e poi **tolta** il 2026-12-11: nella prova di tenuta portava le estranee accettate nel caso peggiore da 4 a 11 su 19.)
- **12c — Descrizione dello strumento (`server_3`).** Riscrivere la Modifica 3 del Task 12: niente giudizio di pertinenza
  all'agente; regole: con `affinamento.necessario` scegli una sezione da `sezioni_disponibili` e ripeti **una volta**,
  poi dichiara cosa non hai trovato e proponi `filtri_proposti`; la scelta dell'utente vince. Strada 1: `query` = la
  domanda completa dell'utente, con il nome della località.
- **12d — Task 12 originale**, con `CAMPI_DETTAGLIO` esteso ad `affinamento_necessario`.

### Task 12: Collegamento isolato a `server.py` (commit per il collega)

**Fase 4 · G7.** Questo è l'**unico** task che modifica file del collega, e solo in un commit separato che lui rivede e applica (decisione presa con l'utente).

**Files (in `$ric`):**
- Modify: `mcp_server/mcp_server/server.py` (import, corpo di `_ricerca_vera`, descrizione di `cerca_luoghi`, riga di log con `chiamata_id`)
- Modify: `mcp_server/tests/test_server.py` (`test_ricerca_vera_assente` sostituito da tre test)
- Modify: `mcp_server/README.md` (variabili, nota su `RICERCA_FINTA`, sezioni valide, `k`, formato del record, log)
- Modify: `backend/app/agent/uscita.py`, `backend/app/agent/graph.py` (`tool_calls` con `id`, `eseguita_il`, `dettaglio`), `backend/app/agent/README.md`
- Modify: `backend/tests/agent/test_uscita.py`, `backend/tests/agent/test_graph_ciclo.py`

**Interfaces:**
- Consumes: `ricerca_qdrant.cerca(query, localita, sezione, k)` (Task 9); `_ricerca_vera(query: str, localita: str, sezione: str, k: int) -> dict` (già in `server.py`).
- Produces: `cerca_luoghi` che con `RICERCA_FINTA=0` usa la ricerca su Qdrant; tre commit ordinati su `rag-ricerca` (ricerca, verifica, collegamento) consegnabili al collega.

- [ ] **Step 1: Installa le dipendenze del server del collega (richiede il consenso dell'utente)**

```powershell
Set-Location $ric
& $py -m pip install -r mcp_server\requirements.txt pytest==9.1.1
```

Atteso: installazione di `fastmcp==3.4.11`, `httpx==0.28.1`, `tzdata==2026.6` e `pytest==9.1.1`. Se pip segnala conflitti con le versioni già nel venv (per esempio `httpx`), non forzare: crea un venv dedicato a `$ric` con `py -3.12 -m venv "$ric\venv"` e usa quello per questo task.

- [ ] **Step 2: Esegui la suite del collega prima di toccare qualcosa**

```powershell
& $py -m pytest mcp_server\tests -q
```

Atteso: tutti i test passano (il collega dichiara il pacchetto "pronto e testato"; i test non usano la rete). Se uno fallisce **prima** delle tue modifiche, fermati e riportalo: non è un problema del collegamento e non va corretto qui.

- [ ] **Step 3: Applica le quattro modifiche a `server.py`**

Con lo strumento di modifica, in `mcp_server/mcp_server/server.py` (ogni testo "prima" compare **una sola volta**).

Modifica 1, gli import. Sostituisci:

```python
from mcp_server import ricerca as _ricerca
from mcp_server.contatore import Contatore
from mcp_server.errori import RICERCA_NON_DISPONIBILE
```

con:

```python
from mcp_server import ricerca as _ricerca
from mcp_server import ricerca_qdrant as _ricerca_qdrant
from mcp_server.contatore import Contatore
```

Modifica 2, la funzione. Sostituisci:

```python
def _ricerca_vera(query: str, localita: str, sezione: str, k: int) -> dict:
    # Punto d'aggancio per la ricerca su Qdrant di Marco: finché manca, la ricerca non è disponibile
    return {"risultati": [], "errore": RICERCA_NON_DISPONIBILE,
            "messaggio": "La ricerca nei documenti non è disponibile in questo momento."}
```

con:

```python
def _ricerca_vera(query: str, localita: str, sezione: str, k: int) -> dict:
    # Ricerca su Qdrant (ricerca_qdrant.py): stessa firma della ricerca finta, mai eccezioni
    return _ricerca_qdrant.cerca(query, localita, sezione, k)
```

Modifica 3, la descrizione dello strumento: è il testo che legge il modello (quando usare lo strumento, come citare, cosa significa una lista vuota); la firma non cambia. Testo riscritto il 2026-12-11 per il piano filtri (sotto-task 12c, approvato dall'utente). Sostituisci:

```python
    """Cerca nelle guide Wikivoyage delle località del Friuli Venezia Giulia (cosa vedere, dove mangiare, ecc.).
    localita: filtro facoltativo (es. "Cividale del Friuli"); sezione: filtro facoltativo (es. "Da vedere", "Dove mangiare"); k: 1–10 passaggi.
    Ogni passaggio ha testo, localita, sezione, url e punteggio: cita sempre località, sezione e url usati.
    Se `errore` non è null, riferisci il `messaggio` all'utente. Riformula il risultato in italiano semplice."""
```

con:

```python
    """Cerca nelle guide Wikivoyage delle 20 località del Friuli Venezia Giulia (cosa vedere, dove mangiare, come arrivare, ecc.).
    Usalo per ogni domanda su luoghi, servizi e informazioni turistiche di queste località; per meteo e distanze ci sono gli altri strumenti.
    query: obbligatoria, la domanda completa dell'utente con il nome della località (es. "Come si arriva ad Aquileia in treno?"), non parole chiave.
    localita: filtro (es. "Cividale del Friuli"); sezione: filtro (es. "Cosa vedere", "Dove mangiare", "Come arrivare"); vuoti = nessun filtro.
    Passa località e sezione quando le conosci: solo con entrambe il risultato può essere accettato.
    k: passaggi da 1 a 10; oltre 10 viene ridotto a 10 e la riduzione è scritta nel `messaggio`.
    Ogni passaggio ha testo, localita, titolo, sezione, sottosezione, url, versione, indice_chunk e punteggio (0-1: somiglianza, non garanzia).
    Se `affinamento.necessario` è false (o `affinamento` manca): rispondi usando solo i passaggi e cita località, sezione e url di quelli che usi.
    Orari, giorni di apertura o chiusura, gratuità e prezzi: riportali copiando tra «» la frase esatta del passaggio.
    Se `affinamento.necessario` è true: scegli da `filtri_proposti` la località e la sezione più adatte alla domanda e ripeti la ricerca UNA sola volta.
    Se dopo quel tentativo `necessario` è ancora true, oppure `errore` è "nessun_risultato": di' all'utente cosa non hai trovato, non inventare,
    e proponigli le scelte di `filtri_proposti` (località, poi sezione) perché scelga lui.
    Se l'utente ha scelto una località o una sezione, usa esattamente quella: vince sulla tua.
    Se `errore` non è null, riferisci il `messaggio` all'utente. Riformula il risultato in italiano semplice."""
```

Modifica 4, la riga di log: riporta il `chiamata_id` del risultato (lo fornisce solo `cerca_luoghi`; `meteo` e `distanza` non cambiano). Sostituisci:

```python
    inizio = time.monotonic()
    esito = "eccezione"
    try:
        risultato = esegui()
        esito = risultato.get("errore") or "ok"
        return risultato
    finally:
        durata = (time.monotonic() - inizio) * 1000
        print(f"strumento={strumento} argomenti={argomenti} esito={esito} durata_ms={durata:.0f}",
              file=sys.stderr, flush=True)
```

con:

```python
    inizio = time.monotonic()
    esito = "eccezione"
    chiamata = ""  # id della chiamata (solo cerca_luoghi lo fornisce): lega la riga di log al risultato
    try:
        risultato = esegui()
        esito = risultato.get("errore") or "ok"
        if risultato.get("chiamata_id"):
            chiamata = f" chiamata_id={risultato['chiamata_id']}"
        return risultato
    finally:
        durata = (time.monotonic() - inizio) * 1000
        print(f"strumento={strumento} argomenti={argomenti} esito={esito} durata_ms={durata:.0f}{chiamata}",
              file=sys.stderr, flush=True)
```

`RICERCA_NON_DISPONIBILE` non è più usata in `server.py`: la modifica 1 ne toglie l'import. Controllo: `Select-String -Path mcp_server\mcp_server\server.py -Pattern "RICERCA_NON_DISPONIBILE"` non deve trovare nulla.

- [ ] **Step 4: Sostituisci il test del segnaposto**

In `mcp_server/tests/test_server.py` sostituisci:

```python
def test_ricerca_vera_assente(monkeypatch):
    # Con RICERCA_FINTA=0 e senza la ricerca di Marco: ricerca_non_disponibile
    monkeypatch.setenv("RICERCA_FINTA", "0")
    r = chiama("cerca_luoghi", {"query": "cosa vedere"})
    assert r["errore"] == "ricerca_non_disponibile"
    assert r["risultati"] == []
```

con:

```python
def test_ricerca_vera_con_servizi_irraggiungibili(monkeypatch):
    # RICERCA_FINTA=0 con Qdrant e LM Studio su una porta chiusa: ricerca_non_disponibile, mai eccezioni
    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr("mcp_server.ricerca_qdrant._istanza", None)
    r = chiama("cerca_luoghi", {"query": "cosa vedere"})
    assert r["errore"] == "ricerca_non_disponibile"
    assert r["risultati"] == []
    assert r["messaggio"]


def test_ricerca_vera_passa_gli_argomenti_a_ricerca_qdrant(monkeypatch):
    # Con RICERCA_FINTA=0 _ricerca_vera chiama ricerca_qdrant.cerca con gli stessi argomenti
    chiamate = []

    def finta(query, localita, sezione, k):
        chiamate.append((query, localita, sezione, k))
        return {"risultati": [], "errore": "nessun_risultato", "messaggio": "Nessun passaggio."}

    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setattr("mcp_server.ricerca_qdrant.cerca", finta)
    r = chiama("cerca_luoghi", {"query": "dove mangiare", "localita": "Cividale", "sezione": "Dove mangiare", "k": 3})
    assert chiamate == [("dove mangiare", "Cividale", "Dove mangiare", 3)]
    assert r["errore"] == "nessun_risultato"


def test_log_della_ricerca_vera_riporta_la_chiamata(monkeypatch, capsys):
    # La riga di log di cerca_luoghi porta lo stesso chiamata_id del risultato (anche in caso di errore)
    monkeypatch.setenv("RICERCA_FINTA", "0")
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr("mcp_server.ricerca_qdrant._istanza", None)
    r = chiama("cerca_luoghi", {"query": "cosa vedere"})
    righe = [x for x in capsys.readouterr().err.splitlines() if "strumento=cerca_luoghi" in x]
    assert len(righe) == 1
    assert f"chiamata_id={r['chiamata_id']}" in righe[0]
```

I tre test non usano la rete: il primo punta a una porta chiusa, il secondo sostituisce `cerca`, il terzo controlla che la riga di log porti il `chiamata_id` del risultato.

- [ ] **Step 4b: Traccia delle chiamate nell'agente (file del collega, commit separato)**

Richiede le librerie dell'agente (`langgraph`, `langchain-core`, `openai`, ...): `& $py -m pip install -r backend\requirements-agent.txt` **solo con il consenso dell'utente**. Esegui prima i test dell'agente senza modifiche e annota il risultato:

```powershell
Set-Location "$ric\backend"
& $py -m pytest tests\agent -q
Set-Location $ric
```

Poi applica, con lo strumento di modifica (ogni testo "prima" compare una sola volta). In `backend/app/agent/uscita.py`, la voce di `tool_calls`:

```python
def voce_tool_call(nome: str, argomenti: dict, risultato: dict, durata_ms: int) -> dict:
    # Voce di tool_calls nel formato del README
    return {"nome": nome, "argomenti": argomenti, "esito": esito(risultato), "durata_ms": durata_ms}
```

con:

```python
# Campi del risultato di cerca_luoghi che la voce di tool_calls riporta nel dettaglio (se presenti)
CAMPI_DETTAGLIO = ("chiamata_id", "n_risultati", "punteggio_massimo", "k_richiesto", "k_usato")


def dettaglio_risultato(risultato: dict) -> dict | None:
    # Riepilogo della chiamata (id della ricerca, numero di passaggi, punteggio massimo, k); None se lo strumento non lo dà
    dettaglio = {c: risultato[c] for c in CAMPI_DETTAGLIO if c in risultato}
    return dettaglio or None


def voce_tool_call(nome: str, argomenti: dict, risultato: dict, durata_ms: int,
                   id_chiamata: str | None = None, eseguita_il: str | None = None) -> dict:
    # Voce di tool_calls: i quattro campi del README più id della chiamata (assegnato dal modello),
    # orario di inizio (UTC, ISO 8601) e dettaglio del risultato
    return {"id": id_chiamata, "nome": nome, "argomenti": argomenti, "esito": esito(risultato),
            "durata_ms": durata_ms, "eseguita_il": eseguita_il, "dettaglio": dettaglio_risultato(risultato)}
```

In `backend/app/agent/graph.py`, l'import:

```python
from datetime import date
```

con:

```python
from datetime import date, datetime, timezone
```

l'orario di inizio della chiamata:

```python
            nome, argomenti = chiamata["name"], chiamata.get("args") or {}
            inizio = time.monotonic()
```

con:

```python
            nome, argomenti = chiamata["name"], chiamata.get("args") or {}
            eseguita_il = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            inizio = time.monotonic()
```

e la registrazione della voce, con l'`id` assegnato dal modello:

```python
            voci.append(voce_tool_call(nome, argomenti, risultato, durata))
            if nome == "cerca_luoghi" and esito(risultato) == "ok":
                cerca.append(risultato)
            log("strumenti", f"nome={nome} esito={esito(risultato)} durata_ms={durata}")
```

con:

```python
            voce = voce_tool_call(nome, argomenti, risultato, durata, chiamata.get("id"), eseguita_il)
            voci.append(voce)
            if nome == "cerca_luoghi" and esito(risultato) == "ok":
                cerca.append(risultato)
            log("strumenti", f"id={voce['id']} nome={nome} esito={esito(risultato)} durata_ms={durata}")
```

In `backend/tests/agent/test_uscita.py`:

```python
def test_voce_tool_call():
    # Voce con chiavi esatte del README
    v = voce_tool_call("meteo", {"localita": "Udine"}, {"errore": "data_passata"}, 12)
    assert v == {"nome": "meteo", "argomenti": {"localita": "Udine"}, "esito": "data_passata", "durata_ms": 12}
```

con:

```python
def test_voce_tool_call():
    # Voce di tool_calls: i quattro campi del README più id, orario e dettaglio (vuoti se non forniti)
    v = voce_tool_call("meteo", {"localita": "Udine"}, {"errore": "data_passata"}, 12)
    assert v == {"id": None, "nome": "meteo", "argomenti": {"localita": "Udine"}, "esito": "data_passata",
                 "durata_ms": 12, "eseguita_il": None, "dettaglio": None}


def test_voce_tool_call_con_id_orario_e_dettaglio():
    # Il dettaglio riprende solo i campi di riepilogo del risultato di cerca_luoghi
    risultato = {"risultati": [], "errore": None, "messaggio": "k ridotto", "chiamata_id": "abc",
                 "n_risultati": 3, "punteggio_massimo": 0.8, "k_richiesto": 12, "k_usato": 10}
    v = voce_tool_call("cerca_luoghi", {"query": "q"}, risultato, 40, "call_1", "2026-12-01T10:00:01Z")
    assert (v["id"], v["eseguita_il"], v["esito"]) == ("call_1", "2026-12-01T10:00:01Z", "ok")
    assert v["dettaglio"] == {"chiamata_id": "abc", "n_risultati": 3, "punteggio_massimo": 0.8,
                              "k_richiesto": 12, "k_usato": 10}
```

In `backend/tests/agent/test_graph_ciclo.py`, in `test_un_strumento`:

```python
    assert (voce["nome"], voce["esito"]) == ("cerca_luoghi", "ok")
    assert voce["durata_ms"] >= 0
```

con:

```python
    assert (voce["nome"], voce["esito"]) == ("cerca_luoghi", "ok")
    assert voce["durata_ms"] >= 0
    assert voce["id"] == "c1" and voce["eseguita_il"].endswith("Z")  # id assegnato dal modello, orario UTC
```

e in `test_strumento_sconosciuto`:

```python
    assert stato["tool_calls"][0] == {"nome": "volo", "argomenti": {"da": "Trieste"},
                                      "esito": "argomento_non_valido", "durata_ms": stato["tool_calls"][0]["durata_ms"]}
```

con:

```python
    voce = stato["tool_calls"][0]
    assert voce == {"id": "c1", "nome": "volo", "argomenti": {"da": "Trieste"}, "esito": "argomento_non_valido",
                    "durata_ms": voce["durata_ms"], "eseguita_il": voce["eseguita_il"], "dettaglio": None}
    assert voce["eseguita_il"].endswith("Z")
```

In `backend/app/agent/README.md`, l'esempio di ritorno:

```text
 "tool_calls": [{"nome": "cerca_luoghi", "argomenti": {"query": "…"}, "esito": "ok", "durata_ms": 412}],
```

con:

```text
 "tool_calls": [{"id": "call_1", "nome": "cerca_luoghi", "argomenti": {"query": "…"}, "esito": "ok", "durata_ms": 412,
                  "eseguita_il": "2026-11-24T12:00:01Z",
                  "dettaglio": {"chiamata_id": "…", "n_risultati": 5, "punteggio_massimo": 0.78, "k_richiesto": 5, "k_usato": 5}}],
```

```powershell
Set-Location "$ric\backend"
& $py -m pytest tests\agent -q
Set-Location $ric
```

Atteso: nessun fallimento nuovo rispetto alla prova senza modifiche, più un test (`test_voce_tool_call_con_id_orario_e_dettaglio`). Se un test del collega controlla l'uguaglianza esatta di una voce di `tool_calls` e non è tra i due aggiornati qui, adegualo allo stesso modo (`id`, `eseguita_il`, `dettaglio`). Il salvataggio di `tool_calls` nel database è di chi scrive i modelli (`dev/Tom`): la voce è già un oggetto JSON serializzabile.

- [ ] **Step 5: Esegui di nuovo l'intera suite**

```powershell
& $py -m pytest mcp_server\tests -q
```

Atteso: stessi test dello Step 2 più due (il test sostituito diventa tre), tutti passati; `test_ricerca_vera_con_servizi_irraggiungibili`, `test_ricerca_vera_passa_gli_argomenti_a_ricerca_qdrant` e `test_log_della_ricerca_vera_riporta_la_chiamata` compaiono nell'elenco. Se `test_schemi_senza_anyof` o `test_parametri_esatti` falliscono, la modifica ha alterato la firma di `cerca_luoghi`: ripristina, non è prevista.

- [ ] **Step 6: Prova il percorso completo con Qdrant reale**

Con l'indice del Task 11 in `qdrant-dev` e LM Studio acceso:

```powershell
Set-Location "$ric\mcp_server"
$env:RICERCA_FINTA = "0"
$env:QDRANT_URL = "http://localhost:6333"
$env:EMBEDDING_BASE_URL = "http://localhost:1234/v1"
& $py -c "from tests.test_server import chiama; print(chiama('cerca_luoghi', {'query': 'orari della basilica', 'localita': 'Aquileia', 'k': 2}))"
& $py -c "from tests.test_server import chiama; print(chiama('cerca_luoghi', {'query': 'cosa vedere', 'localita': 'Cividale', 'sezione': 'Da vedere', 'k': 1}))"
Set-Location $ric
```

Atteso: il primo risultato ha `errore: None`, `messaggio: None` e passaggi con `localita` "Aquileia", `sezione` "Cosa vedere" e un `url` Wikivoyage con ancora; il secondo restituisce un passaggio di "Cividale del Friuli" / "Cosa vedere" (alias "Da vedere" e "Cividale" risolti). Riporta nel rapporto i punteggi osservati e il `chiamata_id` del risultato, che deve comparire anche nella riga di log del server (stderr).

- [ ] **Step 7: Aggiorna il README del server**

In `mcp_server/README.md` applica queste sette sostituzioni (ogni testo "prima" compare una sola volta).

Variabili d'ambiente. Sostituisci:

```text
| `RICERCA_FINTA` | `1` | `1` = passaggi di prova; `0` = ricerca vera (Qdrant) |
```

con:

```text
| `RICERCA_FINTA` | `1` | `1` = passaggi di prova; `0` = ricerca vera (Qdrant) |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant (solo con `RICERCA_FINTA=0`) |
| `QDRANT_COLLECTION` | `wikivoyage_fvg` | Collezione con i chunk Wikivoyage |
| `EMBEDDING_BASE_URL` | `http://host.docker.internal:1234/v1` | Endpoint degli embedding (LM Studio) |
| `EMBEDDING_MODEL` | `text-embedding-nomic-embed-text-v1.5` | Modello di embedding della query |
| `EMBEDDING_QUERY_PREFIX` | `search_query:` | Prefisso di task della query (vuoto = modello senza prefissi) |
| `RAG_SCORE_THRESHOLD` | `0.5` | Pavimento sul punteggio coseno: scarta solo i passaggi molto lontani; sopra non garantisce pertinenza: la decide il piano filtri (accettazione ≥ 0,74 solo con sezione) (si controlla con `mcp_server/tests/verifica_retrieval.py`) |
```

Nota su `RICERCA_FINTA`. Sostituisci:

```text
**Attenzione:** con `RICERCA_FINTA=1` `cerca_luoghi` restituisce passaggi segnati `[DATO DI PROVA]`.
Finché la ricerca su Qdrant non è collegata, `RICERCA_FINTA=0` restituisce `ricerca_non_disponibile`.
```

con:

```text
**Attenzione:** con `RICERCA_FINTA=1` `cerca_luoghi` restituisce passaggi segnati `[DATO DI PROVA]`.
Con `RICERCA_FINTA=0` interroga Qdrant: serve l'indice creato dall'ingestione (vedi il README della radice);
se Qdrant o LM Studio non rispondono restituisce `ricerca_non_disponibile`.
```

Esempio di risultato. Sostituisci:

```text
{"risultati": [{"testo": "…", "localita": "Cividale del Friuli", "sezione": "Da vedere",
```

con:

```text
{"risultati": [{"testo": "…", "localita": "Cividale del Friuli", "sezione": "Cosa vedere",
```

Descrizione della ricerca vera. Sostituisci:

```text
- La ricerca vera va scritta in un file a parte (es. `mcp_server/ricerca_qdrant.py`) con la stessa firma
  `cerca(query, localita, sezione, k) -> dict` e chiamata da `_ricerca_vera` in `mcp_server/server.py`.
  `mcp_server/ricerca.py` resta la ricerca finta, usata dai test e con `RICERCA_FINTA=1`.
```

con:

```text
- `sezione` accetta i nomi delle sezioni del corpus, senza distinzione di maiuscole: Da sapere, Come orientarsi,
  Come arrivare, Come spostarsi, Cosa vedere, Cosa fare, Eventi e feste, Acquisti, Come divertirsi, Dove mangiare,
  Dove alloggiare, Sicurezza, Come restare in contatto, Nei dintorni, Informazioni utili. "Da vedere" è accettato
  come sinonimo di "Cosa vedere". Una sezione sconosciuta restituisce `argomento_non_valido` con l'elenco di quelle valide.
- Con `RICERCA_FINTA=0` la ricerca è `mcp_server/ricerca_qdrant.py` (`cerca(query, localita, sezione, k) -> dict`,
  mai eccezioni), chiamata da `_ricerca_vera` in `mcp_server/server.py`; usa solo httpx (nessuna dipendenza in più).
  `mcp_server/ricerca.py` resta la ricerca finta, usata dai test e con `RICERCA_FINTA=1`.
- `ricerca_qdrant.cerca` accetta in coda due filtri facoltativi, che `cerca_luoghi` non espone (la firma concordata
  non cambia): `versione` (intero, identificativo di revisione della pagina) e `tipo_documento` (oggi solo
  `guida_turistica`). Valori non validi restituiscono `argomento_non_valido` con l'elenco di quelli ammessi.
```

Il limite di `k`. Sostituisci:

```text
- Ricerca nelle guide Wikivoyage delle 20 località del corpus; `k` tra 1 e 10.
```

con:

```text
- Ricerca nelle guide Wikivoyage delle 20 località del corpus; `k` tra 1 e 10: oltre 10 viene ridotto a 10
  (sotto 1 portato a 1) e la riduzione è scritta nel `messaggio`; `k_richiesto` e `k_usato` dicono cosa è successo.
```

Il formato del record. Sostituisci:

````text
```json
{"risultati": [{"testo": "…", "localita": "Cividale del Friuli", "sezione": "Da vedere",
  "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli", "punteggio": 0.83}],
 "errore": null, "messaggio": null}
```
````

con:

````text
```json
{"risultati": [{"id": "b82b8560-091a-51fb-91e2-6071c5f58b3d", "testo": "…", "localita": "Cividale del Friuli",
  "titolo": "Cividale del Friuli", "sezione": "Cosa vedere", "sottosezione": null,
  "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli#Cosa_vedere",
  "versione": 912378, "indice_chunk": 5, "punteggio": 0.83}],
 "errore": null, "messaggio": null, "k_richiesto": 5, "k_usato": 5}
```
Ogni record è un chunk: il testo più i suoi metadati (quelli salvati nel payload di Qdrant). La ricerca finta
(`RICERCA_FINTA=1`) restituisce solo `testo`, `localita`, `sezione`, `url` e `punteggio`; l'agente legge soltanto
`localita`, `sezione` e `url` per le fonti, quindi i campi in più non cambiano nulla per lui.
````

Il log. Sostituisci:

```text
Una riga su stderr per ogni chiamata: `strumento=<nome> argomenti=<...> esito=<ok|codice> durata_ms=<n>`,
```

con:

```text
Una riga su stderr per ogni chiamata: `strumento=<nome> argomenti=<...> esito=<ok|codice> durata_ms=<n>`
(per `cerca_luoghi` anche `chiamata_id=<uuid>`, lo stesso del risultato),
```

- [ ] **Step 8: Commit isolato (solo se autorizzato) e consegna al collega**

```powershell
git add mcp_server/mcp_server/server.py mcp_server/tests/test_server.py mcp_server/README.md
git commit -m "feat(mcp_server): collega cerca_luoghi alla ricerca su Qdrant" -m "_ricerca_vera chiama ricerca_qdrant.cerca; test_ricerca_vera_assente è sostituito da tre test che non usano la rete; la descrizione dello strumento, la riga di log (chiamata_id) e il README descrivono variabili, sezioni valide, k e formato del record." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
git add backend/app/agent/uscita.py backend/app/agent/graph.py backend/app/agent/README.md backend/tests/agent/test_uscita.py backend/tests/agent/test_graph_ciclo.py
git commit -m "feat(agent): tool_calls con id, orario e dettaglio della chiamata" -m "Ogni voce di tool_calls riporta l'id assegnato dal modello, l'orario di inizio (UTC) e il riepilogo del risultato (chiamata_id, n_risultati, punteggio_massimo, k)." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
git log --oneline origin/dev/gg..rag-ricerca
git format-patch origin/dev/gg..rag-ricerca -o "C:\Users\Marco\Desktop\ChatbotFVG\patch-ricerca"
```

Atteso: `git log` mostra i commit di `rag-ricerca` non presenti in `dev/gg` (ricerca, verifica, eventuali casi, collegamento); `format-patch` crea un file per commit, in ordine. Il collega li applica su `dev/gg` con `git am` nell'ordine dei file; i due commit di collegamento (server MCP e agente) sono gli ultimi, indipendenti tra loro, e possono essere scartati senza invalidare i precedenti. **L'invio è dell'utente.**

---

### Task 13: Documentazione, rapporto di valutazione e prova dello stack

**Fase 4 · G7–G8.**

**Files (in `$rag`):**
- Modify: `README.md` (sezione "Ingestion dei documenti" e "Formati concordati")
- Modify: `docs/valutazione.md` (righe 1, 3, 4, 5 e "Limiti noti"; la sezione "Criterio di uso corretto degli strumenti" è già inserita)
- Modify: `docs/superpowers/specs/2026-11-30-rag-integrazione-design.md` (§8, decisioni del Task 0)

**Interfaces:**
- Consumes: tutto il resto; gli esiti reali di `verifica_retrieval.py`; le decisioni del Task 0.
- Produces: README aggiornato; righe di valutazione con esiti reali; verifica dello stack completo quando i rami sono stati uniti.

- [ ] **Step 1: Aggiorna la sezione "Ingestion dei documenti" del README**

In `$rag\README.md`, con lo strumento di modifica (il testo "prima" compare una sola volta). Sostituisci:

````text
## Ingestion dei documenti

Con Qdrant avviato, eseguire una volta:

```bash
docker compose up -d qdrant
docker compose --profile ingestion run --rm ingestion
```
````

con:

````text
## Ingestion dei documenti

Con LM Studio attivo (modello di embedding caricato) e Qdrant avviato, eseguire una volta:

```bash
docker compose up -d qdrant
docker compose --profile ingestion run --rm ingestion
```

L'ingestion scarica da it.wikivoyage le pagine delle località, le divide in chunk per sezione e le indicizza in
Qdrant (collezione `wikivoyage_fvg`). È ripetibile: stesso corpus e stessi parametri danno lo stesso indice, perché
gli ID dei punti derivano da pagina, revisione e posizione del chunk. Le pagine scaricate sono in cache in
`data/raw/wikivoyage/` e i chunk prodotti in `data/processed/chunks.jsonl`. Ogni esecuzione ricrea la collezione.

Opzioni (si accodano al comando):

| Opzione | Effetto |
|---|---|
| `--localita NOME [NOME ...]` | indicizza solo queste località: l'indice conterrà solo quelle |
| `--refresh` | riscarica le pagine ignorando la cache |
| `--solo-chunk` | solo download e chunking, senza embedding né Qdrant |

In `.env` è obbligatoria `WIKI_USER_AGENT` (nome del progetto e un contatto del team, richiesti per usare l'API di
Wikivoyage). Le altre variabili del RAG hanno valori predefiniti in `.env.example`. Dopo l'ingestion, `RICERCA_FINTA=0`
nel `.env` attiva la ricerca vera nel server MCP.

### Verifica del retrieval

Con Qdrant e LM Studio attivi e l'ingestion completata:

```bash
python mcp_server/tests/verifica_retrieval.py
```

Esegue i casi di `mcp_server/tests/casi_retrieval.json` (fonti attese ed errori attesi) e calcola l'hit@5: esce con
codice diverso da zero se è sotto l'80% o se un errore atteso non si verifica.
````

L'elenco "Località del corpus" che segue resta com'è.

- [ ] **Step 2: Aggiorna "Formati concordati" del README**

Nello stesso file, sostituisci:

````text
  "errore": null
}
```

Errori: `nessun_risultato`, `localita_non_coperta`.
````

con:

````text
  "errore": null,
  "messaggio": null
}
```

Parametri: `query` (obbligatorio), `localita` e `sezione` (filtri facoltativi, `""` = nessun filtro), `k` (da 1 a 10,
predefinito 5). `sezione` è una delle sezioni delle pagine Wikivoyage: Da sapere, Come orientarsi, Come arrivare,
Come spostarsi, Cosa vedere, Cosa fare, Eventi e feste, Acquisti, Come divertirsi, Dove mangiare, Dove alloggiare,
Sicurezza, Come restare in contatto, Nei dintorni, Informazioni utili ("Da vedere" è accettato come sinonimo di
"Cosa vedere").

Con errore, `risultati` è `[]` e `messaggio` contiene un testo in italiano.
Errori: `nessun_risultato`, `localita_non_coperta`, `ricerca_non_disponibile` (Qdrant o LM Studio non raggiungibili),
`argomento_non_valido` (`k` fuori da 1–10, richiesta vuota o sezione sconosciuta).
````

Nello stesso file, l'esempio di `tool_calls` (nuovi campi `id`, `eseguita_il`, `dettaglio`). Sostituisci:

```text
  "tool_calls": [{ "nome": "meteo", "argomenti": {}, "esito": "ok", "durata_ms": 412 }],
```

con:

```text
  "tool_calls": [{ "id": "call_1", "nome": "cerca_luoghi", "argomenti": { "query": "…" }, "esito": "ok", "durata_ms": 412,
                   "eseguita_il": "2026-11-24T12:00:01Z",
                   "dettaglio": { "chiamata_id": "…", "n_risultati": 5, "punteggio_massimo": 0.78, "k_richiesto": 5, "k_usato": 5 } }],
```

I campi nuovi sono aggiunte: il frontend e il backend possono ignorarli. Va avvisato chi scrive i modelli del database (`dev/Tom`) che `tool_calls` è una lista di oggetti JSON con questi campi.

Se il collega ha cambiato i codici di errore rispetto a `dev/gg`, allinea il testo.

- [ ] **Step 3: Compila `docs/valutazione.md` con gli esiti reali**

Esegui da `$ric` `& $py mcp_server\tests\verifica_retrieval.py --punteggi` (con `$env:RAG_SCORE_THRESHOLD = "0.5"`) e usa l'output reale. Mappatura dei casi sulle righe del template:

| Riga | Caso | Cosa scrivere |
|---|---|---|
| 1 Quesito sui documenti | `aq-orari-basilica` | richiesta, `cerca_luoghi`, sezione e URL del primo risultato, esito |
| 3 Quesito combinato | `ci-mangiare-con-filtro` | solo la parte di ricerca; annota "parte meteo e distanza: a cura dell'agente" |
| 4 Quesito privo di evidenze | `fuori-corpus-pizza` | `cerca_luoghi` → `nessun_risultato` |
| 5 Errore o risultato vuoto | `qdrant-non-raggiungibile`, `localita-non-coperta`, `sezione-sconosciuta` | i codici osservati: `ricerca_non_disponibile`, `localita_non_coperta`, `argomento_non_valido` |

Esempio di riga compilata (caso 4):

```markdown
| 4 | Quesito privo di evidenze | "Come si prepara la pizza napoletana?" | cerca_luoghi | `errore = nessun_risultato`, nessun passaggio restituito | OK |
```

Compila le altre righe con lo stesso criterio, usando i valori che hai ottenuto: non scrivere esiti non osservati. Nella sezione "Limiti noti" elenca, con i numeri misurati: l'hit@5 e il modello usato; che il corpus è sottile su alcune località (Cividale del Friuli e Pordenone hanno meno di 500 parole); le voci "Poste", "Farmacia" e "Nei dintorni" producono chunk molto corti; il marcatore numerico delle voci senza spazio iniziale resta nel testo; orari e prezzi sono quelli della pagina al momento dell'ingestione (la versione è nel payload); "Da vedere" è un sinonimo accettato di "Cosa vedere".

- [ ] **Step 4: Verifica lo stack completo (solo se i rami sono stati uniti)**

Condizione: `docker-compose.yml` (`dev/Tom`), agente e server MCP (`dev/gg`), ingestione (`rag`) e ricerca (`rag-ricerca`) sono nello stesso albero, per decisione del team (Task 0). Non eseguire `git merge` né `git checkout` di file altrui senza ordine dell'utente.

In `.env` imposta `WIKI_USER_AGENT` e `RICERCA_FINTA=0`, poi:

```powershell
docker compose up -d qdrant
docker compose --profile ingestion run --rm ingestion
docker compose up --build
```

Atteso: il servizio `ingestion` termina con exit code 0; `http://localhost:8000/api/health` risponde `{"status":"ok"}`; da una conversazione sull'interfaccia (`http://localhost:5173`) una domanda su una località del corpus produce una risposta con le fonti (località, sezione, URL). Poi, con i container attivi, riesegui `verifica_retrieval.py` con `QDRANT_URL=http://localhost:6333` (compose pubblica la porta 6333) e verifica che i due test di coerenza (`test_sezioni_coincidono_...` e `test_localita_coincidono_...`) **non siano saltati**: `& $py -m pytest mcp_server\tests\test_ricerca_qdrant.py -q`.

Se qualche servizio non parte, **non** correggere file dei colleghi: riporta log e punto di rottura.

- [ ] **Step 5: Esegui tutte le suite e controlla cosa hai modificato**

```powershell
Set-Location $rag
& $py -m pytest -c ingestion\pytest.ini -q
git status --short
Set-Location $ric
& $py -m pytest mcp_server\tests -q
git status --short
```

Atteso: `65 passed` per l'ingestione; per `mcp_server` tutti i test del collega più i 59 (56 passati e 3 saltati senza `ingestion/`) di questo piano. `git status` di `$rag` non mostra file fuori da `ingestion/`, `README.md`, `.env.example`, `docs/`; quello di `$ric` è pulito dopo i commit.

I container usano **Python 3.11** (backend e server MCP; l'immagine dell'ingestione è `python:3.11-slim`), mentre il venv locale è 3.12. Ripeti le due suite nello stesso ambiente dei container, con lo stesso comando che il collega usa nel suo README:

```powershell
docker run --rm -v "${rag}\ingestion:/app" -w /app python:3.11-slim sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker run --rm -v "${ric}\mcp_server:/app" -w /app python:3.11-slim sh -c "pip install -q -r requirements.txt pytest==9.1.1 && python -m pytest tests -q"
```

Atteso: `65 passed` per l'ingestione; per `mcp_server` gli stessi risultati del venv locale. Se un test passa su 3.12 e fallisce su 3.11, il problema è nel codice (sintassi o libreria standard più recente), da correggere con un test.

- [ ] **Step 6: Commit e unione (solo se autorizzati)**

```powershell
Set-Location $rag
git add README.md docs/valutazione.md docs/superpowers/specs/2026-11-30-rag-integrazione-design.md docs/superpowers/plans/2026-11-30-rag-integrazione.md
git commit -m "docs: ingestione, verifica del retrieval e rapporto di valutazione del RAG" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Push, pull request e unione dei rami (`rag`, `rag-ricerca`, `dev/gg`, `dev/Tom`) solo su ordine esplicito dell'utente e secondo la strategia decisa nel Task 0; la descrizione di ogni PR deve elencare i file toccati, i comandi di verifica e i limiti noti. Pulizia opzionale: `docker rm -f qdrant-dev` e `git -C $rag worktree remove $ric` dopo l'unione.
