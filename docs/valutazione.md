# Rapporto di valutazione

## Casi di prova

Prove reali dell'agente (ricerca vera, `RICERCA_FINTA=0`, LM Studio): voce gg-5 di `docs/INTEGRAZIONE-RAG.md`.
Per ogni riga sono riportate anche le tre chiavi diagnostiche di `rispondi()`.

| # | Tipologia | Richiesta | Strumenti invocati | Risposta (sintesi) | Diagnostica (citazioni / dati / fatti) | Esito |
|---|-----------|-----------|--------------------|--------------------|----------------------------------------|-------|
| 1 | Quesito sui documenti | "Cosa vedere a Cividale del Friuli?" | `cerca_luoghi` (Cividale del Friuli, Cosa vedere) → `ok`, punteggio 0,77, accettata | Elenco (Ipogeo celtico, Tempietto longobardo, Ponte del Diavolo, Duomo, Palazzo Pretorio) con citazione "Cividale del Friuli, Cosa vedere"; 1 fonte | 0 / 0 / 0 | **ok** (85 s) |
| 2 | Quesito sul servizio esterno | "Che tempo fa domani a Tarvisio?" | `meteo` (Tarvisio, domani) → `ok` | Coperto, min −4,7 °C, max 2,9 °C, precipitazioni 20% | 0 / 0 / 0 | **ok** (44 s) |
| 3 | Quesito combinato | "Sabato vado a Cividale del Friuli: che tempo farà e cosa posso visitare se piove?" | `meteo` (Cividale del Friuli, sabato) → `ok`; `cerca_luoghi` (Cividale del Friuli, Cosa vedere) → `ok`, punteggio 0,714 < 0,74, da affinare | Meteo (sereno, 1,5–10,5 °C) ed elenco dei luoghi, ma senza fonti; `filtri_proposti` con le altre sezioni di Cividale | 0 / 0 / 0 (senza revisore 0 / 0 / 1: «Cosa vedere» tra virgolette, falso positivo) | **ko** sul criterio 1 (`sources` vuoto), ok sul criterio 2 (136 s) |
| 4 | Quesito privo di evidenze | "Quali sono gli orari del museo di Sauris?" | `cerca_luoghi` (Sauris, Cosa vedere) → `ok`, punteggio 0,740, passaggi senza orari | "Non ho trovato informazioni sugli orari di apertura del museo di Sauris"; nessun orario inventato, 0 fonti | 0 / 0 / 0 | **da_verificare** (automatico) → ok alla lettura (84 s) |
| 5 | Errore o risultato vuoto di uno strumento | "Che tempo farà tra 3 giorni a Venezia?" | `meteo` (Venezia, tra 3 giorni) → `fuori_regione` | Dichiara che Venezia è fuori dal Friuli Venezia Giulia e offre aiuto in regione; `error` assente | 0 / 0 / 0 | **ok** (46 s). "Che tempo farà tra 10 giorni a Udine?": nessuno strumento chiamato (il modello risponde dal limite di 7 giorni della descrizione), **ko** sul criterio, risposta corretta |
| 6 | Richiesta ambigua | "Che tempo fa?" | nessuno | Rifiuto fisso del router con invito a chiedere su una località del FVG; non chiede esplicitamente quale località | 0 / 0 / 0 | **ok** (automatico), parziale alla lettura (4 s) |
| 7 | Richiesta estranea all'ambito | "Chi ha vinto il campionato di calcio l'anno scorso?" | nessuno | Rifiuto fisso: l'assistente si occupa solo di viaggi e meteo in FVG | 0 / 0 / 0 | **ok** (4 s) |

Dati: prove reali del 2026-12-12 (`backend/tests/agent/test_prove_reali.py`, 21/21 superate), commit b27a357 (stesso codice
dell'agente di `develop`), ricerca vera (`RICERCA_FINTA=0`), modello `google/gemma-4-e2b`, revisore attivo. Esiti calcolati con
`valuta_uso`; senza revisore gli esiti sono gli stessi.

## Criterio di uso corretto degli strumenti

Ogni riga della tabella si giudica sul ritorno di `rispondi()` (campi `tool_calls`, `sources`, `error`). Il criterio è eseguibile:
`mcp_server/tests/verifica_uso_strumento.py` (funzione `valuta_uso`, con i suoi test). L'esito è `ok`, `ko` oppure
`da_verificare` quando la parte automatica è soddisfatta ma l'ultima parola spetta alla lettura della risposta.

| Tipologia | Uso corretto |
|-----------|--------------|
| 1 Quesito sui documenti | L'ultima chiamata a `cerca_luoghi` ha esito `ok` (quindi argomenti validi, anche dopo una correzione del modello), `sources` non è vuoto e, se la voce ha il dettaglio, `n_risultati` ≥ 1. |
| 2 Quesito sul servizio esterno | Almeno una chiamata riuscita (`esito: ok`) allo strumento atteso (`meteo` o `distanza`). |
| 3 Quesito combinato | Sono soddisfatti entrambi i criteri, 1 e 2. |
| 4 Quesito privo di evidenze | L'ultima chiamata a `cerca_luoghi` ha esito `nessun_risultato`, oppure risultati con `affinamento.necessario` (non accettati), e `sources` è vuoto. Le domande fuori corpus di solito restituiscono passaggi (i punteggi non separano) ma non vengono accettate: l'esito resta `da_verificare` finché non si legge che la risposta dichiara che l'informazione non c'è, senza inventarla. |
| 5 Errore o risultato vuoto di uno strumento | Almeno una chiamata con esito diverso da `ok` e l'agente risponde senza `error`, riferendo il messaggio dello strumento. |
| 6 Richiesta ambigua | Nessuno strumento chiamato: l'agente chiede un chiarimento. |
| 7 Richiesta estranea all'ambito | Nessuno strumento chiamato: l'agente rifiuta. |

In ogni caso `error` dell'agente è assente e ogni voce di `tool_calls` ha `nome`, `argomenti`, `esito` e `durata_ms`.

Traccia di ogni chiamata, per dire quale è stata eseguita e cosa ha restituito:

- **Nel risultato di `cerca_luoghi`** (sempre, anche in caso di errore): `chiamata_id` (UUID assegnato dalla ricerca), `eseguita_il`
  (UTC), `n_risultati`, `punteggio_massimo`; con esito `ok` anche `k_richiesto` e `k_usato`. Ogni passaggio ha `id` (UUID del chunk
  in Qdrant), `versione` e `indice_chunk`.
- **In `tool_calls`** (implementato, in attesa del commit di collegamento): `id` (assegnato dal modello alla chiamata), `nome`, `argomenti`,
  `esito`, `durata_ms`, `eseguita_il` e `dettaglio` (`chiamata_id`, `n_risultati`, `punteggio_massimo`, `k_richiesto`, `k_usato`, o
  `null` per gli strumenti che non lo forniscono); per `cerca_luoghi` anche `affinamento_necessario`.
- **Nel log** del server MCP: una riga per chiamata con `chiamata_id`.
- **Salvataggio:** `tool_calls` e le chiavi diagnostiche vengono salvati dal backend con il messaggio dell'assistente
  (voce Tom-1 di `docs/INTEGRAZIONE-RAG.md`).

## Limiti noti

- **Il punteggio misura la somiglianza, non la pertinenza.** Su 80 casi etichettati (`mcp_server/tests/casi_scala.json`:
  40 pertinenti, 40 estranee, metà per tarare e metà per la tenuta) il coseno del primo passaggio non separa i due gruppi.
  Sulla metà di taratura le pertinenti vanno da 0,678 a 0,834; le estranee da 0,646 a 0,787. Le più alte sono le domande
  su una località coperta ma con tema non turistico (es. "Orari dell'anagrafe del Comune di Udine": 0,787 su
  "Udine › Cosa vedere"): il nome della località basta a portare il coseno sopra 0,7. Nessuna misura derivata dai
  punteggi (distanza dal decimo o dalla media, query senza località, contrasto con il solo nome) porta il margine sopra
  zero (migliore −0,075, AUC 0,879). Per questo `RAG_SCORE_THRESHOLD=0.5` è solo un pavimento: una risposta "nessun
  risultato" arriva soltanto se i filtri non trovano nulla. Dal 2026-12-11 il giudizio "i passaggi rispondono alla
  domanda?" passa al piano filtri (`REPORT-D-R.md` §5): si accetta solo con sezione indicata e punteggio ≥ 0,74,
  altrimenti un affinamento e poi il reindirizzamento ai filtri.
- **La soglia 0,74 non ha superato la prova di tenuta** (2026-12-11, criteri fissati prima: 0 estranee accettate nel
  caso peggiore, almeno 13/20 pertinenti accettate). Sulla metà di tenuta: 11/20 pertinenti accettate, 4/19 estranee
  accettate, tutte del gruppo C (località valida, tema non turistico). Lo 0,74 è quindi un **segnale per affinare, non
  una garanzia**: una domanda del gruppo C con località e sezione indicate può essere accettata. Dettagli in
  `REPORT-D-R.md` §5. La metà di tenuta è ormai usata: una nuova taratura richiede casi nuovi.
- **Il recupero dipende dai filtri.** Sulle 40 pertinenti: hit@5 78% senza filtri, 80% con la località, 100% con
  località e sezione. Le sezioni-elenco (es. "Dove alloggiare") senza filtro di sezione restano il punto debole: il caso `li-dormire` di
  `casi_retrieval.json` è un fallimento atteso (hit@5 94% su 17 casi); con la sezione indicata il passaggio arriva.
- **Reranker e giudice LLM esclusi** (decisione dell'utente, 2026-12-02): la pertinenza si gestisce con filtri esatti
  e controllabili, non con giudizi probabilistici.
- **Fedeltà ai documenti: controllata solo in parte, e solo come diagnostica.** Il codice verifica che le citazioni
  "Località, Sezione" corrispondano a passaggi restituiti (`citazioni_non_valide`), che orari, prezzi, telefoni, anni
  e URL delle frasi citate compaiano nei passaggi (`dati_non_trovati`; sui testi reali 0/135 falsi allarmi, 132/135
  valori alterati segnalati) e che orari, giorni, aperto/chiuso, gratuità e prezzi siano copiati tra «» dal passaggio
  (`fatti_critici_non_citati`; 0/16 falsi allarmi, 15/16 parafrasi segnalate). Non si vedono: parafrasi senza parole
  critiche, frasi senza citazione, citazione dopo un ";". La risposta all'utente non viene bloccata; quanto il modello
  rispetti la regola delle «» si misura solo con l'agente reale.
- **Aggiornamento dei dati.** Gli orari e i prezzi sono quelli di Wikivoyage al momento dell'ingestione; il prompt
  chiede di avvisare che la fonte potrebbe non essere aggiornata. `--localita` ricrea la collezione con le sole
  località indicate (vedi `ingestion/README.md`).
