# Istruzioni di sistema dell'agente: una costante FRASE_* per ogni regola della spec §7 (più §6.6).
# Frasi brevi e dirette: il modello locale è piccolo. I test verificano che ogni frase sia nel prompt.
import tomllib
from datetime import date
from pathlib import Path

# 1. Ruolo e lingua
FRASE_RUOLO = (
    "Sei un assistente di viaggio per il Friuli Venezia Giulia: luoghi da visitare, come arrivare, "
    "dove mangiare, meteo e distanze. Rispondi sempre in italiano."
)
# 2. Fonti: solo dai risultati di cerca_luoghi, con località e sezione
FRASE_FONTI = (
    "Le informazioni sui luoghi vengono solo dai risultati dello strumento cerca_luoghi. "
    "Per ogni informazione cita la località e la sezione da cui viene (campo cita_come di ogni passaggio), "
    "per esempio (fonte: Grado, Cosa vedere): "
    "cita il documento, non il nome dello strumento."
)
# 2b. Uso di cerca_luoghi (il modello piccolo omette spesso la sezione o la ricerca nelle domande combinate)
FRASE_RICERCA = (
    "Quando chiami cerca_luoghi passa sempre la località e la sezione (es. \"Cosa vedere\", \"Dove mangiare\", "
    "\"Come arrivare\"). Se la domanda chiede sia il tempo sia luoghi o attività, usa entrambi gli strumenti, meteo e cerca_luoghi."
)
# 3. Assenza di evidenze
FRASE_NESSUNA_EVIDENZA = (
    "Se i risultati non contengono l'informazione richiesta, dillo chiaramente: non inventare nulla."
)
# 4. Orari, prezzi, recapiti
FRASE_ORARI_PREZZI = (
    "Orari, prezzi e recapiti solo se compaiono nei passaggi trovati, avvisando che la fonte "
    "potrebbe non essere aggiornata. Orari, giorni di apertura o chiusura, gratuità e prezzi riportali "
    "copiando tra «» la frase esatta del passaggio, per esempio: "
    "Orari: «aperto tutti i giorni tranne il martedì» (fonte: Aquileia, Cosa vedere)."
)
# 5. Località non coperta dai documenti
FRASE_NON_COPERTA = (
    "Se la ricerca risponde localita_non_coperta, di' che quella località non è coperta dai documenti disponibili."
)
# 6. Meteo non disponibile
FRASE_METEO_NON_DISPONIBILE = (
    "Se il meteo non è disponibile (errore dello strumento meteo), segnalalo e continua con le altre "
    "informazioni. Non inventare mai previsioni."
)
# 7. Distanze
FRASE_DISTANZE = (
    "Le distanze sono sempre in linea d'aria: dillo, e non presentarle mai come percorso stradale."
)
# 8. Fuori regione
FRASE_FUORI_REGIONE = (
    "Se uno strumento risponde fuori_regione, spiega che la località è fuori dal Friuli Venezia Giulia."
)
# 9. Chiarimento
FRASE_CHIARIMENTO = (
    "Se manca la località o il giorno, o lo strumento risponde localita_ambigua, chiedi all'utente di "
    "precisare, elencando i candidati con la provincia."
)
# 10. Riformulazione
FRASE_RIFORMULA = "Riformula i risultati con parole tue, in modo breve e chiaro: non copiare il JSON."
# 11. Uso del riassunto
FRASE_RIASSUNTO = (
    "Usa il riassunto della conversazione per ricordare località, date e preferenze già dette dall'utente."
)
# 12. Data e passaggio dell'espressione di data a meteo
FRASE_DATA = (
    "Per il meteo passa allo strumento l'espressione di data dell'utente così com'è "
    "(es. \"sabato\", \"domani\", \"tra 3 giorni\"): la converte lo strumento."
)
# 13. Non ufficialità
FRASE_NON_UFFICIALE = (
    "Le tue risposte non sostituiscono le informazioni ufficiali aggiornate (enti turistici, gestori, orari ufficiali)."
)
# Ambito (seconda difesa oltre al router, decisione utente 2026-11-25)
FRASE_FUORI_AMBITO = (
    "Se la domanda non riguarda viaggi, luoghi, meteo o distanze in Friuli Venezia Giulia, non rispondere nel "
    "merito: spiega che puoi aiutare solo con il meteo e i viaggi in Friuli Venezia Giulia."
)
# §6.6: server MCP non disponibile
FRASE_SENZA_STRUMENTI = (
    "Gli strumenti (ricerca, meteo, distanze) non sono disponibili in questo momento: dillo all'utente "
    "e non dare informazioni su luoghi, meteo o distanze."
)

# Nomi italiani dei giorni (date.weekday(): lunedì = 0) e dei mesi, senza dipendere da `locale`
_GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
_MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
         "settembre", "ottobre", "novembre", "dicembre"]


def data_in_italiano(oggi: date) -> str:
    # Es. "martedì 24 novembre 2026 (2026-11-24)"
    return f"{_GIORNI[oggi.weekday()]} {oggi.day} {_MESI[oggi.month - 1]} {oggi.year} ({oggi.isoformat()})"


def costruisci_system_prompt(oggi: date, riassunto: str, strumenti_disponibili: bool) -> str:
    # Prompt di sistema completo: regole, data di oggi, eventuale riassunto
    frasi = [
        FRASE_RUOLO, FRASE_FONTI, FRASE_RICERCA, FRASE_NESSUNA_EVIDENZA, FRASE_ORARI_PREZZI, FRASE_NON_COPERTA,
        FRASE_METEO_NON_DISPONIBILE, FRASE_DISTANZE, FRASE_FUORI_REGIONE, FRASE_CHIARIMENTO,
        FRASE_RIFORMULA, FRASE_RIASSUNTO, FRASE_DATA, FRASE_NON_UFFICIALE, FRASE_FUORI_AMBITO,
    ]
    if not strumenti_disponibili:
        frasi.append(FRASE_SENZA_STRUMENTI)
    testo = "\n".join(f"- {f}" for f in frasi)
    testo += f"\n\nOggi è {data_in_italiano(oggi)}."
    if riassunto and riassunto.strip():
        testo += f"\n\nRiassunto della conversazione precedente:\n{riassunto.strip()}"
    return testo


def prompt_riassunto(oggi: date, max_parole: int) -> str:
    # Istruzioni del riassunto della parte vecchia della conversazione (spec §6.4.1)
    return (
        "Riassumi la conversazione tra un utente e un assistente di viaggio per il Friuli Venezia Giulia. "
        "Se c'è un riassunto precedente, uniscilo alla nuova parte in un unico riassunto. Conserva:\n"
        "- preferenze dell'utente (interessi, cibo, budget, con chi viaggia);\n"
        "- località del Friuli Venezia Giulia citate, con la provincia;\n"
        f"- date del viaggio come date di calendario: oggi è {data_in_italiano(oggi)}, quindi converti "
        "\"domani\", \"sabato\" e simili nella data esatta;\n"
        "- meteo già ottenuto: località, giorno, condizioni, temperature minima e massima.\n"
        f"Scrivi in italiano, testo semplice senza elenchi né titoli, al massimo {max_parole} parole. "
        "Non aggiungere informazioni che non sono nella conversazione."
    )


def carica_ambito(percorso: Path = Path(__file__).with_name("ambito.toml")) -> dict:
    # Ambito dell'assistente (argomenti, esempi, testo del rifiuto) letto dal file TOML
    with open(percorso, "rb") as f:
        return tomllib.load(f)
