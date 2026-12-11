# Il modulo RAG di ChatbotFVG — panoramica

Primo documento da leggere sulla parte RAG. Stato al 2026-12-11. Autore del modulo: Marco.

## 1. A cosa serve

Dà all'agente le informazioni turistiche **vere** sul Friuli Venezia Giulia: quando l'utente chiede cosa vedere,
dove mangiare o come arrivare, l'agente chiama lo strumento `cerca_luoghi`, che restituisce i passaggi di
Wikivoyage (in italiano, licenza CC BY-SA) pertinenti, con località, sezione e link alla fonte. La risposta
all'utente si basa solo su quei passaggi e li cita.

## 2. Come funziona, dall'inizio alla fine

```
UNA TANTUM (ingestione, ramo rag)
 Wikivoyage API ──► pulizia ──► chunk per sezione ──► embedding (nomic, LM Studio) ──► Qdrant
 20 pagine          testo        300 chunk             768 dimensioni                  collezione wikivoyage_fvg

A OGNI DOMANDA (ramo rag-ricerca)
 utente ──► agente ──► cerca_luoghi(query, localita, sezione, k) ──► Qdrant (filtri esatti + somiglianza)
                │                     │
                │                     └─► risultato con "affinamento": accettato / da affinare + filtri proposti
                ▼
         risposta con citazioni ──► controlli di fedeltà (diagnostica) ──► rispondi() all'interfaccia
```

| Fase | Cosa fa | Dove |
|---|---|---|
| Download | Scarica il testo delle pagine, con cache locale e pausa tra le richieste | `ingestion/ingestion/wikivoyage.py` |
| Pulizia | Toglie i numeri delle voci degli elenchi, spazi e righe vuote in eccesso | `ingestion/ingestion/pulizia.py` |
| Chunk | Divide per sezione: min 250, max 2000 caratteri, sovrapposizione 200, sottosezioni accorpate fino a 1200 | `ingestion/ingestion/chunking.py` |
| Embedding | Testo `"<Località> › <Sezione> › <Sottosezione>\n<testo>"` con prefisso `search_document:` | `ingestion/ingestion/payload.py`, `embedding.py` |
| Indicizzazione | Ricrea la collezione e carica i punti, con indici su località, sezione, tipo e versione | `ingestion/ingestion/indicizza.py` |
| Ricerca | Controlla gli argomenti, filtra per località e sezione, cerca per somiglianza, decide l'affinamento | `mcp_server/mcp_server/ricerca_qdrant.py` |
| Collegamento | `cerca_luoghi` usa la ricerca vera con `RICERCA_FINTA=0` | `mcp_server/mcp_server/server.py` |
| Fedeltà | Fonti solo se citate; tre controlli diagnostici sulla risposta | `backend/app/agent/uscita.py`, `agente.py` |

## 3. Il corpus

- **20 località:** Trieste, Udine, Pordenone, Gorizia, Cividale del Friuli, Aquileia, Grado, Lignano Sabbiadoro,
  Palmanova, San Daniele del Friuli, Venzone, Gemona del Friuli, Tarvisio, Sauris, Spilimbergo, Sacile,
  Duino-Aurisina, Muggia, Tolmezzo, Valvasone Arzene (con alias: "Cividale", "Lignano", "Duino"…).
- **15 sezioni:** Da sapere, Come orientarsi, Come arrivare, Come spostarsi, Cosa vedere, Cosa fare, Eventi e feste,
  Acquisti, Come divertirsi, Dove mangiare, Dove alloggiare, Sicurezza, Come restare in contatto, Nei dintorni,
  Informazioni utili ("Da vedere" è accettato come "Cosa vedere").
- **300 chunk.** Ogni punto ha: `localita`, `title`, `section`, `subsection`, `source` (URL con ancora della
  sezione), `version` (revisione della pagina), `chunk_index`, `text`, `doc_type`.
- I dati **non sono nel repository** (`data/` è ignorato): si ricostruiscono con l'ingestione.

## 4. Lo strumento `cerca_luoghi` e il piano filtri

Firma: `cerca_luoghi(query, localita, sezione, k)`. Regola di accettazione, tutta nel codice:

| Situazione | Esito |
|---|---|
| Località e sezione indicate, punteggio migliore ≥ 0,74 | **accettato**: il modello risponde con questi passaggi |
| Manca la sezione, manca la località, oppure punteggio < 0,74 | **da affinare**: `affinamento.necessario = true`, `motivo`, `filtri_proposti` (località → sezioni disponibili) |
| Sezione che quella località non ha | `nessun_risultato` con `filtri_proposti`, senza calcolare l'embedding |
| Località fuori corpus | `localita_non_coperta` con l'elenco delle 20 località |
| Punteggio < 0,5 | passaggio scartato (pavimento) |

Il modello affina **una volta**; se ancora non trova, dice cosa manca e propone all'utente i filtri da scegliere.
La scelta dell'utente vince su quella del modello. Perché così: la somiglianza (coseno) **non separa** le domande
pertinenti da quelle estranee, quindi la pertinenza si ottiene con filtri esatti, non con una soglia; reranker e
giudice LLM sono esclusi per scelta.

## 5. Fedeltà della risposta (solo diagnostica)

| Controllo | Cosa segnala |
|---|---|
| `sources` | Solo le fonti **citate** nella risposta e mai da risultati da affinare |
| `citazioni_non_valide` | Citazioni "Località, Sezione" senza passaggio restituito |
| `dati_non_trovati` | Orari, prezzi, telefoni, anni, URL delle frasi citate che non compaiono nei passaggi |
| `fatti_critici_non_citati` | Orari, giorni, aperto/chiuso, gratuità, prezzi non copiati tra «» dal passaggio |

Le tre chiavi diagnostiche sono nel ritorno di `rispondi()` e nel log; non cambiano la risposta all'utente.

## 6. Numeri chiave (misure del 2026-12-11)

| Misura | Valore |
|---|---|
| Recupero sui casi di prova (`verifica_retrieval.py`) | hit@5 **94%** su 17 casi; controlli negativi 10/10 |
| Recupero con località e sezione (40 domande pertinenti) | hit@5 **100%** (78% senza filtri, 80% solo località) |
| Soglia 0,74, prova di tenuta | 11/20 pertinenti accettate; 4/19 estranee accettate (tutte "località valida, tema non turistico") → **non superata**: 0,74 è un segnale per affinare |
| `dati_non_trovati` su testi reali | 0/135 falsi allarmi; 132/135 valori alterati segnalati |
| `fatti_critici_non_citati` su testi reali | 0/16 falsi allarmi; 15/16 parafrasi segnalate |
| Test automatici | ingestione 65; server MCP 179 (+3 saltati); agente 174 (+21 saltati); uguali su Python 3.11 e 3.12 |

## 7. Limiti noti

- Domande su una località coperta ma con tema non turistico (es. "anagrafe di Udine") possono essere accettate.
- Il controllo di fedeltà non vede parafrasi senza parole critiche né frasi senza citazione; non blocca la risposta.
- Quanto il modello sceglie bene la sezione e rispetta la regola delle «» va misurato con l'agente reale (gg-5).
- Orari e prezzi sono quelli di Wikivoyage alla data dell'ingestione.
- Dopo una reindicizzazione va riavviato `mcp_server`; `--localita` ricrea la collezione con le sole località indicate.

## 8. Dove trovare cosa

| Documento | Ramo | Contenuto |
|---|---|---|
| `LEGGIMI-INTEGRAZIONE-RAG.txt` | `rag` | Riepilogo per i colleghi in testo semplice |
| `docs/INTEGRAZIONE-RAG.md` | `rag` | Azioni gg-1…gg-5 e Tom-1…Tom-5, contratto di `cerca_luoghi` e di `rispondi()` |
| `REPORT-D-R.md` | `rag` | Flusso domanda → risposta passo per passo, chi decide cosa, piano filtri, lacune |
| `docs/valutazione.md` | `rag` | Criteri delle prove, limiti noti |
| `ingestion/README.md` | `rag` | Come costruire l'indice e verificarlo |
| `mcp_server/README.md` | `rag-ricerca` | Variabili, formato del risultato, piano filtri |
| `docs/superpowers/` | `rag` | Specifica, piano di lavoro e script delle misure |

Codice: ingestione nel ramo `rag`; ricerca, server MCP e agente nel ramo `rag-ricerca` (un commit sopra `dev/gg`).
