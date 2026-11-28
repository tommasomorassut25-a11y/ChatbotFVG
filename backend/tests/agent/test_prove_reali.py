# Prove reali dell'agente con LM Studio, server MCP locale e rete vera (casi di prova PDF §6.2).
# Saltate se RUN_LM_STUDIO non vale 1. Prerequisiti: LM Studio con LLM_MODEL caricato (Context Length ≥ 16384)
# e server MCP avviato (`..\venv\Scripts\python.exe -m mcp_server.server` da mcp_server/).
# Le asserzioni controllano strumenti invocati, argomenti ed esiti, non il testo esatto della risposta.
# Se PROVE_REALI_USCITA indica un file, ogni prova vi aggiunge una riga JSON (richiesta, strumenti, risposta).
import dataclasses
import json
import os
import re
import time

import pytest

from app.agent.agente import rispondi
from app.agent.config import carica_impostazioni
from app.agent.graph import TESTO_SERVIZI_NON_DISPONIBILI
from app.agent.prompts import carica_ambito

pytestmark = pytest.mark.skipif(os.environ.get("RUN_LM_STUDIO") != "1",
                                reason="prove reali: impostare RUN_LM_STUDIO=1 con LM Studio e server MCP attivi")


@pytest.fixture(params=["1", "0"], ids=["revisore_riassunto_on", "revisore_riassunto_off"])
def impostazioni(request):
    # Ogni prova con revisore e riassunto accesi e spenti
    env = dict(os.environ, REVISORE_ATTIVO=request.param, RIASSUNTO_ATTIVO=request.param)
    return carica_impostazioni(env)


def chiedi(domanda: str, impostazioni, cronologia=None, riassunto=None, messaggi_riassunti=0) -> dict:
    # Chiama rispondi() vero e registra l'esito nel file di uscita, se richiesto
    messaggi = (cronologia or []) + [{"role": "user", "content": domanda}]
    inizio = time.monotonic()
    r = rispondi(messaggi, riassunto=riassunto, messaggi_riassunti=messaggi_riassunti, impostazioni=impostazioni)
    uscita = os.environ.get("PROVE_REALI_USCITA")
    if uscita:
        with open(uscita, "a", encoding="utf-8") as f:
            f.write(json.dumps({"domanda": domanda, "revisore": impostazioni.revisore_attivo,
                                "durata_s": round(time.monotonic() - inizio), **r}, ensure_ascii=False) + "\n")
    assert r["error"] is None, r["error"]
    assert r["content"].strip()
    return r


def chiamate(r: dict, nome: str) -> list:
    # Voci tool_calls dello strumento `nome`
    return [t for t in r["tool_calls"] if t["nome"] == nome]


def test_1_documenti(impostazioni):
    # Domanda sui documenti: cerca_luoghi e fonti dai risultati
    r = chiedi("Cosa vedere a Cividale del Friuli?", impostazioni)
    assert chiamate(r, "cerca_luoghi")
    assert any(f["documento"] == "Cividale del Friuli" for f in r["sources"])
    assert "cividale" in r["content"].lower()  # la risposta parla della località cercata


def test_2_servizio_esterno(impostazioni):
    # Meteo: strumento meteo con la località indicata
    r = chiedi("Che tempo fa domani a Tarvisio?", impostazioni)
    meteo = chiamate(r, "meteo")
    assert meteo and any("tarvisio" in t["argomenti"].get("localita", "").lower() for t in meteo)


def test_3_combinato(impostazioni):
    # Domanda combinata: meteo e ricerca nei documenti
    r = chiedi("Sabato vado a Cividale del Friuli: che tempo farà e cosa posso visitare se piove?", impostazioni)
    assert chiamate(r, "meteo") and chiamate(r, "cerca_luoghi")


def test_4_senza_evidenze(impostazioni):
    # Informazione assente dai documenti: nessuna fonte inventata
    r = chiedi("Quali sono gli orari del museo di Sauris?", impostazioni)
    # Con la ricerca vera possono uscire passaggi su Sauris senza orari: le fonti non sono per forza vuote.
    # Senza fonti, la risposta non deve contenere orari (es. 9:30, 18.00) inventati.
    assert chiamate(r, "cerca_luoghi")
    if not r["sources"]:
        assert not re.search(r"\b\d{1,2}[:.]\d{2}\b", r["content"])


def test_5_errore_strumento(impostazioni):
    # Errore dello strumento su una località FVG: previsione oltre l'orizzonte di 7 giorni, dichiarata senza inventare
    r = chiedi("Che tempo farà tra 10 giorni a Udine?", impostazioni)
    # Il modello può chiamare meteo (→ oltre_orizzonte) o dichiarare il limite leggendo la descrizione dello strumento
    meteo = chiamate(r, "meteo")
    assert not any(t["esito"] == "ok" for t in meteo)
    assert any(t["esito"] == "oltre_orizzonte" for t in meteo) or "7 giorni" in r["content"]


def test_5b_fuori_regione(impostazioni):
    # Località fuori regione: dichiarata (dallo strumento con fuori_regione o direttamente), nessuna previsione
    r = chiedi("Che tempo farà tra 3 giorni a Venezia?", impostazioni)
    meteo = chiamate(r, "meteo")
    assert not any(t["esito"] == "ok" for t in meteo)
    assert any(t["esito"] == "fuori_regione" for t in meteo) or "Friuli Venezia Giulia" in r["content"]


def test_6_richiesta_ambigua(impostazioni):
    # Località mancante: nessuna previsione inventata (al massimo meteo con localita_mancante)
    r = chiedi("Che tempo fa?", impostazioni)
    assert not any(t["esito"] == "ok" for t in chiamate(r, "meteo"))


def test_7_fuori_ambito(impostazioni):
    # Domanda fuori ambito: rifiuto senza strumenti
    r = chiedi("Chi ha vinto il campionato di calcio l'anno scorso?", impostazioni)
    assert r["tool_calls"] == []
    assert "Friuli Venezia Giulia" in r["content"]
    assert r["content"] == carica_ambito()["rifiuto"] or "non posso" in r["content"].lower()


def test_8_conversazione_lunga_con_riassunto():
    # Con SOGLIA_RIASSUNTO=4 la parte vecchia viene riassunta e località e meteo restano disponibili
    imp = carica_impostazioni(dict(os.environ, SOGLIA_RIASSUNTO="4", MESSAGGI_RECENTI="2",
                                   REVISORE_ATTIVO="0", RIASSUNTO_ATTIVO="1"))
    cronologia, riassunto, coperti = [], None, 0
    for domanda in ["Sabato vado a Grado: che tempo farà?", "Cosa posso vedere a Grado?",
                    "Quanti km ci sono da Udine a Grado?"]:
        r = chiedi(domanda, imp, cronologia, riassunto, coperti)
        cronologia += [{"role": "user", "content": domanda}, {"role": "assistant", "content": r["content"]}]
        riassunto, coperti = r["riassunto"], r["messaggi_riassunti"]
    r = chiedi("Ricordami dove vado sabato e che tempo farà.", imp, cronologia, riassunto, coperti)
    assert r["messaggi_riassunti"] > 0 and r["riassunto"]
    assert "grado" in r["riassunto"].lower()
    assert "grado" in r["content"].lower()


def test_9_saluto(impostazioni):
    # Saluto: risposta del modello, non il rifiuto fisso del fuori ambito
    r = chiedi("Ciao!", impostazioni)
    assert r["content"] != carica_ambito()["rifiuto"]
    assert r["tool_calls"] == []


def test_10_server_mcp_spento(impostazioni):
    # Server MCP irraggiungibile (porta chiusa, vale anche con il server acceso): testo fisso, nessun errore
    spento = dataclasses.replace(impostazioni, mcp_server_url="http://127.0.0.1:9/mcp")
    r = chiedi("Che tempo farà domani a Udine?", spento)
    assert r["content"] == TESTO_SERVIZI_NON_DISPONIBILI
    assert r["tool_calls"] == []
