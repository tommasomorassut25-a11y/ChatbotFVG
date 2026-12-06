# Test della costruzione dell'uscita: risultati degli strumenti, esiti, voci tool_calls e fonti.
import json

import pytest

from app.agent.uscita import analizza_risultato, esito, raccogli_fonti, voce_tool_call

DATI = {"km": 62.6, "errore": None, "messaggio": None}


@pytest.mark.parametrize("contenuto", [
    json.dumps(DATI),  # stringa JSON
    [{"type": "text", "text": json.dumps(DATI)}],  # blocchi di langchain-mcp-adapters
    [{"type": "text", "text": json.dumps(DATI), "id": "lc_1"}],  # blocchi con campi in più
    DATI,  # dict già pronto
])
def test_formati_equivalenti(contenuto):
    # Tutti i formati del risultato danno lo stesso dict
    assert analizza_risultato(contenuto) == DATI


@pytest.mark.parametrize("contenuto", ["boom", "[1, 2]", [], None])
def test_non_valido(contenuto):
    # Testo non JSON o JSON che non è un oggetto: risposta_non_valida, senza eccezioni
    r = analizza_risultato(contenuto)
    assert r["errore"] == "risposta_non_valida"
    assert "messaggio" in r


def test_esito():
    # "ok" senza errore, altrimenti il codice
    assert esito({"errore": None}) == "ok"
    assert esito({}) == "ok"
    assert esito({"errore": "fuori_regione"}) == "fuori_regione"


def test_voce_tool_call():
    # Voce con chiavi esatte del README
    v = voce_tool_call("meteo", {"localita": "Udine"}, {"errore": "data_passata"}, 12)
    assert v == {"nome": "meteo", "argomenti": {"localita": "Udine"}, "esito": "data_passata", "durata_ms": 12}


def _passaggio(localita, sezione):
    # Passaggio di cerca_luoghi nel formato del README
    return {"testo": "t", "localita": localita, "sezione": sezione,
            "url": "https://it.wikivoyage.org/wiki/" + localita.replace(" ", "_"), "punteggio": 0.5}


def test_raccogli_fonti_uniche():
    # Passaggio duplicato tra due ricerche: fonti uniche, nell'ordine di prima apparizione
    r1 = {"risultati": [_passaggio("Grado", "Cosa vedere"), _passaggio("Grado", "Dove mangiare")], "errore": None}
    r2 = {"risultati": [_passaggio("Grado", "Cosa vedere")], "errore": None}
    fonti = raccogli_fonti([r1, r2])
    assert fonti == [
        {"documento": "Grado", "sezione": "Cosa vedere", "url": "https://it.wikivoyage.org/wiki/Grado"},
        {"documento": "Grado", "sezione": "Dove mangiare", "url": "https://it.wikivoyage.org/wiki/Grado"},
    ]


def test_raccogli_fonti_ignora_errori():
    # Risultati con errore o malformati non danno fonti
    con_errore = {"risultati": [_passaggio("Grado", "Cosa vedere")], "errore": "nessun_risultato"}
    malformato = {"risultati": "niente", "errore": None}
    assert raccogli_fonti([con_errore, malformato, {"errore": None}]) == []
