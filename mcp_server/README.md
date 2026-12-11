# Server MCP `chatbotfvg`

Server MCP (FastMCP, trasporto streamable HTTP) con tre strumenti per l'assistente di viaggio FVG:
`meteo`, `distanza`, `cerca_luoghi`. Indirizzo: `http://localhost:8001/mcp` (in Docker Compose:
`http://mcp_server:8001/mcp`).

## Avvio

Locale (PowerShell, dalla cartella `mcp_server/`, con il `venv` della radice):

```powershell
..\venv\Scripts\python.exe -m mcp_server.server
```

Docker (dalla cartella `mcp_server/`):

```powershell
docker build -t chatbotfvg-mcp .
```

Con Docker Compose il servizio `mcp_server` usa questo Dockerfile e le variabili di `.env`.

## Variabili d'ambiente

Tutte facoltative: una variabile assente o vuota prende il default. Un valore non valido (es.
`METEO_ORIZZONTE_GIORNI` fuori da 1–16, `OPENMETEO_TIMEOUT_S` ≤ 0, `METEO_LIMITE_GIORNALIERO` < 0,
`FUSO_ORARIO` inesistente) blocca l'avvio del server con un errore che nomina la variabile.

| Variabile | Default | Significato |
|---|---|---|
| `OPENMETEO_GEOCODING_URL` | `https://geocoding-api.open-meteo.com/v1/search` | Geocoding Open-Meteo |
| `OPENMETEO_FORECAST_URL` | `https://api.open-meteo.com/v1/forecast` | Previsioni Open-Meteo |
| `OPENMETEO_TIMEOUT_S` | `10` | Timeout delle richieste (secondi) |
| `REGIONE` | `Friuli Venezia Giulia` | Regione accettata dal geocoding |
| `FUSO_ORARIO` | `Europe/Rome` | Fuso con cui si calcola "oggi" |
| `METEO_ORIZZONTE_GIORNI` | `7` | Previsioni da oggi a oggi + N giorni |
| `METEO_LIMITE_GIORNALIERO` | `1000` | Richieste massime al giorno verso Open-Meteo |
| `METEO_CONTATORE` | `dati/meteo_richieste.sqlite` | File SQLite del contatore (fuori da Git) |
| `RICERCA_FINTA` | `1` | `1` = passaggi di prova; `0` = ricerca vera (Qdrant) |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant (solo con `RICERCA_FINTA=0`) |
| `QDRANT_COLLECTION` | `wikivoyage_fvg` | Collezione con i chunk Wikivoyage |
| `EMBEDDING_BASE_URL` | `http://host.docker.internal:1234/v1` | Endpoint degli embedding (LM Studio) |
| `EMBEDDING_MODEL` | `text-embedding-nomic-embed-text-v1.5` | Modello di embedding della query |
| `EMBEDDING_QUERY_PREFIX` | `search_query:` | Prefisso di task della query (vuoto = modello senza prefissi) |
| `RAG_SCORE_THRESHOLD` | `0.5` | Pavimento sul punteggio coseno: sotto, il passaggio si scarta; sopra non garantisce pertinenza |
| `RAG_SOGLIA_ACCETTAZIONE` | `0.74` | Con località **e** sezione indicate, da questo punteggio massimo il risultato è accettato; altrimenti `affinamento.necessario` |

**Attenzione:** con `RICERCA_FINTA=1` `cerca_luoghi` restituisce passaggi segnati `[DATO DI PROVA]`.
Con `RICERCA_FINTA=0` interroga Qdrant: serve l'indice creato dall'ingestione (vedi il README della radice);
se Qdrant o LM Studio non rispondono restituisce `ricerca_non_disponibile`. Il catalogo località → sezioni si legge
da Qdrant al primo uso: dopo una reindicizzazione riavviare il server.

## Strumenti

Ogni strumento restituisce un oggetto JSON con i campi del risultato più `errore` (`null` o codice
snake_case) e `messaggio` (`null` o testo italiano). Gli errori sono risultati, non eccezioni.

### `meteo(localita: str, data: str)`
- `localita`: località del Friuli Venezia Giulia (es. "Trieste", "Cividale del Friuli", "San Giorgio, Udine").
- `data`: `AAAA-MM-GG` oppure "oggi", "domani", "dopodomani", giorno della settimana ("sabato" = prossimo
  sabato, oggi se è sabato), "tra/fra N giorni" (= oggi + N), "15 dicembre". Massimo oggi + 7 giorni.
- Risultato:
```json
{"localita": "Cividale del Friuli", "provincia": "Udine", "data": "2026-11-28",
 "temperatura_min": 4.1, "temperatura_max": 11.3, "probabilita_precipitazione": 80,
 "descrizione": "pioggia moderata", "unita": {"temperatura": "°C", "probabilita_precipitazione": "%"},
 "fonte": "Open-Meteo", "errore": null, "messaggio": null}
```
- Errori: `localita_mancante`, `citta_non_trovata`, `fuori_regione`, `localita_ambigua` (+`candidati`),
  `data_non_valida`, `data_passata`, `oltre_orizzonte`, `timeout_meteo`, `rete_non_raggiungibile`,
  `servizio_non_disponibile` (HTTP 429 o ≥ 500), `risposta_non_valida`, `limite_raggiunto`.

### `distanza(da: str, a: str)`
- Distanza **in linea d'aria** (formula di Haversine, raggio 6371 km), arrotondata a 0,1 km.
  Non è un percorso stradale. Entrambe le località devono essere in FVG.
- Risultato:
```json
{"da": {"localita": "Cividale del Friuli", "provincia": "Udine"},
 "a": {"localita": "Udine", "provincia": "Udine"},
 "km": 14.9, "tipo": "linea_d_aria", "errore": null, "messaggio": null}
```
- Errori: `localita_mancante`, `citta_non_trovata`, `fuori_regione`, `localita_ambigua`, errori di rete
  del geocoding. Il messaggio inizia con "Località di partenza: " o "Località di arrivo: ".

### `cerca_luoghi(query: str, localita: str = "", sezione: str = "", k: int = 5)`
- Ricerca nelle guide Wikivoyage delle 20 località del corpus; `k` tra 1 e 10: oltre 10 viene ridotto a 10
  (sotto 1 portato a 1) e la riduzione è scritta nel `messaggio`; `k_richiesto` e `k_usato` dicono cosa è successo.
- `localita` accetta anche nomi brevi univoci ("Cividale", "Lignano", "San Daniele", "Aurisina"),
  ricondotti al nome del corpus.
- Risultato (formato del README del progetto, più `messaggio`):
```json
{"risultati": [{"id": "b82b8560-091a-51fb-91e2-6071c5f58b3d", "testo": "…", "localita": "Cividale del Friuli",
  "titolo": "Cividale del Friuli", "sezione": "Cosa vedere", "sottosezione": null,
  "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli#Cosa_vedere",
  "versione": 912378, "indice_chunk": 5, "punteggio": 0.83}],
 "errore": null, "messaggio": null, "k_richiesto": 5, "k_usato": 5,
 "affinamento": {"necessario": false, "motivo": null, "filtri_proposti": []},
 "chiamata_id": "…", "eseguita_il": "2026-12-11T10:00:01Z", "n_risultati": 1, "punteggio_massimo": 0.83}
```
Ogni record è un chunk: il testo più i suoi metadati (quelli salvati nel payload di Qdrant). La ricerca finta
(`RICERCA_FINTA=1`) restituisce solo `testo`, `localita`, `sezione`, `url` e `punteggio` e non ha `affinamento`.
- Piano filtri (`affinamento`): accettato (`necessario: false`) solo con località **e** sezione e punteggio massimo
  ≥ `RAG_SOGLIA_ACCETTAZIONE`. Altrimenti `necessario: true` con `motivo` `senza_sezione`, `senza_localita` o
  `sotto_soglia` e `filtri_proposti` = `[{"localita": …, "sezioni": [sezioni con passaggi]}]` (al massimo 3 località);
  i passaggi restano nel risultato. Sezione che la località non ha → `nessun_risultato` con `filtri_proposti`.
- Errori: `nessun_risultato`, `localita_non_coperta`, `ricerca_non_disponibile`, `argomento_non_valido`.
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

### Geocoding (comune a `meteo` e `distanza`)
Solo luoghi abitati (niente aeroporti), solo `admin1 = REGIONE` e coordinate nel riquadro del FVG;
il comune prevale sulle frazioni omonime; nomi ambigui → `localita_ambigua` con al massimo 5 candidati.
Forma "Località, X": X può essere la provincia ("Udine", "provincia di Udine") o la sigla (UD, PN, GO, TS)
che filtra i candidati; "Italia", "FVG" o il nome della regione non filtrano. Località FVG con provincia
sbagliata → `citta_non_trovata`, mai `fuori_regione`.

## Test

Locale (dalla cartella `mcp_server/`):

```powershell
..\venv\Scripts\python.exe -m pytest tests -q
```

Con Python 3.11 in un container (dalla cartella `mcp_server/`):

```powershell
docker run --rm -v "${PWD}:/app" -w /app python:3.11-slim sh -c "pip install -q -r requirements.txt pytest==9.1.1 && python -m pytest tests -q"
```

I test non usano la rete: le risposte del geocoding sono salvate in `tests/dati/`.

## Log

Una riga su stderr per ogni chiamata: `strumento=<nome> argomenti=<...> esito=<ok|codice> durata_ms=<n>`
(per `cerca_luoghi` anche `chiamata_id=<uuid>`, lo stesso del risultato),
più una riga per ogni richiesta a Open-Meteo.
