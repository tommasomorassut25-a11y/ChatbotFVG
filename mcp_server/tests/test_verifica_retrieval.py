# Test delle funzioni pure di verifica_retrieval e del formato del file dei casi (nessuna rete).
import json
from pathlib import Path

from tests.verifica_retrieval import CASI_PREDEFINITI, accettato, conta_fasce, fascia, riassumi, valuta_caso

CASO = {"id": "x", "query": "q", "attese": [{"localita": "Aquileia", "sezione": "Cosa vedere"}]}
CODICI_ERRORE = {"nessun_risultato", "localita_non_coperta", "ricerca_non_disponibile", "argomento_non_valido"}


def _risposta(*fonti, errore=None):
    risultati = [{"localita": loc, "sezione": sez} for loc, sez in fonti]
    return {"risultati": risultati, "errore": errore}


def test_hit_se_la_fonte_attesa_e_nei_risultati():
    ok, motivo = valuta_caso(CASO, _risposta(("Udine", "Cosa vedere"), ("Aquileia", "Cosa vedere")))
    assert ok and "posizione 2" in motivo


def test_miss_se_la_fonte_attesa_manca():
    ok, motivo = valuta_caso(CASO, _risposta(("Udine", "Cosa vedere")))
    assert not ok and "nessuna fonte attesa" in motivo


def test_errore_inatteso_e_un_fallimento():
    ok, motivo = valuta_caso(CASO, _risposta(errore="nessun_risultato"))
    assert not ok and "errore inatteso" in motivo


def test_errore_atteso():
    caso = {"id": "y", "query": "q", "errore_atteso": "nessun_risultato"}
    assert valuta_caso(caso, _risposta(errore="nessun_risultato"))[0]
    assert not valuta_caso(caso, _risposta(("Udine", "Cosa vedere")))[0]
    assert not valuta_caso(caso, _risposta(errore="ricerca_non_disponibile"))[0]


def test_non_accettato_passa_se_lo_strumento_non_accetta():
    # Domande fuori corpus: con il piano filtri non devono risultare accettate (da affinare o nessun risultato)
    caso = {"id": "n", "query": "q", "non_accettato": True}
    da_affinare = {"risultati": [], "errore": None, "affinamento": {"necessario": True}}
    accettata = {"risultati": [], "errore": None, "affinamento": {"necessario": False}}
    assert valuta_caso(caso, da_affinare)[0]
    assert valuta_caso(caso, _risposta(errore="nessun_risultato"))[0]
    assert not valuta_caso(caso, accettata)[0]
    assert not valuta_caso(caso, _risposta(errore="ricerca_non_disponibile"))[0]
    riassunto = riassumi([(CASO, True), (caso, False)])
    assert riassunto["n_con_fonte"] == 1 and riassunto["n_errori"] == 1 and not riassunto["errori_ok"]


def test_riassunto_e_criteri_di_accettazione():
    caso_errore = {"id": "e", "query": "q", "errore_atteso": "localita_non_coperta"}
    esiti = [(CASO, True), (CASO, True), (CASO, True), (CASO, True), (CASO, False), (caso_errore, True)]
    riassunto = riassumi(esiti)
    assert riassunto["hit_rate"] == 0.8 and riassunto["n_con_fonte"] == 5
    assert riassunto["errori_ok"] and riassunto["n_errori"] == 1
    assert accettato(riassunto, 0.8)
    assert not accettato(riassunto, 0.9)
    assert not accettato(riassumi([(CASO, True), (caso_errore, False)]), 0.8)


def test_fascia_segue_la_decisione_dello_strumento():
    # Le fasce non ricalcolano soglie: leggono l'esito del piano filtri restituito da cerca_luoghi
    def risposta(necessario=None, errore=None):
        r = {"risultati": [], "errore": errore}
        if necessario is not None:
            r["affinamento"] = {"necessario": necessario, "motivo": None, "filtri_proposti": []}
        return r

    assert fascia(risposta(necessario=False)) == "accettato"
    assert fascia(risposta(necessario=True)) == "da affinare"
    assert fascia(risposta(errore="nessun_risultato")) == "sotto soglia"
    assert fascia(risposta(errore="ricerca_non_disponibile")) == "errore"


def test_conta_fasce():
    assert conta_fasce(["accettato", "accettato", "da affinare", "sotto soglia", "errore"]) == {
        "accettato": 2,
        "da affinare": 1,
        "sotto soglia": 1,
        "errore": 1,
    }
    assert sum(conta_fasce([]).values()) == 0


def test_il_file_dei_casi_e_ben_formato():
    casi = json.loads(Path(CASI_PREDEFINITI).read_text(encoding="utf-8"))
    assert len({c["id"] for c in casi}) == len(casi)
    for caso in casi:
        assert caso["query"].strip()
        assert sum(chiave in caso for chiave in ("attese", "errore_atteso", "non_accettato")) == 1, caso["id"]
        for fonte in caso.get("attese", []):
            assert set(fonte) == {"localita", "sezione"}
        if "errore_atteso" in caso:
            assert caso["errore_atteso"] in CODICI_ERRORE, caso["id"]
