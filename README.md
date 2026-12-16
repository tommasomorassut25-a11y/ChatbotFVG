# ChatbotFVG — Assistente di viaggio per il Friuli Venezia Giulia

Prototipo di assistente agentico (Traccia B) che aiuta il turista a organizzare una visita in regione:
luoghi da visitare, come arrivare, dove mangiare, tenendo conto del meteo e delle distanze tra le località.

- **LLM locale** servito da LM Studio (API compatibile OpenAI)
- **Agente** LangGraph con numero massimo di iterazioni esplicito
- **Strumenti MCP**: `cerca_luoghi`, `meteo`, `distanza`
- **RAG** su pagine Wikivoyage in italiano (CC BY-SA), indicizzate in Qdrant
- **Interfaccia web** React con conversazioni persistite su PostgreSQL

## Architettura

```
frontend (React + nginx)  ──/api──▶  backend (FastAPI + agente LangGraph)  ──▶  LM Studio (host)
                                         │            │
                                         │            └──MCP──▶ mcp_server ──▶ Qdrant
                                         ▼                         └──▶ Open-Meteo
                                     PostgreSQL
ingestion (una tantum) ──▶ Wikivoyage API ──▶ chunk + embedding ──▶ Qdrant
```

| Cartella      | Contenuto                                                          | Responsabile |
|---------------|--------------------------------------------------------------------|--------------|
| `backend/`    | API conversazioni, database, agente LangGraph, client MCP          | Applicazione / Agente |
| `mcp_server/` | Server MCP con gli strumenti `cerca_luoghi`, `meteo`, `distanza`   | Agente / Retrieval |
| `ingestion/`  | Download, pulizia, chunking, embedding e indicizzazione Wikivoyage | Documenti e retrieval |
| `frontend/`   | Interfaccia web                                                    | Applicazione |
| `docs/`       | Rapporto di valutazione e casi di prova                            | Tutti |

## Prerequisiti

- Docker Desktop (con Docker Compose v2)
- [LM Studio](https://lmstudio.ai/) con server locale attivo sulla porta `1234` e caricati:
  - un modello chat con supporto tool calling (es. `qwen2.5-7b-instruct`), con **Context Length ≥ 16384**
    (con un contesto più corto le richieste vengono rifiutate con HTTP 400). Il nome da mettere in
    `LLM_MODEL` è quello restituito da `GET http://localhost:1234/v1/models`.
  - un modello di embedding (es. `text-embedding-nomic-embed-text-v1.5`)

## Configurazione

```bash
cp .env.example .env
```

Adattare in `.env` almeno `LLM_MODEL` ed `EMBEDDING_MODEL` ai nomi dei modelli caricati in LM Studio.

## Ingestion dei documenti

I dati di Wikivoyage **non sono nel repository**: al primo avvio l'ingestione va eseguita una volta.
Serve `WIKI_USER_AGENT` in `.env` (formato e dettagli in [`ingestion/README.md`](ingestion/README.md)).
Con Qdrant avviato:

```bash
docker compose up -d qdrant
docker compose --profile ingestion run --rm ingestion
```

Dopo ogni reindicizzazione riavviare il server MCP, che legge il catalogo dei filtri una sola volta:
`docker compose restart mcp_server`. Con `RICERCA_FINTA=1` in `.env`, `cerca_luoghi` usa passaggi di prova
senza Qdrant (utile per provare l'interfaccia prima dell'ingestione).

Documentazione del modulo RAG: [`docs/RAG.md`](docs/RAG.md) (panoramica),
[`docs/INTEGRAZIONE-RAG.md`](docs/INTEGRAZIONE-RAG.md) (contratti e azioni di integrazione),
[`REPORT-D-R.md`](REPORT-D-R.md) (flusso domanda → risposta), [`docs/valutazione.md`](docs/valutazione.md) (prove e limiti).

### Località del corpus

Trieste, Udine, Pordenone, Gorizia, Cividale del Friuli, Aquileia, Grado, Lignano Sabbiadoro, Palmanova,
San Daniele del Friuli, Venzone, Gemona del Friuli, Tarvisio, Sauris, Spilimbergo, Sacile, Duino-Aurisina,
Muggia, Tolmezzo, Valvasone Arzene.

(Elenco definito in `ingestion/ingestion/localita.py`.)

## Avvio

```bash
docker compose up --build
```

- Interfaccia: http://localhost:5173
- API backend: http://localhost:8000/api/health

Con un modello piccolo su CPU una domanda può richiedere 1–3 minuti. Durante l'uso il PC non deve andare in
sospensione: in standby si fermano LM Studio e la VM di Docker, e una domanda in corso resta in attesa fino al
risveglio (anche il limite `AGENT_TIMEOUT_TOTALE_S` smette di contare).

## Formati concordati tra i componenti

### Risultato di `cerca_luoghi`

```json
{
  "risultati": [
    {
      "testo": "…",
      "localita": "Cividale del Friuli",
      "sezione": "Da vedere",
      "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli",
      "punteggio": 0.83
    }
  ],
  "errore": null,
  "messaggio": null
}
```

`errore` è `null` oppure un codice snake_case; `messaggio` è `null` oppure un testo italiano per il modello.
Errori: `nessun_risultato`, `localita_non_coperta`, `ricerca_non_disponibile`, `argomento_non_valido`.
Formato di `meteo` e `distanza`: vedi `mcp_server/README.md`.

### Backend ↔ agente: `rispondi()`

```python
from app.agent.agente import rispondi

r = rispondi(messaggi, riassunto=None, messaggi_riassunti=0)
```

- `messaggi`: cronologia della **sola** conversazione selezionata,
  `[{"role": "user" | "assistant", "content": str}, ...]`, l'ultimo dell'utente.
- Ritorno, sempre con le chiavi `content`, `sources`, `tool_calls`, `error`, `riassunto`,
  `messaggi_riassunti`. Non solleva eccezioni: in caso di problemi `error` è valorizzato (stesso testo in
  `content`).
- È sincrona: il backend la chiama da un endpoint FastAPI `def`, non `async def`.
- `riassunto` e `messaggi_riassunti` restituiti vengono salvati sulla conversazione e ripassati al turno
  successivo.

Dettagli: `backend/app/agent/README.md`.

### Database delle conversazioni (PostgreSQL)

Tabelle create dal backend all'avvio (`backend/app/db/models.py`), nel volume `pgdata`: le conversazioni
restano disponibili dopo il riavvio dei container.

- `conversations`: `id`, `title`, `created_at`, `updated_at`, `riassunto` (testo, nullo),
  `messaggi_riassunti` (intero non nullo, default 0).
- `messages`: `id`, `seq` (posizione nella conversazione), `conversation_id`, `role`, `content`,
  `sources`, `tool_calls`, `error` (testo, nullo), `filtri_proposti`, `citazioni_non_valide`,
  `dati_non_trovati`, `fatti_critici_non_citati` (JSON), `created_at`.

Il messaggio dell'utente viene salvato prima di chiamare l'agente; il titolo della conversazione è l'inizio
del primo messaggio. Se l'agente restituisce `error`, la risposta viene salvata come messaggio `assistant` con
`error` valorizzato: resta visibile nella conversazione anche dopo un ricaricamento, ma **non** viene
ripassata all'agente nella cronologia (e non aggiorna il riassunto).

### Messaggi interfaccia ↔ backend

`POST /api/conversations/{id}/messages` — richiesta:

```json
{ "content": "Sabato vorrei visitare Cividale…" }
```

Risposta (il messaggio dell'assistente salvato):

```json
{
  "id": "…",
  "role": "assistant",
  "content": "markdown…",
  "sources": [{ "documento": "Cividale del Friuli", "sezione": "Cosa vedere", "url": "…" }],
  "tool_calls": [{ "id": "call_1", "nome": "meteo", "argomenti": {}, "esito": "ok", "durata_ms": 412,
                   "eseguita_il": "2026-11-24T12:00:01Z", "dettaglio": {} }],
  "error": null,
  "filtri_proposti": [{ "localita": "Aquileia", "sezioni": ["Cosa vedere", "Storia"] }],
  "citazioni_non_valide": [],
  "dati_non_trovati": [],
  "fatti_critici_non_citati": [],
  "created_at": "2026-11-24T12:00:00Z"
}
```

`filtri_proposti` (vuoto se non serve) viene mostrato dall'interfaccia come scelte cliccabili, prima la
località e poi la sezione; la scelta parte come messaggio successivo dell'utente (es. `"Aquileia › Cosa vedere"`).

Altri endpoint:

| Metodo e percorso | Uso |
|---|---|
| `GET /api/conversations` | elenco dalla più recente (`id`, `title`, `created_at`, `updated_at`) |
| `POST /api/conversations` | nuova conversazione vuota (corpo facoltativo `{"title": "…"}`) |
| `GET /api/conversations/{id}` | conversazione con tutti i messaggi in ordine |
| `PATCH /api/conversations/{id}` | rinomina: `{"title": "…"}` |
| `DELETE /api/conversations/{id}` | elimina la conversazione e i suoi messaggi |

Test delle API (SQLite in memoria e agente finto, senza Docker), dalla cartella `backend/`:

```powershell
..\venv\Scripts\python.exe -m pytest tests/api -q
```

## Licenze e fonti

I contenuti testuali provengono da [Wikivoyage in italiano](https://it.wikivoyage.org/) (licenza CC BY-SA);
ogni risposta cita la pagina e la sezione di origine. Dati meteo da [Open-Meteo](https://open-meteo.com/).
