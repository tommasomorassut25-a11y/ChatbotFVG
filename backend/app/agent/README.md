# Agente dell'assistente di viaggio FVG

Grafo LangGraph scritto a mano: `riassunto → router → modello ⇄ strumenti → limite / revisore → pulizia`.
Gli strumenti (`meteo`, `distanza`, `cerca_luoghi`) arrivano dal server MCP (`mcp_server/`).

## Prerequisiti

- LM Studio con il server locale attivo sulla porta 1234 e un modello chat caricato con **Context Length ≥ 16384**
  (il modello ragiona prima di rispondere: con un contesto corto le richieste vengono rifiutate con HTTP 400).
- Identificativo del modello: quello restituito da `GET http://localhost:1234/v1/models`
  (es. `google/gemma-4-e2b`), da mettere in `LLM_MODEL`.
- Server MCP avviato (vedi `mcp_server/README.md`).
- Dipendenze: `backend/requirements-agent.txt` (da includere nel `requirements.txt` del backend con `-r requirements-agent.txt`).
  Nel Dockerfile del backend va copiato anche questo file prima di `pip install`, per esempio
  `COPY requirements*.txt .` al posto di `COPY requirements.txt .`.

## Variabili d'ambiente

Una variabile assente o vuota prende il default; un valore non valido dà un errore che nomina la variabile.

| Variabile | Default | Significato |
|---|---|---|
| `LLM_MODEL` | — (obbligatoria) | Identificativo del modello in LM Studio |
| `LLM_BASE_URL` | `http://localhost:1234/v1` | Endpoint compatibile OpenAI (in Docker: `http://host.docker.internal:1234/v1`) |
| `LLM_API_KEY` | `lm-studio` | Chiave fittizia |
| `LLM_TEMPERATURE` | `0.2` | Temperatura del modello principale (router e revisore usano 0) |
| `LLM_TIMEOUT_S` | `120` | Timeout delle chiamate al modello |
| `AGENT_MAX_ITERATIONS` | `6` | Esecuzioni massime degli strumenti per domanda |
| `MCP_SERVER_URL` | `http://localhost:8001/mcp` | Server MCP (in Docker: `http://mcp_server:8001/mcp`) |
| `REVISORE_ATTIVO` | `1` | `1`/`0`: controllo di completezza della risposta |
| `RIASSUNTO_ATTIVO` | `1` | `1`/`0`: riassunto della cronologia lunga |
| `SOGLIA_RIASSUNTO` | `16` | Messaggi oltre i quali si riassume |
| `MESSAGGI_RECENTI` | `6` | Messaggi tenuti interi dopo il riassunto (tra 1 e `SOGLIA_RIASSUNTO - 1`) |
| `RIASSUNTO_MAX_PAROLE` | `120` | Lunghezza massima del riassunto |
| `MAX_REVISIONI` | `1` | Riscritture massime chieste dal revisore |
| `FUSO_ORARIO` | `Europe/Rome` | Fuso con cui si calcola "oggi" (stessa variabile del server MCP) |
| `AGENT_TIMEOUT_TOTALE_S` | `240` | Tempo massimo di una domanda intera, in secondi (sotto i 300 s di nginx) |

La CLI legge anche `.env` dalla cartella corrente e dalla radice del repository, senza sovrascrivere le
variabili già impostate. Attenzione: il `.env` copiato da `.env.example` ha
`MCP_SERVER_URL=http://mcp_server:8001/mcp`, che funziona solo dentro Docker Compose; in locale impostare
`$env:MCP_SERVER_URL = "http://localhost:8001/mcp"` (la CLI mostra all'avvio il server MCP usato e avvisa).

## Prova da terminale (PowerShell)

Terminale 1, dalla cartella `mcp_server/`:

```powershell
..\venv\Scripts\python.exe -m mcp_server.server
```

Terminale 2, dalla cartella `backend/`:

```powershell
$env:LLM_MODEL = "google/gemma-4-e2b"
..\venv\Scripts\python.exe -m app.agent.cli
```

Scrivere la domanda dopo `Tu: `; `esci` termina. Sotto ogni risposta compaiono le fonti
(`- documento, sezione: url`) e gli strumenti usati (`- nome → esito (durata ms)`). Su stderr una riga
per nodo (`[router]`, `[strumenti]`, `[revisore]`, `[riassunto]`, `[grafo]`). Cronologia e riassunto
restano solo in memoria.

## Uso dal backend: `rispondi()`

```python
from app.agent.agente import rispondi

r = rispondi(messaggi, riassunto=None, messaggi_riassunti=0)
```

- `messaggi`: cronologia della sola conversazione selezionata,
  `[{"role": "user" | "assistant", "content": str}, ...]`, ultimo messaggio dell'utente.
- `riassunto` / `messaggi_riassunti` (facoltativi): riassunto restituito dal turno precedente e numero di
  messaggi iniziali che copre; l'agente li scarta e usa il riassunto. Senza, usa tutta la cronologia.
- Ritorno, sempre con queste chiavi:

```json
{"content": "markdown…",
 "sources": [{"documento": "Cividale del Friuli", "sezione": "Cosa vedere", "url": "…"}],
 "tool_calls": [{"id": "call_1", "nome": "cerca_luoghi", "argomenti": {"query": "…"}, "esito": "ok", "durata_ms": 412,
                  "eseguita_il": "2026-11-24T12:00:01Z",
                  "dettaglio": {"chiamata_id": "…", "n_risultati": 5, "punteggio_massimo": 0.78, "k_richiesto": 5, "k_usato": 5,
                                "affinamento_necessario": false}}],
 "error": null,
 "riassunto": null,
 "messaggi_riassunti": 0}
```

- Non solleva mai eccezioni: LM Studio spento, timeout, HTTP 400 o altri codici HTTP, configurazione o
  cronologia non valida, errori interni danno `error` (stesso testo in `content`; il dettaglio degli errori
  interni va solo nel log su stderr). Con LM Studio spento o in timeout l'errore arriva subito, senza
  secondi tentativi di router, revisore e riassunto.
- Scadenza totale: oltre `AGENT_TIMEOUT_TOTALE_S` secondi (default 240) la domanda viene interrotta e
  `rispondi()` restituisce `error` ("L'assistente non ha risposto entro … secondi"). `LLM_TIMEOUT_S` vale
  invece per ogni singola chiamata al modello. Limite noto: allo scadere l'agente smette di aspettare, ma
  LM Studio può continuare per un po' a generare la risposta abbandonata.
- `riassunto` / `messaggi_riassunti` non validi (es. `None` da una colonna nulla, testo al posto di un
  intero) vengono ignorati: si usa la cronologia intera. Conviene salvarli come testo e intero non nullo.
- **È sincrona** (usa `asyncio.run`): chiamarla da un endpoint FastAPI `def` (threadpool) oppure con
  `run_in_threadpool`, **non** direttamente dentro una `async def` (in quel caso restituisce un `error`).

## Router dell'ambito

Categorie: `meteo`, `luoghi`, `itinerario`, `distanze`, `fuori` (significati in `ambito.toml`).
`fuori` → risposta fissa di rifiuto senza chiamare il modello. Se l'output strutturato fallisce, il router
riprova chiedendo una sola parola; se fallisce anche questo, risponde il modello, che ha comunque la regola
fuori ambito nel prompt.

## Server MCP non disponibile

Se gli strumenti non si caricano (avviso `[grafo] server MCP non disponibile` su stderr) l'agente prosegue
con `error: null`:

- domande di meteo, luoghi o distanze → testo fisso costruito dal codice ("I servizi di meteo, ricerca dei
  luoghi e distanze non sono disponibili in questo momento… ricorda che posso aiutarti solo con località del
  Friuli Venezia Giulia."), senza chiamare il modello né il revisore;
- tutto il resto (saluti, seguiti della conversazione, router non riuscito) → risponde il modello, con la
  regola che vieta di dare informazioni su luoghi, meteo o distanze.

Limiti noti: una domanda mista classificata come meteo, luoghi o distanze (es. "Ricordami dove vado sabato e
che tempo farà") riceve solo il testo fisso, anche se la cronologia ne coprirebbe una parte; una località fuori
regione riceve lo stesso testo fisso.

## Test

Dalla cartella `backend/` (senza LM Studio né server MCP: modello e strumenti finti):

```powershell
..\venv\Scripts\python.exe -m pytest tests/agent -q
```
