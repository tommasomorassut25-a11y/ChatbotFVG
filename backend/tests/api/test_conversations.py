# Test delle API delle conversazioni: SQLite in memoria al posto di PostgreSQL e agente finto al posto di rispondi()
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.conversations import get_rispondi
from app.db.database import crea_tabelle, get_db
from app.main import app


def _risposta(content="Ecco la risposta", **extra) -> dict:
    # Ritorno di rispondi() con tutte le chiavi del contratto
    r = {"content": content, "sources": [], "tool_calls": [], "error": None, "riassunto": None,
         "messaggi_riassunti": 0, "citazioni_non_valide": [], "dati_non_trovati": [],
         "fatti_critici_non_citati": [], "filtri_proposti": []}
    r.update(extra)
    return r


class AgenteFinto:
    # Restituisce in ordine le risposte preparate e registra gli argomenti di ogni chiamata
    def __init__(self):
        self.risposte = []
        self.chiamate = []

    def __call__(self, messaggi, riassunto=None, messaggi_riassunti=0):
        self.chiamate.append({"messaggi": messaggi, "riassunto": riassunto,
                              "messaggi_riassunti": messaggi_riassunti})
        risposta = self.risposte.pop(0) if self.risposte else _risposta()
        if isinstance(risposta, BaseException):
            raise risposta
        return risposta


@pytest.fixture
def agente():
    return AgenteFinto()


@pytest.fixture
def client(agente):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    crea_tabelle(engine)
    Sessione = sessionmaker(bind=engine, expire_on_commit=False)

    def db_di_prova():
        db = Sessione()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = db_di_prova
    app.dependency_overrides[get_rispondi] = lambda: agente
    yield TestClient(app)
    app.dependency_overrides.clear()


def _nuova(client, **json) -> str:
    r = client.post("/api/conversations", json=json or None)
    assert r.status_code == 201
    return r.json()["id"]


def test_crea_e_elenca_dalla_piu_recente(client):
    prima = _nuova(client)
    seconda = _nuova(client)
    client.post(f"/api/conversations/{prima}/messages", json={"content": "Ciao"})

    elenco = client.get("/api/conversations").json()

    assert [c["id"] for c in elenco] == [prima, seconda]
    assert elenco[1]["title"] == "Nuova conversazione"
    assert elenco[0]["updated_at"].endswith("Z")


def test_titolo_dal_primo_messaggio(client):
    cid = _nuova(client)
    lungo = "Sabato vorrei visitare Cividale del Friuli e poi fermarmi a cena a San Daniele, cosa mi consigli?"

    client.post(f"/api/conversations/{cid}/messages", json={"content": lungo})
    client.post(f"/api/conversations/{cid}/messages", json={"content": "Altra domanda"})

    titolo = client.get(f"/api/conversations/{cid}").json()["title"]
    assert titolo.startswith("Sabato vorrei visitare Cividale")
    assert titolo.endswith("…") and len(titolo) == 60


def test_invio_salva_utente_e_assistente_con_tutte_le_chiavi(client, agente):
    cid = _nuova(client)
    filtri = [{"localita": "Aquileia", "sezioni": ["Cosa vedere", "Storia"]}]
    tool = {"id": "call_1", "nome": "cerca_luoghi", "argomenti": {"query": "Cosa vedere ad Aquileia?"},
            "esito": "ok", "durata_ms": 412, "eseguita_il": "2026-11-24T12:00:01Z", "dettaglio": {"n_risultati": 5}}
    agente.risposte.append(_risposta(
        "**Aquileia**", sources=[{"documento": "Aquileia", "sezione": "Cosa vedere", "url": "https://x"}],
        tool_calls=[tool], filtri_proposti=filtri, citazioni_non_valide=["c"], dati_non_trovati=["d"],
        fatti_critici_non_citati=["f"]))

    r = client.post(f"/api/conversations/{cid}/messages", json={"content": "  Cosa vedere ad Aquileia?  "})

    assert r.status_code == 200
    msg = r.json()
    assert msg["role"] == "assistant" and msg["content"] == "**Aquileia**" and msg["error"] is None
    assert msg["filtri_proposti"] == filtri and msg["tool_calls"] == [tool]
    # Una conversazione ricaricata mostra gli stessi valori (Tom-1)
    messaggi = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert [m["role"] for m in messaggi] == ["user", "assistant"]
    assert messaggi[0]["content"] == "Cosa vedere ad Aquileia?"
    salvato = messaggi[1]
    for chiave in ("sources", "tool_calls", "filtri_proposti", "citazioni_non_valide", "dati_non_trovati",
                   "fatti_critici_non_citati"):
        assert salvato[chiave] == msg[chiave]


def test_cronologia_della_sola_conversazione_senza_errori(client, agente):
    a, b = _nuova(client), _nuova(client)
    client.post(f"/api/conversations/{b}/messages", json={"content": "Domanda di un'altra conversazione"})
    client.post(f"/api/conversations/{a}/messages", json={"content": "Prima"})
    agente.risposte.append(_risposta("LM Studio non risponde", error="LM Studio non risponde"))
    client.post(f"/api/conversations/{a}/messages", json={"content": "Seconda"})
    client.post(f"/api/conversations/{a}/messages", json={"content": "Terza"})

    assert agente.chiamate[-1]["messaggi"] == [
        {"role": "user", "content": "Prima"}, {"role": "assistant", "content": "Ecco la risposta"},
        {"role": "user", "content": "Seconda"}, {"role": "user", "content": "Terza"}]


def test_errore_dell_agente_resta_visibile_e_la_conversazione_usabile(client, agente):
    cid = _nuova(client)
    agente.risposte.append(_risposta("Il modello non è raggiungibile.", error="Il modello non è raggiungibile."))

    r = client.post(f"/api/conversations/{cid}/messages", json={"content": "Che tempo fa a Trieste?"})

    assert r.status_code == 200 and r.json()["error"] == "Il modello non è raggiungibile."
    assert client.post(f"/api/conversations/{cid}/messages", json={"content": "Riprovo"}).status_code == 200
    messaggi = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert [m["error"] is not None for m in messaggi] == [False, True, False, False]


def test_eccezione_imprevista_dell_agente_diventa_errore(client, agente):
    cid = _nuova(client)
    agente.risposte.append(RuntimeError("boom"))

    msg = client.post(f"/api/conversations/{cid}/messages", json={"content": "Ciao"}).json()

    assert msg["error"] and msg["content"] == msg["error"] and msg["sources"] == []


def test_riassunto_salvato_e_ripassato(client, agente):
    cid = _nuova(client)
    agente.risposte.append(_risposta(riassunto="L'utente va a Udine sabato", messaggi_riassunti=4))
    client.post(f"/api/conversations/{cid}/messages", json={"content": "Uno"})
    # una risposta con errore non sovrascrive il riassunto
    agente.risposte.append(_risposta("errore", error="errore"))
    client.post(f"/api/conversations/{cid}/messages", json={"content": "Due"})
    client.post(f"/api/conversations/{cid}/messages", json={"content": "Tre"})

    assert agente.chiamate[0]["riassunto"] is None and agente.chiamate[0]["messaggi_riassunti"] == 0
    assert agente.chiamate[2]["riassunto"] == "L'utente va a Udine sabato"
    assert agente.chiamate[2]["messaggi_riassunti"] == 4


def test_messaggio_vuoto_rifiutato_senza_chiamare_l_agente(client, agente):
    cid = _nuova(client)

    assert client.post(f"/api/conversations/{cid}/messages", json={"content": "   "}).status_code == 422
    assert client.post(f"/api/conversations/{cid}/messages", json={"content": ""}).status_code == 422
    assert agente.chiamate == []


def test_conversazione_inesistente(client):
    assert client.get("/api/conversations/nessuna").status_code == 404
    assert client.post("/api/conversations/nessuna/messages", json={"content": "Ciao"}).status_code == 404


def test_rinomina_ed_elimina(client):
    cid = _nuova(client)
    client.post(f"/api/conversations/{cid}/messages", json={"content": "Ciao"})

    r = client.patch(f"/api/conversations/{cid}", json={"title": "  Gita a Grado  "})
    assert r.status_code == 200 and r.json()["title"] == "Gita a Grado"
    assert client.patch(f"/api/conversations/{cid}", json={"title": "   "}).status_code == 422

    assert client.delete(f"/api/conversations/{cid}").status_code == 204
    assert client.get(f"/api/conversations/{cid}").status_code == 404
    assert client.get("/api/conversations").json() == []
