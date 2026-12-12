# Test di ricerca_qdrant: Qdrant e LM Studio simulati con httpx.MockTransport (nessuna rete).
import importlib.util
import json
import re
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from mcp_server import ricerca_qdrant as modulo
from mcp_server.ricerca import LOCALITA_CORPUS
from mcp_server.ricerca_qdrant import (
    SEZIONI,
    TIPI_DOCUMENTO,
    ErroreEmbedding,
    ErroreQdrant,
    Ricerca,
    crea_embed_query,
    crea_ricerca,
    sezione_canonica,
)

RADICE = Path(__file__).resolve().parents[2]  # radice del repository (due livelli sopra tests/)


def _punto(localita="Aquileia", sezione="Cosa vedere", testo="La Basilica.", score=0.91234):
    pagina = localita.replace(" ", "_")
    return {
        "id": "00000000-0000-0000-0000-000000000001",
        "version": 1,
        "score": score,
        "payload": {
            "text": testo,
            "localita": localita,
            "section": sezione,
            "source": f"https://it.wikivoyage.org/wiki/{pagina}#{sezione.replace(' ', '_')}",
            "title": localita,
            "subsection": None,
            "version": 123,
            "chunk_index": 4,
        },
    }


def _qdrant(*punti):
    return httpx.Response(200, json={"result": list(punti), "status": "ok", "time": 0.001})


# Catalogo di prova per i test della ricerca: ogni località del corpus con tutte le sezioni
CATALOGO_PROVA = [(localita, sezione) for localita in LOCALITA_CORPUS for sezione in SEZIONI]


def _ricerca(handler, soglia=0.0, embed=lambda query: [1.0, 0.0, 0.0], catalogo=CATALOGO_PROVA,
             soglia_accettazione=0.74):
    # Con `catalogo` le richieste points/scroll ricevono quelle coppie (località, sezione); con None vanno all'handler
    def instrada(richiesta):
        if catalogo is not None and richiesta.url.path.endswith("/points/scroll"):
            return _scroll([_p(localita, sezione) for localita, sezione in catalogo])
        return handler(richiesta)

    client = httpx.Client(transport=httpx.MockTransport(instrada))
    return Ricerca("http://qdrant:6333/", "c", embed, soglia=soglia, client=client,
                   soglia_accettazione=soglia_accettazione)


def _corpo(richiesta):
    return json.loads(richiesta.content)


def test_formato_del_risultato_e_richiesta_a_qdrant():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto(), _punto("Duino-Aurisina", "Cosa vedere", "Il castello.", 0.5))

    risposta = _ricerca(handler).cerca("basilica", "", "", 5)
    id_punto = "00000000-0000-0000-0000-000000000001"
    traccia = {c: risposta.pop(c) for c in ("chiamata_id", "eseguita_il", "n_risultati", "punteggio_massimo")}
    assert traccia["n_risultati"] == 2 and traccia["punteggio_massimo"] == 0.912
    affinamento = risposta.pop("affinamento")  # senza sezione: sempre da affinare (piano filtri, 12b)
    assert affinamento["necessario"] is True and affinamento["motivo"] == "senza_sezione"
    assert [f["localita"] for f in affinamento["filtri_proposti"]] == ["Aquileia", "Duino-Aurisina"]
    assert risposta == {
        "risultati": [
            {
                "id": id_punto,
                "testo": "La Basilica.",
                "localita": "Aquileia",
                "titolo": "Aquileia",
                "sezione": "Cosa vedere",
                "sottosezione": None,
                "url": "https://it.wikivoyage.org/wiki/Aquileia#Cosa_vedere",
                "versione": 123,
                "indice_chunk": 4,
                "punteggio": 0.912,
            },
            {
                "id": id_punto,
                "testo": "Il castello.",
                "localita": "Duino-Aurisina",
                "titolo": "Duino-Aurisina",
                "sezione": "Cosa vedere",
                "sottosezione": None,
                "url": "https://it.wikivoyage.org/wiki/Duino-Aurisina#Cosa_vedere",
                "versione": 123,
                "indice_chunk": 4,
                "punteggio": 0.5,
            },
        ],
        "errore": None,
        "messaggio": None,
        "k_richiesto": 5,
        "k_usato": 5,
    }
    assert richieste[0].method == "POST"
    assert str(richieste[0].url) == "http://qdrant:6333/collections/c/points/search"
    assert _corpo(richieste[0]) == {"vector": [1.0, 0.0, 0.0], "limit": 5, "with_payload": True}


def test_filtri_con_alias_di_localita_e_di_sezione():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto("Cividale del Friuli", "Cosa vedere"))

    risposta = _ricerca(handler).cerca("tempietto", "Cividale", "Da vedere", 3)
    assert risposta["errore"] is None
    assert _corpo(richieste[0])["limit"] == 3
    assert _corpo(richieste[0])["filter"] == {
        "must": [
            {"key": "localita", "match": {"value": "Cividale del Friuli"}},
            {"key": "section", "match": {"value": "Cosa vedere"}},
        ]
    }


FORMATO_ORARIO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def test_ogni_risultato_porta_id_orario_e_riepilogo():
    # traccia della chiamata: serve a dire quale chiamata è stata eseguita, quando e con che esito
    risposta = _ricerca(lambda r: _qdrant(_punto(score=0.8), _punto("Grado", score=0.6))).cerca("basilica")
    assert str(uuid.UUID(risposta["chiamata_id"])) == risposta["chiamata_id"]
    assert FORMATO_ORARIO.match(risposta["eseguita_il"])
    assert risposta["n_risultati"] == 2
    assert risposta["punteggio_massimo"] == 0.8


def test_ogni_errore_porta_id_orario_e_riepilogo_vuoto():
    casi = {
        "localita_non_coperta": lambda ric: ric.cerca("x", "Venezia"),
        "argomento_non_valido": lambda ric: ric.cerca("", "", "", 5),
        "nessun_risultato": lambda ric: ric.cerca("x"),
    }
    for atteso, chiama in casi.items():
        risposta = chiama(_ricerca(lambda r: _qdrant()))
        assert risposta["errore"] == atteso
        assert uuid.UUID(risposta["chiamata_id"]) and FORMATO_ORARIO.match(risposta["eseguita_il"]), atteso
        assert risposta["n_risultati"] == 0 and risposta["punteggio_massimo"] is None, atteso
    # servizi non raggiungibili e collezione assente
    for stato in (500, 404):
        risposta = _ricerca(lambda r, s=stato: httpx.Response(s, json={})).cerca("x")
        assert risposta["errore"] == "ricerca_non_disponibile"
        assert uuid.UUID(risposta["chiamata_id"]) and risposta["n_risultati"] == 0


def test_gli_id_delle_chiamate_sono_tutti_diversi():
    ricerca = _ricerca(lambda r: _qdrant(_punto()))
    id_chiamate = {ricerca.cerca("basilica")["chiamata_id"] for _ in range(20)}
    assert len(id_chiamate) == 20


def test_la_funzione_del_server_aggiunge_la_traccia_anche_con_configurazione_non_valida(monkeypatch):
    monkeypatch.setattr(modulo, "_istanza", None)
    monkeypatch.setenv("RAG_SCORE_THRESHOLD", "non-un-numero")
    risposta = modulo.cerca("basilica")
    assert risposta["errore"] == "ricerca_non_disponibile"
    assert uuid.UUID(risposta["chiamata_id"]) and FORMATO_ORARIO.match(risposta["eseguita_il"])


def test_filtri_su_versione_e_tipo_di_documento():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    risposta = _ricerca(handler).cerca("basilica", "Aquileia", "Cosa vedere", 5, versione=912378, tipo_documento="guida_turistica")
    assert risposta["errore"] is None
    assert _corpo(richieste[0])["filter"] == {
        "must": [
            {"key": "localita", "match": {"value": "Aquileia"}},
            {"key": "section", "match": {"value": "Cosa vedere"}},
            {"key": "doc_type", "match": {"value": "guida_turistica"}},
            {"key": "version", "match": {"value": 912378}},
        ]
    }


def test_tipo_di_documento_accetta_maiuscole_e_spazi():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    _ricerca(handler).cerca("basilica", tipo_documento="  Guida Turistica ")
    assert _corpo(richieste[0])["filter"]["must"] == [{"key": "doc_type", "match": {"value": "guida_turistica"}}]


def test_tipo_di_documento_inesistente_elenca_quelli_validi():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", tipo_documento="articolo")
    assert risposta["errore"] == "argomento_non_valido"
    assert "articolo" in risposta["messaggio"] and "guida_turistica" in risposta["messaggio"]


def test_versione_non_intera_e_un_errore_e_vuota_significa_nessun_filtro():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    ricerca = _ricerca(handler)
    for versione in ("912378", 1.5, True, [1]):
        risposta = ricerca.cerca("basilica", versione=versione)
        assert risposta["errore"] == "argomento_non_valido", versione
        assert "versione" in risposta["messaggio"] and "intero" in risposta["messaggio"]
    assert richieste == []  # nessuna chiamata a Qdrant per i valori non validi
    ricerca.cerca("basilica", versione=None, tipo_documento="")
    assert "filter" not in _corpo(richieste[0])


def test_versione_senza_chunk_corrispondenti_e_nessun_risultato():
    risposta = _ricerca(lambda r: _qdrant()).cerca("basilica", versione=1)
    assert risposta["errore"] == "nessun_risultato" and risposta["risultati"] == []


def test_la_funzione_del_server_mantiene_i_primi_quattro_parametri_e_aggiunge_i_filtri_in_coda():
    import inspect

    from mcp_server import ricerca_qdrant

    parametri = list(inspect.signature(ricerca_qdrant.cerca).parameters)
    assert parametri[:4] == ["query", "localita", "sezione", "k"]  # firma concordata con il collega
    assert parametri[4:] == ["versione", "tipo_documento"]


def test_senza_filtri_la_richiesta_non_ha_il_campo_filter():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    _ricerca(handler).cerca("basilica", "  ", "", 5)
    assert "filter" not in _corpo(richieste[0])


def test_localita_non_coperta_non_chiama_qdrant():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", "Venezia", "", 5)
    assert risposta["risultati"] == []
    assert risposta["errore"] == "localita_non_coperta"
    assert "Venezia" in risposta["messaggio"]
    # il messaggio elenca i valori validi: il modello può correggersi
    assert "Cividale del Friuli" in risposta["messaggio"] and "Valvasone Arzene" in risposta["messaggio"]


def test_sezione_sconosciuta_elenca_quelle_valide():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    risposta = _ricerca(handler).cerca("basilica", "", "Attrazioni", 5)
    assert risposta["errore"] == "argomento_non_valido"
    assert "Cosa vedere" in risposta["messaggio"] and "Dove mangiare" in risposta["messaggio"]


def test_k_oltre_il_massimo_viene_ridotto_e_la_riduzione_e_scritta_nel_risultato():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    risposta = _ricerca(handler).cerca("basilica", "", "", 15)
    assert _corpo(richieste[0])["limit"] == 10  # il limite lo impone il codice
    assert risposta["errore"] is None and len(risposta["risultati"]) == 1
    assert (risposta["k_richiesto"], risposta["k_usato"]) == (15, 10)
    assert "15" in risposta["messaggio"] and "10" in risposta["messaggio"] and "ridotto" in risposta["messaggio"]


def test_k_sotto_il_minimo_viene_portato_a_uno():
    richieste = []

    def handler(richiesta):
        richieste.append(richiesta)
        return _qdrant(_punto())

    for k in (0, -3):
        risposta = _ricerca(handler).cerca("basilica", "", "", k)
        assert _corpo(richieste[-1])["limit"] == 1
        assert (risposta["k_richiesto"], risposta["k_usato"]) == (k, 1)
        assert "portato a 1" in risposta["messaggio"]


def test_k_nei_limiti_non_ha_avvisi():
    risposta = _ricerca(lambda r: _qdrant(_punto())).cerca("basilica", "", "", 10)
    assert risposta["messaggio"] is None
    assert (risposta["k_richiesto"], risposta["k_usato"]) == (10, 10)


def test_k_non_intero_e_un_errore():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    ricerca = _ricerca(handler)
    for k in ("5", 2.5, True, None):
        risposta = ricerca.cerca("basilica", "", "", k)
        assert risposta["errore"] == "argomento_non_valido", k
        assert "numero intero tra 1 e 10" in risposta["messaggio"]


def test_i_metadati_mancanti_nel_payload_diventano_none_senza_scartare_il_passaggio():
    punto = _punto()
    for chiave in ("title", "subsection", "version", "chunk_index"):
        del punto["payload"][chiave]
    risposta = _ricerca(lambda r: _qdrant(punto)).cerca("basilica", "", "", 5)
    record = risposta["risultati"][0]
    assert record["testo"] == "La Basilica." and record["localita"] == "Aquileia"
    assert (record["titolo"], record["sottosezione"], record["versione"], record["indice_chunk"]) == (None,) * 4


def test_collezione_assente_ha_un_messaggio_dedicato():
    risposta = _ricerca(lambda r: httpx.Response(404, json={"status": {"error": "Not found"}})).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"
    assert risposta["risultati"] == []
    assert "indice dei documenti non è stato ancora creato" in risposta["messaggio"]
    assert "'c'" in risposta["messaggio"]  # nome della collezione


def test_query_vuota():
    def handler(richiesta):
        raise AssertionError("non deve chiamare Qdrant")

    for query in ("", "   ", None):
        assert _ricerca(handler).cerca(query, "", "", 5)["errore"] == "argomento_non_valido"


def test_nessun_risultato_se_qdrant_non_trova_nulla():
    risposta = _ricerca(lambda r: _qdrant()).cerca("pizza", "", "", 5)
    assert risposta["risultati"] == []
    assert risposta["errore"] == "nessun_risultato"
    assert risposta["messaggio"]


def test_la_soglia_scarta_i_passaggi_poco_pertinenti():
    def handler(richiesta):
        return _qdrant(_punto(score=0.9), _punto("Udine", score=0.6), _punto("Grado", score=0.4))

    assert [r["localita"] for r in _ricerca(handler, soglia=0.5).cerca("x", "", "", 5)["risultati"]] == [
        "Aquileia",
        "Udine",
    ]
    assert _ricerca(handler, soglia=0.95).cerca("x", "", "", 5)["errore"] == "nessun_risultato"


def test_punti_con_payload_incompleto_sono_scartati():
    senza_url = _punto("Udine")
    del senza_url["payload"]["source"]
    risposta = _ricerca(lambda r: _qdrant(senza_url, _punto("Grado"))).cerca("x", "", "", 5)
    assert [r["localita"] for r in risposta["risultati"]] == ["Grado"]
    assert _ricerca(lambda r: _qdrant(senza_url)).cerca("x", "", "", 5)["errore"] == "nessun_risultato"


def test_qdrant_non_disponibile_diventa_risultato_con_messaggio():
    casi = {
        "errore_http": lambda r: httpx.Response(500, text="errore"),
        "collezione_assente": lambda r: httpx.Response(404, json={"status": {"error": "Not found"}}),
        "risposta_non_json": lambda r: httpx.Response(200, text="non json"),
        "senza_result": lambda r: httpx.Response(200, json={"status": "ok"}),
    }
    for nome, handler in casi.items():
        risposta = _ricerca(handler).cerca("x", "", "", 5)
        assert risposta["errore"] == "ricerca_non_disponibile", nome
        assert risposta["risultati"] == [] and risposta["messaggio"], nome


def test_connessione_rifiutata_diventa_ricerca_non_disponibile():
    def handler(richiesta):
        raise httpx.ConnectError("connessione rifiutata")

    assert _ricerca(handler).cerca("x", "", "", 5)["errore"] == "ricerca_non_disponibile"


def test_embedding_non_disponibile_diventa_ricerca_non_disponibile():
    def embed_giu(query):
        raise ErroreEmbedding("LM Studio spento")

    risposta = _ricerca(lambda r: _qdrant(), embed=embed_giu).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"


def test_mai_eccezioni_neanche_per_errori_imprevisti():
    def embed_rotto(query):
        raise RuntimeError("boom")

    risposta = _ricerca(lambda r: _qdrant(), embed=embed_rotto).cerca("x", "", "", 5)
    assert risposta["errore"] == "ricerca_non_disponibile"


def test_sezione_canonica():
    assert sezione_canonica("Cosa vedere") == "Cosa vedere"
    assert sezione_canonica("  COSA   vedere ") == "Cosa vedere"
    assert sezione_canonica("Da vedere") == "Cosa vedere"
    assert sezione_canonica("dove mangiare") == "Dove mangiare"
    assert sezione_canonica("Attrazioni") is None
    assert len(SEZIONI) == 15 and len(set(SEZIONI)) == 15
    assert "Altri progetti" not in SEZIONI


def test_crea_embed_query_aggiunge_il_prefisso_di_task():
    richieste = []

    def handler(richiesta):
        richieste.append((str(richiesta.url), json.loads(richiesta.content)))
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.5, 0.5]}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    embed = crea_embed_query("http://lm/v1/", "modello", "search_query:", client=client)
    assert embed("Cosa vedere") == [0.5, 0.5]
    assert richieste[0][0] == "http://lm/v1/embeddings"
    assert richieste[0][1] == {"model": "modello", "input": ["search_query: Cosa vedere"]}
    crea_embed_query("http://lm/v1", "m", "", client=client)("Cosa vedere")
    assert richieste[1][1]["input"] == ["Cosa vedere"]


def test_crea_embed_query_errore_http():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(ErroreEmbedding, match="non disponibile"):
        crea_embed_query("http://lm/v1", "m", "search_query:", client=client)("x")


def test_crea_ricerca_dall_ambiente():
    assert isinstance(crea_ricerca({}), Ricerca)
    with pytest.raises(ValueError):
        crea_ricerca({"RAG_SCORE_THRESHOLD": "abc"})


def test_cerca_con_configurazione_non_valida_non_solleva():
    with patch.object(modulo, "_istanza", None), patch.dict("os.environ", {"RAG_SCORE_THRESHOLD": "abc"}):
        risposta = modulo.cerca("basilica")
    assert risposta["errore"] == "ricerca_non_disponibile"


def _carica(percorso: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, percorso)
    modulo_caricato = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo_caricato  # necessario ai @dataclass con annotazioni testuali
    spec.loader.exec_module(modulo_caricato)
    return modulo_caricato


def test_sezioni_coincidono_con_quelle_dell_ingestione():
    percorso = RADICE / "ingestion" / "ingestion" / "chunking.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    assert set(SEZIONI) == set(_carica(percorso, "chunking_ingestione").SEZIONI_ATTESE)


def test_tipo_di_documento_coincide_con_quello_dell_ingestione():
    import re

    percorso = RADICE / "ingestion" / "ingestion" / "payload.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    trovato = re.search(r'^TIPO_DOCUMENTO\s*=\s*"([^"]+)"', percorso.read_text(encoding="utf-8"), re.M)
    assert trovato is not None
    assert (trovato.group(1),) == TIPI_DOCUMENTO


def test_localita_coincidono_con_quelle_dell_ingestione():
    percorso = RADICE / "ingestion" / "ingestion" / "localita.py"
    if not percorso.exists():
        pytest.skip("ingestion/ non presente in questo ramo: eseguire dopo l'unione dei rami")
    nomi = [loc.nome for loc in _carica(percorso, "localita_ingestione").LOCALITA]
    assert nomi == list(LOCALITA_CORPUS)


# --- Catalogo località → sezioni (sotto-task 12a) ---


def _scroll(punti, prossimo=None):
    # Pagina di points/scroll: solo i payload richiesti, offset della pagina successiva (None = ultima)
    return httpx.Response(200, json={"result": {"points": punti, "next_page_offset": prossimo}, "status": "ok"})


def _p(localita, sezione):
    return {"id": str(uuid.uuid4()), "payload": {"localita": localita, "section": sezione}}


def test_catalogo_su_piu_pagine_con_sezioni_nell_ordine_canonico():
    corpi = []

    def handler(richiesta):
        assert richiesta.url.path == "/collections/c/points/scroll"
        corpi.append(_corpo(richiesta))
        if "offset" not in corpi[-1]:
            return _scroll([_p("Trieste", "Dove mangiare"), _p("Aquileia", "Cosa vedere")], prossimo="p2")
        return _scroll([_p("Trieste", "Da sapere"), _p("Trieste", "Dove mangiare")])

    catalogo = _ricerca(handler, catalogo=None)._catalogo()
    assert catalogo == {"Aquileia": ["Cosa vedere"], "Trieste": ["Da sapere", "Dove mangiare"]}
    assert list(catalogo) == ["Aquileia", "Trieste"]
    assert corpi[0]["with_payload"] == ["localita", "section"] and corpi[0]["with_vector"] is False
    assert corpi[1]["offset"] == "p2"
    assert SEZIONI.index("Da sapere") < SEZIONI.index("Dove mangiare")


def test_catalogo_ignora_i_punti_incompleti():
    incompleti = [{"id": "x", "payload": {"localita": "Aquileia"}}, {"id": "y", "payload": {"section": "Acquisti"}},
                  {"id": "z"}]
    catalogo = _ricerca(lambda r: _scroll([*incompleti, _p("Aquileia", "Acquisti")]), catalogo=None)._catalogo()
    assert catalogo == {"Aquileia": ["Acquisti"]}


def test_catalogo_letto_una_sola_volta():
    chiamate = []

    def handler(richiesta):
        chiamate.append(richiesta)
        return _scroll([_p("Aquileia", "Cosa vedere")])

    ricerca = _ricerca(handler, catalogo=None)
    assert ricerca._catalogo() == ricerca._catalogo()
    assert len(chiamate) == 1


def test_catalogo_con_qdrant_in_errore_non_resta_in_memoria():
    risposte = [httpx.Response(500), _scroll([_p("Aquileia", "Cosa vedere")])]
    ricerca = _ricerca(lambda r: risposte.pop(0), catalogo=None)
    with pytest.raises(ErroreQdrant):
        ricerca._catalogo()
    assert ricerca._catalogo() == {"Aquileia": ["Cosa vedere"]}


def test_catalogo_con_collezione_assente_dice_ricerca_non_disponibile():
    with pytest.raises(modulo.ErroreStrumento) as errore:
        _ricerca(lambda r: httpx.Response(404), catalogo=None)._catalogo()
    assert errore.value.codice == "ricerca_non_disponibile"
    assert "'c' assente" in errore.value.messaggio


# --- Affinamento e soglia di accettazione (sotto-task 12b, variante 1) ---

CATALOGO_PICCOLO = [("Aquileia", "Cosa vedere"), ("Aquileia", "Da sapere"), ("Aquileia", "Dove mangiare"),
                    ("Trieste", "Dove mangiare"), ("Trieste", "Come arrivare"), ("Udine", "Cosa vedere"),
                    ("Grado", "Cosa vedere")]


def _con(*punti, catalogo=CATALOGO_PICCOLO, **kw):
    chiamate = []

    def handler(richiesta):
        chiamate.append(richiesta.url.path)
        return _qdrant(*punti)

    return _ricerca(handler, catalogo=catalogo, **kw), chiamate


def test_senza_sezione_affina_proponendo_le_localita_dei_risultati():
    punti = [_punto("Trieste", "Dove mangiare", score=0.9), _punto("Aquileia", "Dove mangiare", score=0.85),
             _punto("Trieste", "Dove mangiare", score=0.8), _punto("Udine", "Cosa vedere", score=0.7),
             _punto("Grado", "Cosa vedere", score=0.6)]
    ricerca, _ = _con(*punti)
    risposta = ricerca.cerca("dove mangiare", "", "", 5)
    assert risposta["errore"] is None and len(risposta["risultati"]) == 5  # i passaggi restano
    assert risposta["affinamento"] == {
        "necessario": True,
        "motivo": "senza_sezione",
        "filtri_proposti": [
            {"localita": "Trieste", "sezioni": ["Come arrivare", "Dove mangiare"]},
            {"localita": "Aquileia", "sezioni": ["Da sapere", "Cosa vedere", "Dove mangiare"]},
            {"localita": "Udine", "sezioni": ["Cosa vedere"]},
        ],
    }


def test_senza_sezione_con_localita_propone_le_sezioni_di_quella_localita():
    ricerca, _ = _con(_punto("Aquileia", "Cosa vedere", score=0.95))
    affinamento = ricerca.cerca("basilica", "Aquileia", "", 5)["affinamento"]
    assert affinamento == {"necessario": True, "motivo": "senza_sezione",
                           "filtri_proposti": [{"localita": "Aquileia",
                                                "sezioni": ["Da sapere", "Cosa vedere", "Dove mangiare"]}]}


def test_localita_e_sezione_sopra_soglia_accettato_anche_esattamente_sulla_soglia():
    for score in (0.9, 0.74):
        ricerca, _ = _con(_punto("Aquileia", "Cosa vedere", score=score))
        affinamento = ricerca.cerca("basilica", "Aquileia", "Cosa vedere", 5)["affinamento"]
        assert affinamento == {"necessario": False, "motivo": None, "filtri_proposti": []}


def test_localita_e_sezione_sotto_soglia_propone_le_altre_sezioni():
    ricerca, _ = _con(_punto("Aquileia", "Cosa vedere", score=0.739))
    risposta = ricerca.cerca("basilica", "Aquileia", "Cosa vedere", 5)
    assert risposta["errore"] is None and risposta["risultati"]
    assert risposta["affinamento"] == {"necessario": True, "motivo": "sotto_soglia",
                                       "filtri_proposti": [{"localita": "Aquileia",
                                                            "sezioni": ["Da sapere", "Dove mangiare"]}]}


def test_solo_sezione_non_basta_per_accettare_variante_1():
    ricerca, _ = _con(_punto("Trieste", "Dove mangiare", score=0.95), _punto("Aquileia", "Dove mangiare", score=0.8))
    affinamento = ricerca.cerca("ristoranti", "", "Dove mangiare", 5)["affinamento"]
    assert affinamento["necessario"] is True and affinamento["motivo"] == "senza_localita"
    assert [f["localita"] for f in affinamento["filtri_proposti"]] == ["Trieste", "Aquileia"]


def test_sezione_assente_per_la_localita_risponde_subito_con_le_sezioni_valide():
    embed_chiamato = []
    ricerca, chiamate = _con(_punto(), embed=lambda q: embed_chiamato.append(q) or [1.0])
    risposta = ricerca.cerca("dove dormire", "Aquileia", "Dove alloggiare", 5)
    assert risposta["errore"] == "nessun_risultato" and risposta["risultati"] == []
    assert "Da sapere, Cosa vedere, Dove mangiare" in risposta["messaggio"]
    assert risposta["filtri_proposti"] == [{"localita": "Aquileia",
                                           "sezioni": ["Da sapere", "Cosa vedere", "Dove mangiare"]}]
    assert embed_chiamato == [] and chiamate == []  # né embedding né ricerca


def test_nulla_sopra_il_pavimento_con_localita_propone_le_sue_sezioni():
    ricerca, _ = _con(_punto("Aquileia", score=0.3), soglia=0.5)
    risposta = ricerca.cerca("anagrafe", "Aquileia", "", 5)
    assert risposta["errore"] == "nessun_risultato"
    assert risposta["filtri_proposti"] == [{"localita": "Aquileia",
                                           "sezioni": ["Da sapere", "Cosa vedere", "Dove mangiare"]}]


def test_nulla_sopra_il_pavimento_senza_localita_non_propone_filtri():
    ricerca, _ = _con(_punto("Aquileia", score=0.3), soglia=0.5)
    risposta = ricerca.cerca("anagrafe", "", "", 5)
    assert risposta["errore"] == "nessun_risultato" and "filtri_proposti" not in risposta


def test_soglia_di_accettazione_dall_ambiente():
    assert crea_ricerca({})._soglia_accettazione == 0.74
    assert crea_ricerca({"RAG_SOGLIA_ACCETTAZIONE": "0.8"})._soglia_accettazione == 0.8
    with pytest.raises(ValueError):
        crea_ricerca({"RAG_SOGLIA_ACCETTAZIONE": "abc"})
