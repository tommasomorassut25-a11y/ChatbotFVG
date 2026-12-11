# REPORT D/R — Decisioni sulla correttezza, dalla domanda alla risposta

Stato al 2026-12-11 (prima stesura 2026-12-02). Ricavato dal codice, non dalla documentazione:

- agente, server MCP e ricerca su Qdrant: ramo `rag-ricerca` (commit `546b8f4`, sopra `dev/gg` `5ed662b`);
  i riferimenti alle righe valgono per quel commit;
- ingestione e documenti: ramo `rag`;
- misure: 80 casi di `mcp_server/tests/casi_scala.json`, metà di taratura; la metà di tenuta è stata usata il 2026-12-11 per la prova di tenuta (§5).

## Legenda

| Simbolo | Significato |
|---|---|
| **[C]** | Decide il **codice**: regola deterministica, stesso input → stesso esito. |
| **[M]** | Decide il **modello** (LLM locale in LM Studio): giudizio probabilistico, può sbagliare. |
| **ATTIVO** | È nel codice (ramo `rag-ricerca`) e gira. |
| **DA FARE** | Concordato, assegnato a un collega (voce `gg-n` / `Tom-n` di `docs/INTEGRAZIONE-RAG.md`). |

Configurazione di riferimento (default in `backend/app/agent/config.py:90-100`): temperatura 0,2;
`AGENT_MAX_ITERATIONS=6`; `REVISORE_ATTIVO=true`; `MAX_REVISIONI=1`; `RIASSUNTO_ATTIVO=true`.

---

## 1. Mappa del flusso

```
 domanda dell'utente
        │
        ▼
 [0] rispondi()  ─────────────── errore tecnico ──────────────► risposta d'errore (error ≠ null)
        │
        ▼
 [1] nodo riassunto  (comprime la cronologia lunga)
        │
        ▼
 [2] nodo router  [M]  ──── "fuori" ────────────────────────────► [R1] testo fisso di rifiuto ──► FINE
        │           └──── server MCP giù + meteo/luoghi/distanze ► [R2] testo fisso "non disponibile" ► FINE
        ▼
 [3] nodo modello  [M]  decide: rispondere subito oppure chiamare strumenti (quali, con quali argomenti)
        │      ▲
        │      │ (ciclo, massimo 6 esecuzioni del nodo strumenti)
        ▼      │
 [4] nodo strumenti  → server MCP → [5] cerca_luoghi [C] (+ meteo, distanza)
        │
        ├── 6 esecuzioni raggiunte ───────────────────────────────► [R3] testo fisso "limite" ─┐
        ▼                                                                                     │
 [6] bozza di risposta del modello  [M]                                                       │
        │                                                                                     │
        ▼                                                                                     │
 [7] nodo revisore  [M]  ── "non coerente" (max 1 volta) ──► torna a [3] con l'indicazione    │
        │                                                                                     │
        ▼                                                                                     ▼
 [8] nodo pulizia [C]  → testo finale ──► [9] uscita: content, sources [C], tool_calls [C], error
```

---

## 2. Passo per passo

### [0] Ingresso: `rispondi()` — `backend/app/agent/agente.py:112-173` — ATTIVO

| Decisione | Chi | Regola | Esito |
|---|---|---|---|
| Si può eseguire? | [C] | Chiamata dentro un event loop attivo → errore (va chiamata da un endpoint `def`). | `error` = messaggio fisso |
| Il modello risponde? | [C] | Timeout, connessione rifiutata, HTTP 400 o altro codice → messaggi fissi distinti. | `error` = messaggio fisso |
| Errore imprevisto | [C] | All'utente solo il tipo dell'errore; il dettaglio va nel log. | `error` = "errore interno: <tipo>" |

Nessun giudizio sul contenuto: qui si decide solo se il sistema funziona.

### [1] Riassunto — `graph.py:209-240` — ATTIVO

| Decisione | Chi | Regola |
|---|---|---|
| Riassumere? | [C] | Solo se i messaggi superano `soglia_riassunto`; tiene interi gli ultimi `messaggi_recenti`, tagliando su un messaggio dell'utente. |
| Contenuto del riassunto | [M] | Preferenze, località, date convertite in calendario, meteo già ottenuto (`prompts.py:105-118`). |
| Se fallisce | [C] | Riassunto vuoto o errore → si usa la cronologia intera (nessuna perdita). |

Effetto sulla correttezza: indiretto. Un riassunto sbagliato (es. data convertita male) entra nel prompt dei passi successivi.

### [2] Router: la domanda è in ambito? — `graph.py:242-274`, `ambito.toml` — ATTIVO

| Decisione | Chi | Regola |
|---|---|---|
| Argomento | [M] | Uscita strutturata: `meteo`, `luoghi`, `itinerario`, `distanze`, `fuori`. Prompt: "Usa 'fuori' solo se la richiesta è chiaramente fuori ambito; **nel dubbio scegli un argomento di viaggio**". |
| Uscita non valida | [C] | Secondo tentativo: una parola, letta dal codice (accetta anche singolare/plurale). |
| Secondo tentativo fallito | [C] | Argomento vuoto → si prosegue **come in ambito**. |
| Instradamento | [C] | `fuori` → **[R1] rifiuto fisso** (nessuna chiamata al modello). Server MCP giù e argomento meteo/luoghi/distanze → **[R2] testo fisso**. Tutto il resto → modello. |

Il router **non** decide se una località è in FVG, **non** sceglie strumenti e **non** guarda la ricerca.
Per scelta di progetto sbaglia verso l'ambito: una domanda dubbia passa al modello, che ha una seconda difesa
nel prompt (`FRASE_FUORI_AMBITO`, `prompts.py:68-71`).

Conseguenza misurata nei casi di prova: "Orari dell'anagrafe del Comune di Udine" contiene una località FVG e può
passare come `luoghi`; il router non la ferma per costruzione.

### [3] Modello: rispondere o usare strumenti? — `graph.py:285-290`, `prompts.py:89-103` — ATTIVO

| Decisione | Chi | Regola |
|---|---|---|
| Chiamare uno strumento | [M] | Il modello vede le descrizioni degli strumenti e le 14 regole del prompt di sistema. |
| Argomenti di `cerca_luoghi` | [M] | Sceglie `query`, `localita`, `sezione` (facoltative) e `k` (default 5). **Nessun codice impone la località o la sezione.** |
| Dopo il modello | [C] | Ha chiesto strumenti → [4] (o [R3] se già 6 esecuzioni). Testo vuoto → [8]. Testo → [7] revisore (se attivo). |

Questo è il punto che pesa di più sulla precisione del recupero (misura, 40 pertinenti):

| Filtri passati dal modello | hit@5 |
|---|---|
| nessuno | 78% |
| solo località | 80% |
| località **e** sezione | **100%** |

### [4] Esecuzione degli strumenti — `graph.py:292-324` — ATTIVO

| Decisione | Chi | Regola |
|---|---|---|
| Strumento inesistente | [C] | Risultato d'errore `argomento_non_valido` con l'elenco degli strumenti, restituito al modello. |
| Argomenti rifiutati dal server | [C] | `argomento_non_valido` con il dettaglio. |
| Server caduto a metà | [C] | Esito `eccezione`: "Non riprovare con altri argomenti". |
| Risultato non leggibile | [C] | `risposta_non_valida` (`uscita.py:23-46`). |
| Cosa vede il modello | [C] | Il JSON del risultato; per `cerca_luoghi` ogni passaggio riceve `cita_come` = "Località, Sezione". |
| Cosa finisce nelle fonti | [C] | Solo i risultati di `cerca_luoghi` con esito `ok` (`risultati_cerca`). |
| Limite | [C] | Dopo 6 esecuzioni → **[R3] testo fisso** con l'elenco degli strumenti eseguiti e dei loro esiti. |

Nessun errore diventa un'eccezione per l'utente: ogni errore torna al modello come dato.

### [5] `cerca_luoghi`: cosa decide la ricerca

#### 5a. Scelta della ricerca — `mcp_server/mcp_server/server.py:80-106` — ATTIVO

| Condizione | Esito |
|---|---|
| `RICERCA_FINTA=1` (default di `.env.example`) | Ricerca finta (`ricerca.py`): dati di prova, **non** i documenti reali. |
| `RICERCA_FINTA=0` | `_ricerca_vera` → `ricerca_qdrant.cerca`: Wikivoyage indicizzato in Qdrant (verificato su Qdrant reale). |

#### 5b. Ricerca vera — `ricerca_qdrant.py:189-370` — ATTIVO

Tutte le decisioni sono **[C]**, in quest'ordine; la prima che scatta chiude la ricerca:

| # | Controllo | Esito se fallisce |
|---|---|---|
| 1 | `k` intero; oltre 10 → ridotto a 10, sotto 1 → portato a 1 (scritto in `messaggio`). | `argomento_non_valido` se non intero |
| 2 | `query` non vuota. | `argomento_non_valido` |
| 3 | `localita` riconosciuta (nome, titolo Wikivoyage o alias: "Cividale", "Lignano", "Duino"…). | `localita_non_coperta` + elenco delle 20 località |
| 4 | `sezione` riconosciuta ("Da vedere" = "Cosa vedere"). | `argomento_non_valido` + elenco delle sezioni |
| 5 | `tipo_documento`, `versione` validi (facoltativi). | `argomento_non_valido` |
| 6 | Embedding della query (LM Studio) e ricerca in Qdrant con i filtri **esatti** su località/sezione. | `ricerca_non_disponibile` (anche collezione assente) |
| 7 | Scarto dei passaggi con payload incompleto (testo, località, sezione, url). | passaggio scartato |
| 4b | Sezione che la località non ha (catalogo letto da Qdrant), controllata **prima** dell'embedding. | `nessun_risultato` + `filtri_proposti` |
| 8 | Scarto dei passaggi con punteggio < `RAG_SCORE_THRESHOLD` (0,5). | se non resta nulla → `nessun_risultato` |
| 9 | `affinamento`: accettato solo con località **e** sezione e `punteggio_massimo` ≥ `RAG_SOGLIA_ACCETTAZIONE` (0,74); altrimenti `necessario: true`, `motivo` e `filtri_proposti` (§5). | — |
| 10 | Ogni risultato (anche d'errore) porta `chiamata_id`, `eseguita_il`, `n_risultati`, `punteggio_massimo`. | — |

Cosa **non** decide la ricerca: se un passaggio risponde alla domanda. Il punteggio è la somiglianza coseno
tra domanda e testo, e le misure mostrano che non separa le domande pertinenti da quelle estranee:

| Gruppo (taratura) | Primo punteggio: min – max |
|---|---|
| Pertinenti | 0,678 – 0,834 |
| Estranee: fuori tema | 0,660 – 0,734 |
| Estranee: viaggio fuori corpus | 0,646 – 0,729 |
| Estranee: località valida, tema non turistico | 0,700 – **0,787** |

Margine (pertinente più bassa − estranea più alta) = **−0,109**. Nessuna soglia sul coseno separa i gruppi,
e nessuna misura derivata (distanza dal decimo, dalla media, query senza località, contrasto) porta il margine
sopra zero (migliore: −0,075). Quindi la soglia 0,5 è solo un pavimento: scarta i passaggi molto lontani,
non garantisce la pertinenza di quelli che restano.

### [6] Bozza della risposta — modello — ATTIVO

[M] Il modello scrive la risposta seguendo le regole del prompt (`prompts.py:8-82`), tra cui:

| Regola | Frase del prompt (sintesi) |
|---|---|
| Fonti | Informazioni sui luoghi **solo** dai risultati di `cerca_luoghi`, citando località e sezione. |
| Assenza di evidenze | "Se i risultati non contengono l'informazione richiesta, dillo chiaramente: non inventare nulla." |
| Orari, prezzi, recapiti | Solo se compaiono nei passaggi, avvisando che potrebbero non essere aggiornati; orari, giorni, aperto/chiuso, gratuità e prezzi **copiati tra «»** dal passaggio. |
| Errori degli strumenti | Località non coperta, meteo non disponibile, fuori regione: riferirli all'utente. |
| Chiarimento | Se mancano località o giorno: chiedere, elencando i candidati. |
| Ambito | Fuori tema: non rispondere nel merito (seconda difesa dopo il router). |

Queste regole sono **istruzioni**: il rispetto dipende dal modello. Tre di esse sono **controllate dopo**, in [9],
come diagnostica (citazioni, dati puntuali, fatti critici). Il giudizio "questo passaggio risponde alla domanda?"
resta [M], ma solo su risultati accettati dal piano filtri (§5).

### [7] Revisore — `graph.py:332-375` — ATTIVO

| Decisione | Chi | Regola |
|---|---|---|
| La bozza è coerente? | [M] | Riceve **solo** la domanda e la bozza (non i passaggi). Coerente = "copre tutte le parti della domanda e non devia dal tema". Prompt esplicito: "**Non verificare se i dati sono veri**". |
| Non coerente | [C] | Aggiunge un'indicazione e torna al modello: massimo `MAX_REVISIONI` = 1 riscrittura. |
| Uscita non valida | [C] | Secondo tentativo sì/no; se fallisce anche quello → **bozza approvata**. |
| Limite di revisioni raggiunto | [C] | Bozza accettata. |

Il revisore controlla **completezza e tema**, non la fedeltà ai documenti: una risposta che afferma cose non
presenti nei passaggi, ma che copre la domanda, passa.

### [8] Pulizia — `graph.py:376-398` — ATTIVO

[C] Toglie dalla cronologia le indicazioni del revisore e le bozze rifiutate. Se la riscrittura è vuota consegna
la bozza precedente; se è vuoto tutto, il testo fisso "Il modello non ha prodotto una risposta".

### [9] Uscita — `agente.py:159-173`, `uscita.py:59-269` — ATTIVO

| Campo | Chi | Contenuto |
|---|---|---|
| `content` | [M] (o testo fisso [C]) | La risposta. |
| `sources` | [C] | Fonti uniche (località, sezione, url) dei risultati `ok` di `cerca_luoghi` **citati nella risposta** e non da affinare, costruite dal codice e **mai dal testo del modello**. |
| `tool_calls` | [C] | `id`, `nome`, `argomenti`, `esito`, `durata_ms`, `eseguita_il`, `dettaglio` per ogni strumento eseguito. |
| `error` | [C] | `null`, oppure il messaggio d'errore tecnico. |
| `citazioni_non_valide` | [C] | Citazioni "Località, Sezione" senza passaggio restituito (diagnostica). |
| `dati_non_trovati` | [C] | Orari, prezzi, telefoni, anni, URL delle frasi citate assenti dai passaggi (diagnostica). |
| `fatti_critici_non_citati` | [C] | Citazioni «…» assenti dai passaggi e fatti critici fuori virgolette (diagnostica). |

Le tre chiavi diagnostiche non cambiano la risposta all'utente.

---

## 3. Chi garantisce cosa (riepilogo)

| Aspetto della correttezza | Garantito dal codice [C] | Affidato al modello [M] | Non controllato |
|---|---|---|---|
| Domanda fuori ambito | testo di rifiuto fisso, se il router dice `fuori` | classificazione del router; seconda difesa nel prompt | — |
| Località valida | sì (ricerca: elenco chiuso di 20 + alias) | scegliere di passarla | — |
| Sezione valida | sì (ricerca: elenco chiuso + alias) | scegliere di passarla | — |
| Passaggi dalla località/sezione giuste | sì, **se** i filtri sono passati | se non sono passati, conta solo la somiglianza | — |
| Passaggio pertinente alla domanda | in parte: accettato solo con località, sezione e ≥ 0,74 (§5) | sì, nella bozza [6] | gruppo C (località valida, tema non turistico) |
| Risposta fedele ai passaggi | in parte: citazioni, dati puntuali e fatti critici segnalati (diagnostica) | regola del prompt | parafrasi senza parole critiche, frasi senza citazione |
| Risposta completa rispetto alla domanda | no | revisore [7] | — |
| Fonti mostrate all'utente | sì, dal codice, solo se citate | — | — |
| Errori tecnici | sì, testi fissi | riferirli all'utente | — |

## 4. Tre esempi tracciati (con la ricerca vera collegata)

**A. "Dove si mangia a Venzone?"** (pertinente)
[2] router → `luoghi` [M] · [3] il modello chiama `cerca_luoghi(query, localita="Venzone", sezione=?)` [M] ·
[5] con la sezione "Dove mangiare" la fonte giusta è certa nei primi 5 [C]; senza sezione, P22 è tra i casi
mancati nei primi 5 (misura) · [6] bozza con citazione [M] · [7] revisore: copre la domanda → approvata [M] ·
[9] fonti dal codice [C].

**B. "Orari dell'anagrafe del Comune di Udine"** (estranea, località valida)
[2] probabile `luoghi` (nel dubbio, viaggio) [M] · [5] ricerca senza sezione: 0,787 su "Udine › Cosa vedere" →
`affinamento.necessario` (`senza_sezione`) con le sezioni di Udine [C] · [3] il modello affina una volta [M]: se
sceglie una sezione e il punteggio resta ≥ 0,74 il risultato è accettato (limite noto, gruppo C) · [6] il modello
deve accorgersi che i passaggi non parlano dell'anagrafe [M] · [9] `sources` solo se cita, e mai da risultati da
affinare [C].

**C. "Come si installa Python su Windows?"** (fuori ambito)
[2] router → `fuori` [M] (simile all'esempio fuori ambito sulla programmazione) · [R1] rifiuto fisso [C] → fine.
Se il router sbagliasse, resterebbe la regola `FRASE_FUORI_AMBITO` nel prompt [M].

## 5. Piano filtri — APPROVATO il 2026-12-11 (variante A)

Variante A: filtri solo località → sezione; la sottosezione non è un filtro (presente in 104/300 punti, resta
informativa nel risultato). Catalogo (località → sezioni con almeno un punto) ricavato **da Qdrant** dal server MCP al primo uso e tenuto in
memoria (decisione 2026-12-11, opzione A): nessun file `filtri.json`, nessuna modifica all'immagine del collega.
Contratto con gg e Tom: in `docs/INTEGRAZIONE-RAG.md` (gg-2 `filtri_proposti` in `rispondi()`, gg-3 massimo un
affinamento nel codice, Tom-2 filtri cliccabili): **DA FARE**.

Obiettivo: arrivare alla risposta **esatta**, se è presente, usando i filtri invece della somiglianza.

| # | Passo | Chi |
|---|---|---|
| P1 | Ricerca senza sezione → mai accettata direttamente: il risultato porta `affinamento.necessario = true` e le sezioni disponibili per quella località (dal catalogo ricavato da Qdrant, solo voci non vuote). | [C] |
| P2 | Ricerca con sezione: se `punteggio_massimo` ≥ 0,74 → risultato accettato; sotto 0,74 → da affinare (o P4 se l'affinamento è già stato fatto); sotto 0,5 → scartato (pavimento). | [C] |
| P3 | Il modello sceglie una sezione dall'elenco e ripete la ricerca **una sola volta**. | [M] |
| P4 | Se ancora non può rispondere (sezione assente, nessuna adatta, passaggi che non rispondono) → dichiara cosa non ha trovato e **propone all'utente i filtri** (località → sezione) come scelte cliccabili. | [M] per il giudizio, [C] per l'elenco |
| P5 | La scelta dell'utente arriva con il messaggio successivo e passa allo strumento invariata; vince su quella dedotta dal modello. | [C] |

**Soglia decisa il 2026-12-11 (opzione C): 0,74, valida solo con sezione indicata.** Sostituisce lo 0,80
proposto il 2026-12-02. Simulazione sulla metà di taratura (top1):

| Regime | Soglia | Pertinenti accettate (20) | Estranee accettate |
|---|---|---|---|
| Senza filtri | 0,80 | 3 | 0/21 |
| Senza filtri | 0,74 | 16 (20% perse) | **4/21**, tutte gruppo C (E26 0,787, E32 0,765, E38 0,746, E30 0,744) |
| Località + sezione | 0,74 | 15 (le altre 5 da affinare, non perse) | — (estranee non misurate con sezione) |

Perché solo con sezione: senza sezione 0,74 lascia passare il gruppo C (località valida, tema non turistico);
come pavimento (scarto sotto 0,74) perderebbe il 20–25% delle pertinenti, oltre la tolleranza del 10%.
Costo: ogni domanda senza sezione richiede un affinamento.

**Prova di tenuta (2026-12-11): non superata.** Criteri fissati prima: 0 estranee accettate nel caso peggiore
(località e sezione del primo risultato senza filtri) e almeno 13/20 pertinenti accettate.

| Metà | Pertinenti accettate | Estranee accettate (caso peggiore) |
|---|---|---|
| Taratura | 15/20 | 4/21 (tutte gruppo C) |
| Tenuta | **11/20** | **4/19** (tutte gruppo C) |

Lo 0,74 resta un **segnale per affinare**, non una garanzia di pertinenza: il gruppo C (località valida, tema non
turistico) non si separa con la somiglianza. La variante "nome della località aggiunto alla query" è stata tolta: nel
caso peggiore portava le estranee accettate a 16/21 e 11/19.

Ancora da misurare (prove reali, gg-5): precisione con cui il modello sceglie la sezione (incognita principale) e
rispetto del limite di un affinamento finché gg-3 non lo impone nel codice.

## 6. Lacune — stato al 2026-12-11

Le modifiche ai file dei colleghi (server MCP e agente) sono nel commit `546b8f4` del ramo `rag-ricerca`, costruito
sopra `dev/gg`: gg lo unisce con un avanzamento diretto (gg-1).

| # | Lacuna | Stato | Come |
|---|---|---|---|
| 1 | Fedeltà ai documenti non verificata | **Parziale** | 6a: `citazioni_non_valide` segnala le citazioni "Località, Sezione" senza passaggio restituito. Opzione 1: `dati_non_trovati` segnala orari, prezzi, telefoni, anni e URL delle frasi citate che non compaiono nei passaggi (prova su testi reali: 0 falsi allarmi su 135 dati, 132/135 dati alterati segnalati; i 3 mancati sono anni presenti altrove nei passaggi). Opzione B (significato): orari, giorni, aperto/chiuso, gratuità e prezzi vanno copiati tra «» dal passaggio (regola nel prompt e nella descrizione dello strumento); `fatti_critici_non_citati` segnala le citazioni testuali assenti dai passaggi e i fatti critici scritti fuori virgolette (prova su testi reali: 0/16 falsi allarmi, 15/16 parafrasi segnalate). Tutti solo diagnostica, regole esatte. Limiti noti: parafrasi senza parole critiche ("il martedì si può visitare"), frasi senza citazione, rispetto della regola da parte del modello (da misurare con l'agente reale). |
| 2 | Pertinenza decisa solo dal modello | **Ridotta** | Piano filtri nel codice (`affinamento`): accettato solo con località e sezione e punteggio ≥ 0,74; altrimenti un affinamento e il reindirizzamento ai filtri. Limite: il gruppo C non si separa con la somiglianza (prova di tenuta: 4/19 estranee accettate nel caso peggiore). |
| 3 | Fonti trovate, non usate | **Chiusa** | 5a: fonti solo se citate nella risposta; 5b: nessuna fonte da risultati da affinare (`uscita.raccogli_fonti`). |
| 4 | Filtri facoltativi | **Chiusa** | Senza località e sezione il risultato non è mai accettato: il modello deve affinare con `filtri_proposti` (catalogo da Qdrant). |
| 5 | Ricerca vera non collegata | **Chiusa** | `_ricerca_vera` chiama `ricerca_qdrant.cerca` (Task 12, verificato su Qdrant reale). |
| 6 | Descrizione dello strumento non aggiornata | **Chiusa** | Nuova descrizione di `cerca_luoghi` in `server.py` (12c): domanda completa con la località, un affinamento, reindirizzamento, scelta dell'utente che vince. |

