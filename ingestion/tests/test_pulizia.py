from ingestion.pulizia import pulisci


def test_rimuove_il_marcatore_numerico_delle_voci():
    grezzo = "== Cosa vedere ==\n\n 1 Basilica patriarcale, Piazza Capitolo.\n\n 2 Battistero, Piazza Capitolo."
    assert pulisci(grezzo) == (
        "== Cosa vedere ==\n\nBasilica patriarcale, Piazza Capitolo.\n\nBattistero, Piazza Capitolo."
    )


def test_non_tocca_i_numeri_a_inizio_paragrafo_senza_spazio_iniziale():
    assert pulisci("12 comuni formano la valle.") == "12 comuni formano la valle."


def test_marcatori_senza_spazio_iniziale_restano_per_non_corrompere_il_testo():
    # Nelle liste brevi (Farmacia, Poste...) il marcatore non ha spazio iniziale: resta (rumore innocuo).
    assert pulisci("Farmacia\n\n4 Marcon, Via Mistruzzi 18.") == "Farmacia\n\n4 Marcon, Via Mistruzzi 18."
    assert pulisci("25 Aprile: festa della Liberazione.") == "25 Aprile: festa della Liberazione."


def test_normalizza_spazi_righe_vuote_e_spazi_non_separabili():
    grezzo = "Riga con   spazi  \r\n\r\n\r\n\r\nAltra riga\t\tfinale  "
    assert pulisci(grezzo) == "Riga con spazi\n\nAltra riga finale"


def test_e_idempotente():
    grezzo = "== A ==\n\n 1 Voce uno.\n\n\n\n 2 Voce due.  "
    assert pulisci(pulisci(grezzo)) == pulisci(grezzo)
