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
        # Legge le variabili d'ambiente; quelle assenti o vuote prendono il default, poi controlla gli intervalli
        d = cls()
        return cls(
            geocoding_url=_leggi("OPENMETEO_GEOCODING_URL", d.geocoding_url, str),
            forecast_url=_leggi("OPENMETEO_FORECAST_URL", d.forecast_url, str),
            timeout_s=_leggi("OPENMETEO_TIMEOUT_S", d.timeout_s, float, lambda v: v > 0, "maggiore di 0"),
            regione=_leggi("REGIONE", d.regione, str),
            orizzonte_giorni=_leggi("METEO_ORIZZONTE_GIORNI", d.orizzonte_giorni, int,
                                    lambda v: 1 <= v <= 16, "tra 1 e 16 (limite di Open-Meteo)"),
            limite_giornaliero=_leggi("METEO_LIMITE_GIORNALIERO", d.limite_giornaliero, int,
                                      lambda v: v >= 0, "maggiore o uguale a 0"),
            percorso_contatore=_leggi("METEO_CONTATORE", d.percorso_contatore, str),
            ricerca_finta=_leggi("RICERCA_FINTA", d.ricerca_finta, _booleano),
            fuso_orario=_leggi("FUSO_ORARIO", d.fuso_orario, str),
        )


def _leggi(nome: str, default, converti, valido=None, regola: str = ""):
    # Valore della variabile `nome` convertito; assente o vuota → default; non valida → ValueError che la nomina
    grezzo = os.environ.get(nome, "").strip()
    if not grezzo:
        return default
    try:
        valore = converti(grezzo)
    except ValueError:
        raise ValueError(f"{nome} non valida: '{grezzo}'") from None
    if valido is not None and not valido(valore):
        raise ValueError(f"{nome} non valida: '{grezzo}' (deve essere {regola})")
    return valore
