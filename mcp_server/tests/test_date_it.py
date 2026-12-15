# Test dell'interpretazione delle date in italiano (date_it.interpreta_data).
from datetime import date

import pytest

from mcp_server.date_it import interpreta_data
from mcp_server.errori import ErroreStrumento

# Oggi fisso per test ripetibili: martedì 24 novembre 2026
OGGI = date(2026, 11, 24)


@pytest.mark.parametrize("testo,atteso", [
    ("oggi", date(2026, 11, 24)), ("Domani", date(2026, 11, 25)),
    ("dopodomani", date(2026, 11, 26)), ("sabato", date(2026, 11, 28)),
    ("tra 3 giorni", date(2026, 11, 27)), ("fra 1 giorno", date(2026, 11, 25)),
    ("15 dicembre", date(2026, 12, 15)), ("15 novembre", date(2027, 11, 15)),
    ("2026-11-30", date(2026, 11, 30)), ("  sabato  ", date(2026, 11, 28)),
    ("lunedì", date(2026, 11, 30)), ("lunedi", date(2026, 11, 30)),
])
def test_interpreta(testo, atteso):
    # Ogni espressione riconosciuta diventa la data attesa
    assert interpreta_data(testo, OGGI) == atteso


def test_giorno_settimana_oggi():
    # Il giorno della settimana che coincide con oggi vale oggi, non tra 7 giorni
    assert interpreta_data("martedì", OGGI) == OGGI


@pytest.mark.parametrize("testo", ["", "boh", "31 febbraio", "2026-13-01", "tra -2 giorni"])
def test_non_valida(testo):
    # Testo non riconosciuto o data impossibile: errore data_non_valida
    with pytest.raises(ErroreStrumento) as e:
        interpreta_data(testo, OGGI)
    assert e.value.codice == "data_non_valida"
