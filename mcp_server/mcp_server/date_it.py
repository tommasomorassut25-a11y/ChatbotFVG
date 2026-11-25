# Interpretazione delle date scritte in italiano per lo strumento meteo.
# Non controlla passato e orizzonte: lo fa meteo dopo l'interpretazione.
import re
import unicodedata
from datetime import date, timedelta

from mcp_server.errori import DATA_NON_VALIDA, ErroreStrumento

# Giorni della settimana senza accenti, nell'ordine di date.weekday() (lunedì = 0)
_GIORNI = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]

# Mesi italiani con il loro numero
_MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}

# Espressioni relative fisse: scostamento in giorni da oggi
_RELATIVE = {"oggi": 0, "domani": 1, "dopodomani": 2}

# "tra 3 giorni", "fra 1 giorno": solo interi non negativi
_TRA_N = re.compile(r"(?:tra|fra) (\d+) giorn[oi]")

# "15 dicembre": giorno numerico e nome del mese
_GIORNO_MESE = re.compile(r"(\d{1,2}) ([a-z]+)")


def _normalizza(testo: str) -> str:
    # Minuscolo, spazi esterni tolti, spazi interni compressi, accenti rimossi
    testo = unicodedata.normalize("NFKD", testo.strip().lower())
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    return " ".join(testo.split())


def _errore(testo: str) -> ErroreStrumento:
    # Errore unico per ogni testo non riconosciuto o data impossibile
    return ErroreStrumento(
        DATA_NON_VALIDA,
        f"Data non riconosciuta: '{testo}'. Usare AAAA-MM-GG, 'oggi', 'domani', "
        "un giorno della settimana, 'tra N giorni' o '15 dicembre'.",
    )


def interpreta_data(testo: str, oggi: date) -> date:
    # Converte il testo in una data; solleva ErroreStrumento(data_non_valida) se non riconosciuto
    t = _normalizza(testo)

    # oggi / domani / dopodomani
    if t in _RELATIVE:
        return oggi + timedelta(days=_RELATIVE[t])

    # giorno della settimana: oggi se coincide, altrimenti il prossimo
    if t in _GIORNI:
        avanti = (_GIORNI.index(t) - oggi.weekday()) % 7
        return oggi + timedelta(days=avanti)

    # tra/fra N giorni = oggi + N
    m = _TRA_N.fullmatch(t)
    if m:
        return oggi + timedelta(days=int(m.group(1)))

    # "<giorno> <mese>": anno corrente, o successivo se la data è già passata
    m = _GIORNO_MESE.fullmatch(t)
    if m and m.group(2) in _MESI:
        giorno, mese = int(m.group(1)), _MESI[m.group(2)]
        try:
            d = date(oggi.year, mese, giorno)
            if d < oggi:
                d = date(oggi.year + 1, mese, giorno)
        except ValueError:
            # giorno inesistente nel mese, es. 31 febbraio
            raise _errore(testo) from None
        return d

    # formato ISO AAAA-MM-GG
    try:
        return date.fromisoformat(t)
    except ValueError:
        raise _errore(testo) from None
