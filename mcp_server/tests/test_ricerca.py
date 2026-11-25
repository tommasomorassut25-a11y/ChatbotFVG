# Test della ricerca finta di cerca_luoghi (formato del README più `messaggio`).
from mcp_server.ricerca import LOCALITA_CORPUS, cerca

# Chiavi esatte di ogni passaggio, come nel README
CHIAVI = {"testo", "localita", "sezione", "url", "punteggio"}


def test_corpus_venti_localita():
    # Le 20 località del corpus del README
    assert len(LOCALITA_CORPUS) == 20
    assert "Cividale del Friuli" in LOCALITA_CORPUS and "Valvasone Arzene" in LOCALITA_CORPUS


def test_filtro_localita():
    # Solo passaggi della località chiesta
    r = cerca("cosa vedere", "Cividale del Friuli", "", 10)
    assert r["errore"] is None and r["risultati"]
    assert {p["localita"] for p in r["risultati"]} == {"Cividale del Friuli"}


def test_filtro_localita_normalizzato():
    # Maiuscole, spazi e trattini non contano nel confronto della località
    r = cerca("cosa vedere", "  duino aurisina ", "", 10)
    assert r["errore"] in (None, "nessun_risultato")


def test_filtro_sezione():
    # Solo passaggi della sezione chiesta
    r = cerca("ristorante", "", "Dove mangiare", 10)
    assert r["risultati"]
    assert {p["sezione"] for p in r["risultati"]} == {"Dove mangiare"}


def test_k_uno():
    # k limita il numero di passaggi restituiti
    assert len(cerca("vedere", "", "", 1)["risultati"]) == 1


def test_ordinati_per_punteggio():
    # Passaggi in ordine di punteggio decrescente, punteggio tra 0 e 1
    punteggi = [p["punteggio"] for p in cerca("basilica patriarcale mosaici", "", "", 10)["risultati"]]
    assert punteggi == sorted(punteggi, reverse=True)
    assert all(0 <= x <= 1 for x in punteggi)


def test_localita_non_coperta():
    # Località fuori dal corpus: errore localita_non_coperta, nessun passaggio
    r = cerca("cosa vedere", "Venezia", "", 5)
    assert (r["errore"], r["risultati"]) == ("localita_non_coperta", [])
    assert r["messaggio"]


def test_nessun_risultato():
    # Località nel corpus ma senza passaggi: nessun_risultato
    r = cerca("cosa vedere", "Sauris", "", 5)
    assert (r["errore"], r["risultati"]) == ("nessun_risultato", [])


def test_k_non_valido():
    # k fuori da 1–10: argomento_non_valido
    assert cerca("vedere", "", "", 0)["errore"] == "argomento_non_valido"
    assert cerca("vedere", "", "", 11)["errore"] == "argomento_non_valido"


def test_chiavi_esatte_e_dato_di_prova():
    # Ogni passaggio ha esattamente le chiavi del README ed è segnato come dato di prova
    r = cerca("vedere", "", "", 10)
    assert r["errore"] is None and r["messaggio"] is None
    for p in r["risultati"]:
        assert set(p) == CHIAVI
        assert p["testo"].startswith("[DATO DI PROVA]")
        assert p["url"].startswith("https://it.wikivoyage.org/wiki/")


import pytest


@pytest.mark.parametrize("breve,canonico", [
    ("Cividale", "Cividale del Friuli"), ("lignano", "Lignano Sabbiadoro"),
    ("San Daniele", "San Daniele del Friuli"), ("Aurisina", "Duino-Aurisina"), ("Arzene", "Valvasone Arzene"),
])
def test_nome_breve_nel_corpus(breve, canonico):
    # Un nome abbreviato di una località del corpus non è "non coperta"
    r = cerca("cosa vedere", breve, "", 5)
    assert r["errore"] != "localita_non_coperta"


def test_nome_breve_filtra_sul_canonico():
    # "Cividale" restituisce i passaggi di Cividale del Friuli
    r = cerca("cosa vedere", "Cividale", "", 10)
    assert r["errore"] is None
    assert {p["localita"] for p in r["risultati"]} == {"Cividale del Friuli"}
