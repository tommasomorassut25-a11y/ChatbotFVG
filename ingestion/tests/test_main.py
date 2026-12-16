import json

from qdrant_client import QdrantClient

from ingestion.__main__ import esegui
from ingestion.config import Config
from ingestion.localita import trova_localita
from ingestion.wikivoyage import Pagina

TESTO = (
    "Frase introduttiva.\n\n"
    "== Cosa vedere ==\n" + "Basilica antica. " * 30 + "\n\n"
    "== Dove mangiare ==\n" + "Trattoria tipica. " * 30
)


def _config(tmp_path):
    return Config.da_env({"WIKI_USER_AGENT": "test", "DATA_DIR": str(tmp_path)})


def _embed(testi):
    return [[1.0, 0.0, 0.0] for _ in testi]


def _scarica(titolo):
    return Pagina(titolo, 7, TESTO)


def _localita():
    return [trova_localita("Aquileia"), trova_localita("Duino-Aurisina")]


def _punti(client, collezione="wikivoyage_fvg"):
    punti, _ = client.scroll(collezione, limit=1000, with_payload=True)
    return punti


def test_indicizza_i_chunk_con_il_payload_concordato(tmp_path):
    client = QdrantClient(":memory:")
    uscite = []
    rc = esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=uscite.append
    )
    assert rc == 0
    punti = _punti(client)
    assert len(punti) == 6  # 3 chunk per pagina: intro, Cosa vedere, Dove mangiare
    campi = {"source", "title", "localita", "section", "subsection", "version", "chunk_index", "text", "doc_type"}
    assert all(set(p.payload) == campi for p in punti)
    assert {p.payload["doc_type"] for p in punti} == {"guida_turistica"}
    assert {p.payload["localita"] for p in punti} == {"Aquileia", "Duino-Aurisina"}
    assert any("Indicizzati 6 chunk" in riga for riga in uscite)


def test_rilanciare_produce_lo_stesso_indice(tmp_path):
    client = QdrantClient(":memory:")
    config = _config(tmp_path)
    esegui(config, _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=lambda r: None)
    primi = sorted(p.id for p in _punti(client))
    esegui(config, _localita(), scarica=_scarica, embed=_embed, qdrant=client, stampa=lambda r: None)
    secondi = sorted(p.id for p in _punti(client))
    assert primi == secondi
    assert len(secondi) == 6


def test_scrive_il_dump_dei_chunk(tmp_path):
    esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=_embed,
        qdrant=QdrantClient(":memory:"), stampa=lambda r: None,
    )
    righe = (tmp_path / "processed" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(righe) == 6
    primo = json.loads(righe[0])
    assert primo["localita"] == "Aquileia" and primo["chunk_index"] == 0


def test_localita_senza_chunk_fallisce_e_non_tocca_qdrant(tmp_path):
    client = QdrantClient(":memory:")
    uscite = []
    rc = esegui(
        _config(tmp_path),
        [trova_localita("Aquileia")],
        scarica=lambda titolo: Pagina(titolo, 1, "== Altri progetti ==\nSolo link."),
        embed=_embed,
        qdrant=client,
        stampa=uscite.append,
    )
    assert rc == 1
    assert any("nessun chunk per: Aquileia" in riga for riga in uscite)
    assert not client.collection_exists("wikivoyage_fvg")


def test_solo_chunk_non_richiede_embedding_ne_qdrant(tmp_path):
    rc = esegui(
        _config(tmp_path), _localita(), scarica=_scarica, embed=None, qdrant=None,
        solo_chunk=True, stampa=lambda r: None,
    )
    assert rc == 0
    assert (tmp_path / "processed" / "chunks.jsonl").exists()


def test_sezione_non_prevista_produce_un_avviso_senza_fallire(tmp_path):
    uscite = []
    rc = esegui(
        _config(tmp_path),
        [trova_localita("Aquileia")],
        scarica=lambda titolo: Pagina(titolo, 1, "== Sezione inventata ==\n" + "x" * 300),
        embed=_embed,
        qdrant=QdrantClient(":memory:"),
        stampa=uscite.append,
    )
    assert rc == 0
    assert any("ATTENZIONE" in riga and "Sezione inventata" in riga for riga in uscite)
