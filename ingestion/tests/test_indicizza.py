from qdrant_client import QdrantClient, models

from ingestion.indicizza import INDICI, carica_punti, ricrea_collezione

ID_1 = "00000000-0000-0000-0000-000000000001"
ID_2 = "00000000-0000-0000-0000-000000000002"


def test_ricrea_collezione_parte_sempre_da_zero():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    carica_punti(client, "c", [(ID_1, [1.0, 0.0, 0.0], {"localita": "Aquileia"})])
    assert client.count("c").count == 1
    ricrea_collezione(client, "c", 3)
    assert client.count("c").count == 0


def test_carica_punti_con_lo_stesso_id_non_duplica():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    punti = [
        (ID_1, [1.0, 0.0, 0.0], {"localita": "Aquileia"}),
        (ID_2, [0.0, 1.0, 0.0], {"localita": "Udine"}),
    ]
    carica_punti(client, "c", punti)
    carica_punti(client, "c", punti)
    assert client.count("c").count == 2


def test_i_filtri_per_sezione_versione_e_tipo_usano_le_chiavi_del_payload():
    # chiavi e valori del payload reale, interrogati con la libreria vera (modalità in memoria)
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 3)
    base = {"doc_type": "guida_turistica", "section": "Cosa vedere", "localita": "Aquileia"}
    carica_punti(client, "c", [
        (ID_1, [1.0, 0.0, 0.0], {**base, "version": 111}),
        (ID_2, [1.0, 0.1, 0.0], {**base, "version": 222}),
    ])

    def conta(chiave, valore):
        filtro = models.Filter(must=[models.FieldCondition(key=chiave, match=models.MatchValue(value=valore))])
        return len(client.scroll("c", scroll_filter=filtro, limit=10)[0])

    assert conta("version", 111) == 1
    assert conta("version", 999) == 0
    assert conta("doc_type", "guida_turistica") == 2
    assert conta("doc_type", "altro") == 0
    assert conta("section", "Cosa vedere") == 2


def test_gli_indici_coprono_localita_sezione_tipo_e_versione():
    assert set(INDICI) == {"localita", "section", "doc_type", "version"}
    assert INDICI["version"] == models.PayloadSchemaType.INTEGER
    assert all(INDICI[c] == models.PayloadSchemaType.KEYWORD for c in ("localita", "section", "doc_type"))


def test_carica_punti_a_batch():
    client = QdrantClient(":memory:")
    ricrea_collezione(client, "c", 2)
    punti = [
        (f"00000000-0000-0000-0000-{i:012d}", [1.0, float(i)], {"n": i}) for i in range(1, 6)
    ]
    carica_punti(client, "c", punti, dimensione_batch=2)
    assert client.count("c").count == 5
