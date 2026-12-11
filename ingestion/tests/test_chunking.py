from ingestion.chunking import SEZIONI_ATTESE, SEZIONE_INTRO, _nome_voce, spezza_in_chunk


def _chunk(testo, min_chars=250, max_chars=2000, overlap_chars=200, merge_chars=1200):
    return spezza_in_chunk(testo, min_chars, max_chars, overlap_chars, merge_chars)


def _come_arrivare(n):
    # n sottosezioni da 300 caratteri ciascuna
    nomi = ["In aereo", "In auto", "In treno", "In bici"]
    return "== Come arrivare ==\n" + "\n".join(f"=== {nome} ===\n{'x' * 300}" for nome in nomi[:n])


def _voce_lunga():
    frasi = " ".join(f"Questa è la frase {i} della descrizione." for i in range(1, 80))
    return "Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo, 1. " + frasi


def test_sezioni_e_sottosezioni_abbastanza_lunghe_restano_separate():
    testo = "== Cosa vedere ==\n" + "A" * 700 + "\n\n=== Chiese ===\n" + "B" * 700
    chunk = _chunk(testo)
    assert [(c.section, c.subsection) for c in chunk] == [
        ("Cosa vedere", None),
        ("Cosa vedere", "Chiese"),
    ]


def test_sottosezioni_piccole_dello_stesso_h2_si_fondono_con_il_titolo():
    testo = (
        "== Come arrivare ==\n"
        "=== In auto ===\nSi prende la A4 fino all'uscita.\n"
        "=== In treno ===\nStazione FS a 2 km.\n"
        "=== In aereo ===\nAeroporto di Ronchi."
    )
    chunk = _chunk(testo)
    assert len(chunk) == 1
    assert chunk[0].section == "Come arrivare"
    assert chunk[0].subsection is None
    assert "In treno\nStazione FS a 2 km." in chunk[0].text
    assert "In aereo\nAeroporto di Ronchi." in chunk[0].text


def test_sottosezioni_si_accorpano_fino_al_limite_di_accorpamento():
    assert len(_chunk(_come_arrivare(3))) == 1  # 930 caratteri, entro 1200
    assert len(_chunk(_come_arrivare(4))) == 2  # 1240 caratteri: la quarta resta a parte
    assert len(_chunk(_come_arrivare(3), merge_chars=500)) == 3  # limite più basso: nessun accorpamento


def test_il_limite_di_accorpamento_non_supera_il_massimo():
    testo = "== Come arrivare ==\n=== In auto ===\n" + "a" * 400 + "\n=== In treno ===\n" + "b" * 400
    assert len(spezza_in_chunk(testo, 250, 700, 100, 5000)) == 2  # il limite effettivo è 700
    assert len(spezza_in_chunk(testo, 250, 2000, 100, 5000)) == 1


def test_sezione_lunga_si_spezza_ai_confini_di_voce():
    voci = [lettera * 700 for lettera in "ABCDE"]
    chunk = _chunk("== Cosa vedere ==\n" + "\n\n".join(voci))
    assert len(chunk) == 3
    assert all(len(c.text) <= 2000 for c in chunk)
    for voce in voci:  # ogni voce compare intera in uno e un solo chunk
        assert sum(voce in c.text for c in chunk) == 1
    assert all(c.subsection is None for c in chunk)


def test_paragrafo_oltre_il_massimo_si_spezza_per_frase_con_overlap():
    s1 = ("alfa " * 130).strip() + "."
    s2 = ("beta " * 130).strip() + "."
    s3 = ("gamma " * 130).strip() + "."
    chunk = _chunk(f"== Cosa vedere ==\n{s1} {s2} {s3}")
    assert len(chunk) == 2
    assert chunk[0].text == f"{s1} {s2}"
    assert chunk[1].text.endswith(s3)
    assert chunk[1].text.startswith("beta")  # overlap: coda del primo chunk
    assert "alfa" not in chunk[1].text
    assert len(chunk[1].text) <= 2000 + 200 + 1


def test_voce_lunga_spezzata_ripete_il_nome_in_ogni_pezzo():
    chunk = _chunk("== Cosa vedere ==\n" + _voce_lunga())
    assert len(chunk) >= 2
    assert chunk[0].text.startswith("Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo")
    for c in chunk[1:]:
        assert c.text.startswith("Basilica patriarcale di Santa Maria Assunta (continua): ")
    assert all(len(c.text) <= 2000 + 200 + 60 for c in chunk)


def test_il_nome_non_si_ripete_nelle_sezioni_narrative():
    storia = " ".join(f"Questa è la frase {i} della storia." for i in range(1, 90))
    chunk = _chunk("== Da sapere ==\nMuggia, città di confine. " + storia)
    assert len(chunk) >= 2
    assert all("(continua)" not in c.text for c in chunk)


def test_nome_voce():
    assert (
        _nome_voce("Basilica patriarcale di Santa Maria Assunta, Piazza Capitolo, 1. Testo.")
        == "Basilica patriarcale di Santa Maria Assunta"
    )
    assert _nome_voce("14 Castello di Gorizia, Borgo Castello, 36. Chi viene") == "Castello di Gorizia"
    assert _nome_voce("Duomo. Dedicato a Santa Maria Assunta.") == "Duomo"
    assert (
        _nome_voce("Cattedrale (Cattedrale Metropolitana di Santa Maria Annunziata). Edificio.")
        == "Cattedrale (Cattedrale Metropolitana di Santa Maria Annunziata)"
    )
    assert _nome_voce("Questa è una frase molto lunga che non è il nome di un luogo, ma testo.") is None
    assert _nome_voce("Nessun separatore qui") is None


def test_taglio_duro_se_non_ci_sono_confini_di_frase():
    chunk = _chunk("== Cosa vedere ==\n" + "x" * 5000)
    assert len(chunk) == 3
    assert sum(c.text.count("x") for c in chunk) >= 5000
    assert all(len(c.text) <= 2000 + 200 + 1 for c in chunk)


def test_testo_prima_della_prima_intestazione_va_in_da_sapere():
    testo = (
        "Duino è un centro del Friuli-Venezia Giulia.\n\n"
        "== Da sapere ==\n=== Cenni geografici ===\nSul litorale giuliano."
    )
    chunk = _chunk(testo)
    assert SEZIONE_INTRO == "Da sapere"
    assert len(chunk) == 1
    assert chunk[0].section == "Da sapere"
    assert chunk[0].text == (
        "Duino è un centro del Friuli-Venezia Giulia.\n\nCenni geografici\nSul litorale giuliano."
    )


def test_altri_progetti_e_scartata():
    chunk = _chunk("== Cosa vedere ==\n" + "x" * 300 + "\n\n== Altri progetti ==\nLink a Wikipedia.")
    assert [c.section for c in chunk] == ["Cosa vedere"]


def test_sezioni_vuote_sono_ignorate():
    chunk = _chunk("== Sicurezza ==\n\n\n== Acquisti ==\n" + "y" * 300)
    assert [c.section for c in chunk] == ["Acquisti"]


def test_h4_resta_nel_corpo_come_riga():
    chunk = _chunk("== Dove mangiare ==\n=== Locali ===\n==== Bar ====\nCaffè storico in piazza.")
    assert len(chunk) == 1
    assert chunk[0].subsection == "Locali"
    assert chunk[0].text == "Bar\nCaffè storico in piazza."


def test_coda_piccola_si_fonde_con_il_pezzo_precedente():
    chunk = _chunk("== Cosa vedere ==\n=== Chiese ===\n" + "C" * 1500 + "\n=== Altro ===\nPoco.")
    assert len(chunk) == 1
    assert chunk[0].subsection is None
    assert "Altro\nPoco." in chunk[0].text


def test_chunk_index_e_progressivo_su_tutta_la_pagina():
    testo = "== Cosa vedere ==\n" + "A" * 300 + "\n\n== Dove mangiare ==\n" + "B" * 300
    assert [c.chunk_index for c in _chunk(testo)] == [0, 1]


def test_le_sezioni_attese_sono_quindici_e_senza_altri_progetti():
    assert len(SEZIONI_ATTESE) == 15
    assert "Altri progetti" not in SEZIONI_ATTESE
    assert SEZIONE_INTRO in SEZIONI_ATTESE
