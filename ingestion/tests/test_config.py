from pathlib import Path

import pytest

from ingestion.config import Config, ConfigMancante


def test_user_agent_e_obbligatorio():
    with pytest.raises(ConfigMancante, match="WIKI_USER_AGENT"):
        Config.da_env({})
    with pytest.raises(ConfigMancante, match="WIKI_USER_AGENT"):
        Config.da_env({"WIKI_USER_AGENT": "   "})


def test_valori_di_default():
    config = Config.da_env({"WIKI_USER_AGENT": "prova/0.1 (contatto)"})
    assert config.wiki_user_agent == "prova/0.1 (contatto)"
    assert config.embedding_model == "text-embedding-nomic-embed-text-v1.5"
    assert config.embedding_doc_prefix == "search_document: "
    assert config.qdrant_collection == "wikivoyage_fvg"
    assert config.data_dir == Path("/data")
    assert (config.chunk_min_chars, config.chunk_max_chars, config.chunk_overlap_chars) == (250, 2000, 200)
    assert config.chunk_merge_chars == 1200
    assert config.wiki_pausa_s == 5.0


def test_il_prefisso_perde_gli_spazi_di_compose_e_ne_riceve_uno_solo():
    config = Config.da_env({"WIKI_USER_AGENT": "x", "EMBEDDING_DOC_PREFIX": "search_document:"})
    assert config.embedding_doc_prefix == "search_document: "


def test_prefisso_vuoto_significa_modello_senza_prefissi():
    config = Config.da_env({"WIKI_USER_AGENT": "x", "EMBEDDING_DOC_PREFIX": ""})
    assert config.embedding_doc_prefix == ""


def test_override_da_env_e_url_senza_slash_finale():
    config = Config.da_env(
        {
            "WIKI_USER_AGENT": "x",
            "EMBEDDING_BASE_URL": "http://localhost:1234/v1/",
            "CHUNK_MAX_CHARS": "900",
            "CHUNK_MERGE_CHARS": "800",
            "WIKI_PAUSA_S": "2.5",
            "DATA_DIR": "./data",
        }
    )
    assert config.embedding_base_url == "http://localhost:1234/v1"
    assert config.chunk_max_chars == 900
    assert config.chunk_merge_chars == 800
    assert config.wiki_pausa_s == 2.5
    assert config.data_dir == Path("./data")
