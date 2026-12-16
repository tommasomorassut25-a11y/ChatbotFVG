from ingestion.localita import LOCALITA, normalizza, trova_localita

NOMI_README = [
    "Trieste",
    "Udine",
    "Pordenone",
    "Gorizia",
    "Cividale del Friuli",
    "Aquileia",
    "Grado",
    "Lignano Sabbiadoro",
    "Palmanova",
    "San Daniele del Friuli",
    "Venzone",
    "Gemona del Friuli",
    "Tarvisio",
    "Sauris",
    "Spilimbergo",
    "Sacile",
    "Duino-Aurisina",
    "Muggia",
    "Tolmezzo",
    "Valvasone Arzene",
]


def test_il_corpus_ha_le_venti_localita_del_readme():
    assert [loc.nome for loc in LOCALITA] == NOMI_README


def test_nomi_e_titoli_sono_unici():
    assert len({normalizza(loc.nome) for loc in LOCALITA}) == 20
    assert len({loc.titolo for loc in LOCALITA}) == 20


def test_titoli_wikivoyage_diversi_dal_nome_canonico():
    diversi = {loc.nome: loc.titolo for loc in LOCALITA if loc.nome != loc.titolo}
    assert diversi == {
        "Grado": "Grado (Italia)",
        "Duino-Aurisina": "Duino",
        "Valvasone Arzene": "Valvasone",
    }


def test_normalizza_toglie_accenti_punteggiatura_e_maiuscole():
    assert normalizza("  Duino-Aurisina ") == "duino aurisina"
    assert normalizza("Friûli  Venezia-Giulia") == "friuli venezia giulia"


def test_trova_localita_per_nome_alias_e_titolo():
    assert trova_localita("cividale").nome == "Cividale del Friuli"
    assert trova_localita("DUINO").nome == "Duino-Aurisina"
    assert trova_localita("Valvasone Arzene").titolo == "Valvasone"
    assert trova_localita("grado (italia)").nome == "Grado"


def test_trova_localita_ignota():
    assert trova_localita("Venezia") is None
