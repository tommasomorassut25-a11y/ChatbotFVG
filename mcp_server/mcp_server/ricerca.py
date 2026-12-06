# La ricerca su Qdrant di Marco va in un file a parte (es. ricerca_qdrant.py) con la stessa firma di cerca(),
# chiamata da _ricerca_vera in server.py: questo file resta per i test e per RICERCA_FINTA=1.
# Ricerca FINTA per lo strumento cerca_luoghi: pochi passaggi fissi, segnati "[DATO DI PROVA]",
# filtrati in memoria. Formato del risultato: quello del README più il campo `messaggio`.
from mcp_server.errori import (
    ARGOMENTO_NON_VALIDO,
    LOCALITA_NON_COPERTA,
    NESSUN_RISULTATO,
    ErroreStrumento,
    risultato_errore,
)
from mcp_server.geocoding import normalizza

# Le 20 località del corpus Wikivoyage concordato nel README
LOCALITA_CORPUS: tuple[str, ...] = (
    "Trieste", "Udine", "Pordenone", "Gorizia", "Cividale del Friuli", "Aquileia", "Grado",
    "Lignano Sabbiadoro", "Palmanova", "San Daniele del Friuli", "Venzone", "Gemona del Friuli",
    "Tarvisio", "Sauris", "Spilimbergo", "Sacile", "Duino-Aurisina", "Muggia", "Tolmezzo",
    "Valvasone Arzene",
)

# Nomi brevi che non sono l'inizio del nome ufficiale: nome normalizzato → nome del corpus
ALIAS = {"aurisina": "Duino-Aurisina", "arzene": "Valvasone Arzene"}


def localita_canonica(localita: str) -> str | None:
    # Nome del corpus corrispondente a `localita` (esatto, alias o inizio univoco); None se non coperta
    chiave = normalizza(localita)
    per_nome = {normalizza(l): l for l in LOCALITA_CORPUS}
    if chiave in per_nome:
        return per_nome[chiave]
    if chiave in ALIAS:
        return ALIAS[chiave]
    # "Cividale" → "Cividale del Friuli": solo se una sola località inizia così
    iniziano = [l for n, l in per_nome.items() if n.startswith(chiave + " ")]
    return iniziano[0] if len(iniziano) == 1 else None


# Limiti ammessi per k (numero di passaggi restituiti)
K_MIN, K_MAX = 1, 10


def _url(localita: str) -> str:
    # URL della pagina Wikivoyage in italiano della località
    return "https://it.wikivoyage.org/wiki/" + localita.replace(" ", "_")


# Passaggi finti: (località, sezione, testo). Non sono dati reali verificati.
_PASSAGGI = [
    ("Cividale del Friuli", "Cosa vedere",
     "[DATO DI PROVA] Il Tempietto Longobardo e il Ponte del Diavolo sul Natisone sono i luoghi "
     "più visitati del centro storico."),
    ("Cividale del Friuli", "Dove mangiare",
     "[DATO DI PROVA] Nel centro storico ci sono osterie e un ristorante con piatti tipici delle "
     "Valli del Natisone, come la gubana."),
    ("Grado", "Cosa vedere",
     "[DATO DI PROVA] Il centro storico con la basilica di Sant'Eufemia e i mosaici paleocristiani "
     "si visita a piedi in un'ora."),
    ("Grado", "Dove mangiare",
     "[DATO DI PROVA] Sul lungomare e in centro si trovano trattorie e un ristorante di pesce con "
     "il boreto alla graisana."),
    ("Aquileia", "Cosa vedere",
     "[DATO DI PROVA] La basilica patriarcale conserva un grande pavimento a mosaici del IV secolo; "
     "vicino ci sono gli scavi del porto romano."),
]


def _punteggio(query: str, testo: str) -> float:
    # Quota delle parole della query presenti nel testo (0–1), confronto normalizzato
    parole = set(normalizza(query).split())
    if not parole:
        return 0.0
    nel_testo = set(normalizza(testo).replace(",", " ").replace(".", " ").replace(";", " ").split())
    return round(len(parole & nel_testo) / len(parole), 2)


def cerca(query: str, localita: str, sezione: str, k: int) -> dict:
    # Restituisce i k passaggi più pertinenti, filtrati per località e sezione; mai eccezioni
    try:
        if not isinstance(k, int) or not K_MIN <= k <= K_MAX:
            raise ErroreStrumento(ARGOMENTO_NON_VALIDO, f"k deve essere tra {K_MIN} e {K_MAX} (ricevuto {k}).")

        filtro_localita = ""
        if (localita or "").strip():
            canonica = localita_canonica(localita)
            if canonica is None:
                raise ErroreStrumento(
                    LOCALITA_NON_COPERTA,
                    f"La località '{localita}' non è coperta dai documenti disponibili.",
                )
            filtro_localita = normalizza(canonica)  # si filtra sul nome ufficiale del corpus

        filtro_sezione = normalizza(sezione or "")
        passaggi = [
            {"testo": t, "localita": l, "sezione": s, "url": _url(l), "punteggio": _punteggio(query, t)}
            for l, s, t in _PASSAGGI
            if (not filtro_localita or normalizza(l) == filtro_localita)
            and (not filtro_sezione or normalizza(s) == filtro_sezione)
        ]
        if not passaggi:
            raise ErroreStrumento(NESSUN_RISULTATO, "Nessun passaggio trovato nei documenti per questa richiesta.")

        # ordinamento stabile per punteggio decrescente, poi primi k
        passaggi.sort(key=lambda p: p["punteggio"], reverse=True)
        return {"risultati": passaggi[:k], "errore": None, "messaggio": None}
    except ErroreStrumento as e:
        return {"risultati": [], **risultato_errore(e)}
