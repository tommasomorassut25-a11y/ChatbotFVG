# Test della configurazione dell'agente (variabili d'ambiente con default e validazione).
import os

import pytest

from app.agent.config import carica_env, carica_impostazioni


def test_default():
    # Con il solo LLM_MODEL valgono i default
    i = carica_impostazioni({"LLM_MODEL": "m"})
    assert i.llm_model == "m"
    assert i.llm_base_url == "http://localhost:1234/v1"
    assert i.mcp_server_url == "http://localhost:8001/mcp"
    assert i.max_iterazioni == 6
    assert i.revisore_attivo is True and i.riassunto_attivo is True
    assert (i.soglia_riassunto, i.messaggi_recenti, i.riassunto_max_parole, i.max_revisioni) == (16, 6, 120, 1)


def test_llm_model_mancante():
    # LLM_MODEL è obbligatorio: il messaggio dice dove trovarlo
    with pytest.raises(ValueError, match="LLM_MODEL"):
        carica_impostazioni({})


def test_valori_vuoti_prendono_default():
    # Variabile presente ma vuota (Docker Compose): vale il default
    i = carica_impostazioni({"LLM_MODEL": "m", "AGENT_MAX_ITERATIONS": "", "REVISORE_ATTIVO": ""})
    assert (i.max_iterazioni, i.revisore_attivo) == (6, True)


def test_messaggi_recenti_non_valido():
    # MESSAGGI_RECENTI deve essere tra 1 e SOGLIA_RIASSUNTO - 1
    with pytest.raises(ValueError, match="MESSAGGI_RECENTI"):
        carica_impostazioni({"LLM_MODEL": "m", "SOGLIA_RIASSUNTO": "4", "MESSAGGI_RECENTI": "4"})


def test_intero_non_valido():
    # Interi minori di 1 o non numerici: errore che nomina la variabile
    with pytest.raises(ValueError, match="AGENT_MAX_ITERATIONS"):
        carica_impostazioni({"LLM_MODEL": "m", "AGENT_MAX_ITERATIONS": "0"})
    with pytest.raises(ValueError, match="LLM_TIMEOUT_S"):
        carica_impostazioni({"LLM_MODEL": "m", "LLM_TIMEOUT_S": "molto"})


def test_booleano_non_valido():
    # Booleani solo "0" o "1"
    with pytest.raises(ValueError, match="REVISORE_ATTIVO"):
        carica_impostazioni({"LLM_MODEL": "m", "REVISORE_ATTIVO": "si"})


def test_carica_env_non_sovrascrive(tmp_path, monkeypatch):
    # .env non sostituisce le variabili già presenti; righe vuote e commenti ignorati
    f = tmp_path / ".env"
    f.write_text("# commento\n\nA_PROVA_AGENTE=1\nB_PROVA_AGENTE=3\n", encoding="utf-8")
    monkeypatch.setenv("A_PROVA_AGENTE", "2")
    monkeypatch.delenv("B_PROVA_AGENTE", raising=False)
    carica_env(str(f))
    assert os.environ["A_PROVA_AGENTE"] == "2"
    assert os.environ["B_PROVA_AGENTE"] == "3"
    monkeypatch.delenv("B_PROVA_AGENTE")


def test_carica_env_file_assente(tmp_path):
    # File assente: nessun effetto e nessun errore
    carica_env(str(tmp_path / "manca.env"))


def test_fuso_orario():
    # FUSO_ORARIO come nel server MCP: default Europe/Rome
    assert carica_impostazioni({"LLM_MODEL": "m"}).fuso_orario == "Europe/Rome"
    assert carica_impostazioni({"LLM_MODEL": "m", "FUSO_ORARIO": "UTC"}).fuso_orario == "UTC"


def test_carica_env_commento_in_riga(tmp_path, monkeypatch):
    # "CHIAVE=valore # commento": il commento non entra nel valore; tra virgolette resta
    f = tmp_path / ".env"
    f.write_text('C_PROVA_AGENTE=1 # acceso\nD_PROVA_AGENTE="a # b"\n', encoding="utf-8")
    monkeypatch.delenv("C_PROVA_AGENTE", raising=False)
    monkeypatch.delenv("D_PROVA_AGENTE", raising=False)
    carica_env(str(f))
    assert os.environ["C_PROVA_AGENTE"] == "1"
    assert os.environ["D_PROVA_AGENTE"] == "a # b"
    monkeypatch.delenv("C_PROVA_AGENTE")
    monkeypatch.delenv("D_PROVA_AGENTE")


def test_timeout_totale():
    # AGENT_TIMEOUT_TOTALE_S: default 240 s (sotto i 300 s di nginx), intero ≥ 1
    assert carica_impostazioni({"LLM_MODEL": "m"}).timeout_totale_s == 240
    assert carica_impostazioni({"LLM_MODEL": "m", "AGENT_TIMEOUT_TOTALE_S": "90"}).timeout_totale_s == 90
    with pytest.raises(ValueError, match="AGENT_TIMEOUT_TOTALE_S"):
        carica_impostazioni({"LLM_MODEL": "m", "AGENT_TIMEOUT_TOTALE_S": "0"})
