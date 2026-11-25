# Contatore giornaliero delle richieste a Open-Meteo (geocoding incluso), salvato in SQLite.
# Se il limite del giorno è raggiunto, nessuna richiesta deve partire.
import os
import sqlite3
from contextlib import closing
from datetime import date

from mcp_server.errori import LIMITE_RAGGIUNTO, ErroreStrumento


class Contatore:
    # Conta le richieste per giorno nel file SQLite `percorso`, fino a `limite`
    def __init__(self, percorso: str, limite: int):
        self.percorso = percorso  # file SQLite (cartella creata se manca)
        self.limite = limite  # richieste massime al giorno

    def _connetti(self) -> sqlite3.Connection:
        # Crea cartella e tabella se mancano; connessione nuova a ogni chiamata
        cartella = os.path.dirname(self.percorso)
        if cartella:
            os.makedirs(cartella, exist_ok=True)
        conn = sqlite3.connect(self.percorso)
        conn.execute("CREATE TABLE IF NOT EXISTS richieste (giorno TEXT PRIMARY KEY, n INTEGER)")
        return conn

    def conteggio(self, oggi: date) -> int:
        # Numero di richieste già consumate nel giorno `oggi`
        with closing(self._connetti()) as conn:
            riga = conn.execute("SELECT n FROM richieste WHERE giorno = ?", (oggi.isoformat(),)).fetchone()
        return riga[0] if riga else 0

    def consuma(self, oggi: date) -> None:
        # Registra una richiesta; a limite raggiunto solleva l'errore senza incrementare
        with closing(self._connetti()) as conn:
            with conn:  # transazione: commit alla fine del blocco
                riga = conn.execute("SELECT n FROM richieste WHERE giorno = ?", (oggi.isoformat(),)).fetchone()
                n = riga[0] if riga else 0
                if n >= self.limite:
                    raise ErroreStrumento(
                        LIMITE_RAGGIUNTO,
                        f"Raggiunto il limite giornaliero di {self.limite} richieste al servizio meteo: "
                        "riprovare domani. Il problema non riguarda la località.",
                    )
                conn.execute(
                    "INSERT INTO richieste (giorno, n) VALUES (?, 1) "
                    "ON CONFLICT(giorno) DO UPDATE SET n = n + 1",
                    (oggi.isoformat(),),
                )
