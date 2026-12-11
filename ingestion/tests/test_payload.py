import uuid

from ingestion.chunking import Chunk
from ingestion.localita import trova_localita
from ingestion.payload import (
    TIPO_DOCUMENTO,
    costruisci_payload,
    prepara_testo_embedding,
    punto_id,
    url_pagina,
)


def test_url_pagina_con_e_senza_ancora():
    assert url_pagina("Aquileia") == "https://it.wikivoyage.org/wiki/Aquileia"
    assert (
        url_pagina("Grado (Italia)", "Cosa vedere")
        == "https://it.wikivoyage.org/wiki/Grado_(Italia)#Cosa_vedere"
    )
    assert url_pagina("San Daniele del Friuli").endswith("/San_Daniele_del_Friuli")


def test_punto_id_e_un_uuid_deterministico():
    primo = punto_id("Aquileia", 123, 0)
    assert uuid.UUID(primo)
    assert punto_id("Aquileia", 123, 0) == primo
    assert punto_id("Aquileia", 123, 1) != primo
    assert punto_id("Aquileia", 124, 0) != primo
    assert punto_id("Udine", 123, 0) != primo


def test_prepara_testo_embedding_con_e_senza_sottosezione():
    con = Chunk("Cosa vedere", "Castelli", "Testo.")
    senza = Chunk("Cosa vedere", None, "Testo.")
    assert (
        prepara_testo_embedding("search_document: ", "Duino-Aurisina", con)
        == "search_document: Duino-Aurisina › Cosa vedere › Castelli\nTesto."
    )
    assert (
        prepara_testo_embedding("search_document: ", "Duino-Aurisina", senza)
        == "search_document: Duino-Aurisina › Cosa vedere\nTesto."
    )


def test_payload_contiene_i_campi_concordati():
    loc = trova_localita("Duino-Aurisina")
    chunk = Chunk("Cosa vedere", "Castelli", "Testo.", chunk_index=4)
    payload = costruisci_payload(loc, "Duino", 777, chunk)
    assert payload == {
        "source": "https://it.wikivoyage.org/wiki/Duino#Cosa_vedere",
        "title": "Duino",
        "localita": "Duino-Aurisina",
        "section": "Cosa vedere",
        "subsection": "Castelli",
        "version": 777,
        "chunk_index": 4,
        "text": "Testo.",
        "doc_type": "guida_turistica",
    }


def test_il_tipo_di_documento_e_uno_solo_per_tutto_il_corpus():
    # filtro "tipo di documento": il corpus è fatto solo di guide Wikivoyage
    assert TIPO_DOCUMENTO == "guida_turistica"
    for nome in ("Aquileia", "Udine"):
        payload = costruisci_payload(trova_localita(nome), nome, 1, Chunk("Da sapere", None, "t"))
        assert payload["doc_type"] == TIPO_DOCUMENTO


def test_localita_e_il_nome_canonico_anche_se_il_titolo_wikivoyage_differisce():
    payload = costruisci_payload(trova_localita("Grado"), "Grado (Italia)", 1, Chunk("Cosa vedere", None, "t"))
    assert payload["localita"] == "Grado"
    assert payload["title"] == "Grado (Italia)"
    assert payload["source"] == "https://it.wikivoyage.org/wiki/Grado_(Italia)#Cosa_vedere"
