# Risoluzione di un nome di località in coordinate, limitata al Friuli Venezia Giulia.
# Regole deterministiche della spec §5.3, condivise da meteo e distanza.
import unicodedata
from dataclasses import dataclass
from datetime import date

from mcp_server.contatore import Contatore
from mcp_server.errori import (
    CITTA_NON_TROVATA,
    FUORI_REGIONE,
    LOCALITA_AMBIGUA,
    LOCALITA_MANCANTE,
    ErroreStrumento,
)
from mcp_server.impostazioni import ImpostazioniServer
from mcp_server.open_meteo import get_json

# Riquadro geografico del FVG: scarta risultati con admin1 giusto ma coordinate errate
LAT_MIN, LAT_MAX = 45.5, 46.7
LON_MIN, LON_MAX = 12.3, 13.95

# Numero massimo di candidati restituiti con localita_ambigua
MAX_CANDIDATI = 5

# Sigle delle province del FVG, usate nella forma "Località, UD"
SIGLE_PROVINCE = {"ud": "udine", "pn": "pordenone", "go": "gorizia", "ts": "trieste"}

# Qualificatori dopo la virgola che non indicano una provincia (nazione o regione): nessun filtro
QUALIFICATORI_GENERICI = {"italia", "italy", "fvg", "friuli", "friuli venezia giulia"}


@dataclass(frozen=True)
class Localita:
    # Località risolta: nome ufficiale, provincia (senza "Provincia di") e coordinate
    nome: str
    provincia: str
    lat: float
    lon: float


def normalizza(testo: str) -> str:
    # Forma di confronto: senza diacritici, minuscolo, "-" come spazio, spazi compressi
    t = unicodedata.normalize("NFKD", testo)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("-", " ")
    return " ".join(t.split())


def _provincia(risultato: dict) -> str:
    # admin2 senza il prefisso "Provincia di "
    admin2 = risultato.get("admin2") or ""
    return admin2[len("Provincia di "):] if admin2.startswith("Provincia di ") else admin2


def _e_comune(risultato: dict) -> bool:
    # Comune = feature_code PPLA* (capoluoghi e comuni) o PPLC (capitale)
    codice = risultato.get("feature_code") or ""
    return codice.startswith("PPLA") or codice == "PPLC"


def _nel_riquadro(risultato: dict) -> bool:
    # Coordinate dentro il riquadro del FVG
    lat, lon = risultato.get("latitude"), risultato.get("longitude")
    return lat is not None and lon is not None and LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


def _localita(risultato: dict) -> Localita:
    # Converte un risultato del geocoding nella dataclass Localita
    return Localita(risultato["name"], _provincia(risultato), risultato["latitude"], risultato["longitude"])


def _filtro_provincia(qualificatore: str, regione: str) -> str:
    # Testo dopo la virgola → nome di provincia normalizzato; "" se non serve filtrare
    q = normalizza(qualificatore)
    if q.startswith("provincia di "):
        q = q[len("provincia di "):]
    if q in QUALIFICATORI_GENERICI or q == regione:
        return ""
    return SIGLE_PROVINCE.get(q, q)


def _corrisponde(risultato: dict, chiave: str) -> bool:
    # Nome uguale all'input, oppure che inizia con l'input seguito da uno spazio
    n = normalizza(risultato["name"])
    return n == chiave or n.startswith(chiave + " ")


def _candidato(risultato: dict) -> dict:
    # Voce della lista candidati di localita_ambigua
    return {"localita": risultato["name"], "provincia": _provincia(risultato)}


def risolvi_localita(
    testo: str,
    contatore: Contatore,
    impostazioni: ImpostazioniServer,
    oggi: date,
    transport=None,
) -> Localita:
    # Restituisce la località FVG corrispondente a `testo` o solleva ErroreStrumento
    if not testo or not testo.strip():
        raise ErroreStrumento(LOCALITA_MANCANTE, "Località non indicata: chiedere all'utente quale località intende.")

    # "Località, provincia": il nome va nella richiesta, la provincia filtra su admin2
    nome, _, qualificatore = testo.partition(",")
    nome, qualificatore = nome.strip(), qualificatore.strip()
    chiave = normalizza(nome)
    regione = normalizza(impostazioni.regione)
    provincia = _filtro_provincia(qualificatore, regione)

    dati = get_json(
        impostazioni.geocoding_url,
        {"name": nome, "count": 100, "language": "it", "countryCode": "IT"},
        contatore,
        impostazioni.timeout_s,
        oggi,
        transport=transport,
    )
    risultati = dati.get("results") or []

    # Regola 1: solo luoghi abitati (PPL*), niente aeroporti o altro
    abitati = [r for r in risultati if (r.get("feature_code") or "").startswith("PPL")]

    # Regola 2: solo regione configurata e coordinate nel riquadro
    nella_regione = [r for r in abitati if normalizza(r.get("admin1") or "") == regione and _nel_riquadro(r)]
    # Regola 3: filtro sulla provincia indicata dopo la virgola
    in_regione = [r for r in nella_regione if not provincia or normalizza(_provincia(r)) == provincia]

    # Regola 4: scelta tra i candidati con nome esatto
    esatti = [r for r in in_regione if normalizza(r["name"]) == chiave]
    comuni_esatti = [r for r in esatti if _e_comune(r)]
    if len(comuni_esatti) == 1:
        # un solo comune: prevale sulle frazioni omonime
        return _localita(comuni_esatti[0])
    if len(comuni_esatti) > 1:
        raise ErroreStrumento(
            LOCALITA_AMBIGUA,
            f"Più comuni del Friuli Venezia Giulia si chiamano '{nome}': chiedere all'utente quale intende.",
            candidati=[_candidato(r) for r in comuni_esatti[:MAX_CANDIDATI]],
        )

    # Nessun comune esatto: frazioni esatte e località il cui nome inizia con l'input
    iniziano = [r for r in in_regione if normalizza(r["name"]).startswith(chiave + " ")]
    candidati = esatti + [r for r in iniziano if r not in esatti]
    if len(candidati) == 1:
        # un solo candidato: nessuna ambiguità
        return _localita(candidati[0])
    if candidati:
        # comuni per primi (ordinamento stabile: conserva l'ordine del geocoding)
        candidati.sort(key=lambda r: not _e_comune(r))
        raise ErroreStrumento(
            LOCALITA_AMBIGUA,
            f"Il nome '{nome}' corrisponde a più località del Friuli Venezia Giulia: "
            "chiedere all'utente quale intende.",
            candidati=[_candidato(r) for r in candidati[:MAX_CANDIDATI]],
        )

    # Località presente in FVG ma non nella provincia indicata: non è fuori regione
    if provincia and any(_corrisponde(r, chiave) for r in nella_regione):
        raise ErroreStrumento(
            CITTA_NON_TROVATA,
            f"Nessuna località '{nome}' in provincia di {qualificatore}: chiedere all'utente di verificare la provincia.",
        )

    # Regola 5: nessun candidato FVG ma luoghi in altre regioni italiane
    altrove = [r for r in abitati if normalizza(r.get("admin1") or "") != regione]
    if altrove:
        # si preferisce il risultato con il nome esatto
        scelto = next((r for r in altrove if normalizza(r["name"]) == chiave), altrove[0])
        raise ErroreStrumento(
            FUORI_REGIONE,
            f"Località fuori dal Friuli Venezia Giulia: {scelto['name']} ({scelto.get('admin1')})",
        )

    # Regola 6: nessun risultato utile
    raise ErroreStrumento(CITTA_NON_TROVATA, f"Località non trovata: '{nome}'.")
