# Test del criterio di uso corretto degli strumenti (funzione pura: nessuna rete, nessun modello).
from tests.verifica_uso_strumento import ATTESI, valuta_uso

FONTE = {"documento": "Aquileia", "sezione": "Cosa vedere", "url": "https://it.wikivoyage.org/wiki/Aquileia#Cosa_vedere"}


def _voce(nome="cerca_luoghi", esito="ok", **extra):
    return {"nome": nome, "argomenti": {"query": "q"}, "esito": esito, "durata_ms": 10, **extra}


def _risposta(*voci, fonti=(), errore=None):
    return {"content": "testo", "sources": list(fonti), "tool_calls": list(voci), "error": errore}


def test_documenti_ok_con_ricerca_riuscita_e_fonti():
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE]), "documenti")
    assert esito == "ok", motivo


def test_documenti_ko_senza_fonti():
    esito, motivo = valuta_uso(_risposta(_voce()), "documenti")
    assert esito == "ko" and "fonti" in motivo


def test_documenti_ko_senza_chiamata_a_cerca_luoghi():
    esito, motivo = valuta_uso(_risposta(fonti=[FONTE]), "documenti")
    assert esito == "ko" and "cerca_luoghi" in motivo


def test_documenti_ko_se_l_ultima_ricerca_ha_argomenti_non_validi():
    risposta = _risposta(_voce(), _voce(esito="argomento_non_valido"), fonti=[FONTE])
    esito, motivo = valuta_uso(risposta, "documenti")
    assert esito == "ko" and "argomento_non_valido" in motivo


def test_documenti_ok_se_il_modello_si_corregge_dopo_un_errore_di_argomenti():
    risposta = _risposta(_voce(esito="argomento_non_valido"), _voce(), fonti=[FONTE])
    assert valuta_uso(risposta, "documenti")[0] == "ok"


def test_documenti_ko_se_il_dettaglio_contraddice_l_esito():
    # esito ok ma 0 passaggi: la traccia della chiamata è incoerente
    risposta = _risposta(_voce(dettaglio={"n_risultati": 0}), fonti=[FONTE])
    esito, motivo = valuta_uso(risposta, "documenti")
    assert esito == "ko" and "n_risultati" in motivo


def test_assenza_ok_con_nessun_risultato_e_senza_fonti():
    esito, _ = valuta_uso(_risposta(_voce(esito="nessun_risultato")), "assenza")
    assert esito == "ok"


def test_assenza_da_verificare_se_la_ricerca_ha_restituito_passaggi():
    # fuori corpus la ricerca restituisce comunque il passaggio meno lontano: l'assenza si legge nella risposta
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE]), "assenza")
    assert esito == "da_verificare" and "a mano" in motivo


def test_errore_di_uno_strumento_gestito_dall_agente():
    esito, _ = valuta_uso(_risposta(_voce(esito="ricerca_non_disponibile")), "errore")
    assert esito == "ok"
    esito, motivo = valuta_uso(_risposta(_voce()), "errore")
    assert esito == "ko" and "errore" in motivo


def test_servizio_esterno_con_lo_strumento_atteso():
    risposta = _risposta(_voce("meteo"))
    assert valuta_uso(risposta, "servizio", strumento="meteo")[0] == "ok"
    assert valuta_uso(risposta, "servizio", strumento="distanza")[0] == "ko"


def test_nessuno_strumento_per_richieste_estranee_o_ambigue():
    assert valuta_uso(_risposta(), "nessuno")[0] == "ok"
    esito, motivo = valuta_uso(_risposta(_voce()), "nessuno")
    assert esito == "ko" and "nessuno strumento" in motivo


def test_errore_dell_agente_e_sempre_ko():
    esito, motivo = valuta_uso(_risposta(_voce(), fonti=[FONTE], errore="LM Studio non risponde"), "documenti")
    assert esito == "ko" and "error" in motivo


def test_voce_malformata_e_ko_in_ogni_caso():
    esito, motivo = valuta_uso(_risposta({"nome": "cerca_luoghi", "esito": "ok"}, fonti=[FONTE]), "documenti")
    assert esito == "ko" and "argomenti" in motivo


def test_gli_attesi_ammessi():
    assert set(ATTESI) == {"documenti", "assenza", "servizio", "errore", "nessuno"}
    esito, motivo = valuta_uso(_risposta(), "boh")
    assert esito == "ko" and "atteso" in motivo
