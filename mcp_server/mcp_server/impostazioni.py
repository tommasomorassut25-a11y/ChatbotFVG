# Impostazioni del server MCP, lette dalle variabili d'ambiente con default interni.
import os
from dataclasses import dataclass


def _booleano(valore: str) -> bool:
    # "1"/"true" = vero, "0"/"false" = falso; altro valore = errore di configurazione
    v = valore.strip().lower()
    if v in ("1", "true"):
        return True
    if v in ("0", "false"):
        return False
    raise ValueError(f"Valore booleano non valido: '{valore}' (usare 1 o 0)")


@dataclass
class ImpostazioniServer:
    # Configurazione del server: servizi Open-Meteo, regione, limiti e ricerca
    geocoding_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    forecast_url: str = "https://api.open-meteo.com/v1/forecast"
    timeout_s: float = 10.0  # timeout delle richieste a Open-Meteo, in secondi
    regione: str = "Friuli Venezia Giulia"  # admin1 accettato dal geocoding
    orizzonte_giorni: int = 7  # previsioni da oggi fino a oggi + orizzonte
    limite_giornaliero: int = 1000  # richieste massime al giorno verso Open-Meteo
    percorso_contatore: str = "dati/meteo_richieste.sqlite"  # file SQLite del contatore
    ricerca_finta: bool = True  # True = cerca_luoghi usa i passaggi finti
    fuso_orario: str = "Europe/Rome"  # fuso con cui si calcola "oggi" (nomi IANA)

    @classmethod
    def da_ambiente(cls) -> "ImpostazioniServer":
        # Legge le variabili d'ambiente; quelle assenti prendono il default
        d = cls()
        env = os.environ.get
        return cls(
            geocoding_url=env("OPENMETEO_GEOCODING_URL", d.geocoding_url),
            forecast_url=env("OPENMETEO_FORECAST_URL", d.forecast_url),
            timeout_s=float(env("OPENMETEO_TIMEOUT_S", str(d.timeout_s))),
            regione=env("REGIONE", d.regione),
            orizzonte_giorni=int(env("METEO_ORIZZONTE_GIORNI", str(d.orizzonte_giorni))),
            limite_giornaliero=int(env("METEO_LIMITE_GIORNALIERO", str(d.limite_giornaliero))),
            percorso_contatore=env("METEO_CONTATORE", d.percorso_contatore),
            ricerca_finta=_booleano(env("RICERCA_FINTA", "1")),
            fuso_orario=env("FUSO_ORARIO", d.fuso_orario),
        )
