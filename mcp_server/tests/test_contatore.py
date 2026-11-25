# Test del contatore giornaliero delle richieste a Open-Meteo.
from datetime import date

import pytest

from mcp_server.contatore import Contatore
from mcp_server.errori import ErroreStrumento

OGGI = date(2026, 11, 24)


def test_consuma_incrementa(contatore_tmp):
    # Ogni richiesta consumata aumenta di 1 il conteggio del giorno
    contatore_tmp.consuma(OGGI)
    contatore_tmp.consuma(OGGI)
    assert contatore_tmp.conteggio(OGGI) == 2


def test_limite_raggiunto(tmp_path):
    # Oltre il limite: errore limite_raggiunto e conteggio invariato
    c = Contatore(str(tmp_path / "c.sqlite"), limite=2)
    c.consuma(OGGI)
    c.consuma(OGGI)
    with pytest.raises(ErroreStrumento) as e:
        c.consuma(OGGI)
    assert e.value.codice == "limite_raggiunto"
    assert c.conteggio(OGGI) == 2


def test_giorno_nuovo_riparte(tmp_path):
    # Il limite vale per giorno: il giorno dopo si riparte da zero
    c = Contatore(str(tmp_path / "c.sqlite"), limite=1)
    c.consuma(OGGI)
    c.consuma(date(2026, 11, 25))
    assert c.conteggio(date(2026, 11, 25)) == 1


def test_crea_cartella(tmp_path):
    # La cartella del file SQLite viene creata se non esiste
    percorso = tmp_path / "sotto" / "cartella" / "c.sqlite"
    c = Contatore(str(percorso), limite=10)
    c.consuma(OGGI)
    assert percorso.exists()
    assert c.conteggio(OGGI) == 1
