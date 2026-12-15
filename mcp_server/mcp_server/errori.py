# Errori degli strumenti MCP: codici in snake_case e conversione in risultato JSON.
# Gli errori sono risultati per il modello, non eccezioni che arrivano al client.

# Codici di errore comuni a meteo, distanza e cerca_luoghi
LOCALITA_MANCANTE = "localita_mancante"
CITTA_NON_TROVATA = "citta_non_trovata"
FUORI_REGIONE = "fuori_regione"
LOCALITA_AMBIGUA = "localita_ambigua"
DATA_NON_VALIDA = "data_non_valida"
DATA_PASSATA = "data_passata"
OLTRE_ORIZZONTE = "oltre_orizzonte"
TIMEOUT_METEO = "timeout_meteo"
RETE_NON_RAGGIUNGIBILE = "rete_non_raggiungibile"
SERVIZIO_NON_DISPONIBILE = "servizio_non_disponibile"
RISPOSTA_NON_VALIDA = "risposta_non_valida"
LIMITE_RAGGIUNTO = "limite_raggiunto"
NESSUN_RISULTATO = "nessun_risultato"
LOCALITA_NON_COPERTA = "localita_non_coperta"
RICERCA_NON_DISPONIBILE = "ricerca_non_disponibile"
ARGOMENTO_NON_VALIDO = "argomento_non_valido"


class ErroreStrumento(Exception):
    # Errore previsto di uno strumento: codice, messaggio per il modello e campi aggiuntivi
    def __init__(self, codice: str, messaggio: str, **extra):
        super().__init__(f"{codice}: {messaggio}")
        self.codice = codice  # codice snake_case (una delle costanti sopra)
        self.messaggio = messaggio  # testo italiano letto dal modello
        self.extra = extra  # campi in più del risultato, es. candidati


def risultato_errore(e: ErroreStrumento) -> dict:
    # Trasforma l'errore nel dict restituito dallo strumento
    return {"errore": e.codice, "messaggio": e.messaggio, **e.extra}
