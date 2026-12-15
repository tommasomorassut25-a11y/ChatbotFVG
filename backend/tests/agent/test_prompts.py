# Test delle istruzioni di sistema (FRASE_*) e dell'ambito dell'agente (ambito.toml).
from datetime import date

import pytest

from app.agent import prompts
from app.agent.prompts import carica_ambito, costruisci_system_prompt

OGGI = date(2026, 11, 24)  # martedì

# Tutte le costanti FRASE_* definite nel modulo
FRASI = {nome: valore for nome, valore in vars(prompts).items() if nome.startswith("FRASE_")}


def test_tutte_le_frasi_esistono():
    # Una frase per ogni regola della spec §7 più quella di §6.6
    attese = {"FRASE_RUOLO", "FRASE_FONTI", "FRASE_NESSUNA_EVIDENZA", "FRASE_ORARI_PREZZI", "FRASE_NON_COPERTA",
              "FRASE_METEO_NON_DISPONIBILE", "FRASE_DISTANZE", "FRASE_FUORI_REGIONE", "FRASE_CHIARIMENTO",
              "FRASE_RIFORMULA", "FRASE_RIASSUNTO", "FRASE_DATA", "FRASE_NON_UFFICIALE", "FRASE_SENZA_STRUMENTI",
              "FRASE_FUORI_AMBITO", "FRASE_RICERCA"}
    assert set(FRASI) == attese
    assert all(isinstance(v, str) and v.strip() for v in FRASI.values())


@pytest.mark.parametrize("nome", sorted(n for n in FRASI if n != "FRASE_SENZA_STRUMENTI"))
def test_frase_nel_prompt(nome):
    # Ogni regola è nel prompt quando gli strumenti sono disponibili
    assert FRASI[nome] in costruisci_system_prompt(OGGI, "", True)


def test_senza_strumenti_solo_se_mancano():
    # La frase sul server MCP non disponibile compare solo senza strumenti
    assert prompts.FRASE_SENZA_STRUMENTI not in costruisci_system_prompt(OGGI, "", True)
    assert prompts.FRASE_SENZA_STRUMENTI in costruisci_system_prompt(OGGI, "", False)


def test_data_di_oggi():
    # Data inserita dal codice in italiano e in ISO
    p = costruisci_system_prompt(OGGI, "", True)
    assert "martedì 24 novembre 2026 (2026-11-24)" in p


def test_riassunto_incluso():
    # Il riassunto compare con la sua intestazione; senza riassunto l'intestazione manca
    assert "Riassunto della conversazione precedente:\nL'utente va a Grado" in \
        costruisci_system_prompt(OGGI, "L'utente va a Grado", True)
    assert "Riassunto della conversazione precedente" not in costruisci_system_prompt(OGGI, "", True)


def test_contenuto_regole_chiave():
    # Distanze in linea d'aria; orari e prezzi con avvertenza di possibile non aggiornamento
    assert "linea d'aria" in prompts.FRASE_DISTANZE
    assert "non essere aggiornat" in prompts.FRASE_ORARI_PREZZI
    assert "«" in prompts.FRASE_ORARI_PREZZI and "copiando" in prompts.FRASE_ORARI_PREZZI  # citazione testuale


def test_ambito():
    # Ambito letto da ambito.toml: argomenti fissi, esempi e testo del rifiuto
    a = carica_ambito()
    assert a["argomenti"] == ["meteo", "luoghi", "itinerario", "distanze", "fuori"]
    assert set(a["significati"]) == set(a["argomenti"])
    assert not any("_" in x for x in a["argomenti"])
    assert a["descrizione"].strip()
    assert a["esempi_in_ambito"] and a["esempi_fuori_ambito"]
    assert a["rifiuto"].startswith("Posso aiutarti con il meteo e i viaggi in Friuli Venezia Giulia")


def test_frase_fuori_ambito():
    # Seconda difesa oltre al router: il modello non risponde nel merito fuori ambito
    assert "Friuli Venezia Giulia" in prompts.FRASE_FUORI_AMBITO
    assert "non rispondere nel merito" in prompts.FRASE_FUORI_AMBITO


def test_frase_fonti_con_esempio():
    # Il modello deve citare località e sezione, non il nome dello strumento (emerso nelle prove reali)
    assert "(fonte: Grado, Cosa vedere)" in prompts.FRASE_FONTI
    assert "non il nome dello strumento" in prompts.FRASE_FONTI


def test_ambito_domande_sulla_conversazione():
    # Le richieste di ricordare la conversazione di viaggio sono in ambito (emerso nelle prove reali)
    a = carica_ambito()
    assert "ricordare" in a["significati"]["itinerario"]
    assert "Ricordami dove vado sabato e che tempo farà." in a["esempi_in_ambito"]


def test_regola_ricerca_con_localita_e_sezione():
    # Il modello piccolo omette spesso la sezione e, nelle domande combinate, la ricerca dei luoghi
    assert "località e la sezione" in prompts.FRASE_RICERCA
    assert "meteo e cerca_luoghi" in prompts.FRASE_RICERCA
