# Costruzione dell'uscita dell'agente: lettura dei risultati degli strumenti, esiti, voci tool_calls, fonti.
# Le fonti sono costruite dal codice dai risultati di cerca_luoghi, mai dal testo del modello: il testo serve
# solo a filtrarle (fonti citate) e a controllare le citazioni (regole esatte, nessun giudizio di un modello).
import json
import re
import unicodedata

# Codice usato quando il risultato di uno strumento non è un oggetto JSON leggibile
RISPOSTA_NON_VALIDA = "risposta_non_valida"


def _testo_dei_blocchi(blocchi: list) -> str:
    # Concatena il testo dei blocchi {"type": "text", "text": ...} (formato di langchain-mcp-adapters)
    parti = []
    for b in blocchi:
        if isinstance(b, dict) and b.get("type") == "text":
            parti.append(str(b.get("text", "")))
        elif isinstance(b, str):
            parti.append(b)
    return "".join(parti)


def analizza_risultato(contenuto) -> dict:
    # Restituisce il dict del risultato; se non è leggibile, un dict d'errore (mai eccezioni)
    if isinstance(contenuto, dict):
        return contenuto
    testo = _testo_dei_blocchi(contenuto) if isinstance(contenuto, list) else contenuto
    if isinstance(testo, str):
        try:
            dati = json.loads(testo)
        except ValueError:
            dati = None
        if isinstance(dati, dict):
            return dati
    return {"errore": RISPOSTA_NON_VALIDA,
            "messaggio": f"Risultato dello strumento non leggibile: {str(testo)[:200]}"}


def esito(risultato: dict) -> str:
    # "ok" se non c'è errore, altrimenti il codice dell'errore
    return risultato.get("errore") or "ok"


# Sezioni Wikivoyage del corpus, come cerca_luoghi le restituisce (stessa lista di SEZIONI in
# mcp_server/mcp_server/ricerca_qdrant.py): servono a riconoscere le citazioni "Località, Sezione" nel testo.
# INTEGRAZIONE-RAG[gg-4]: tenere uguale a SEZIONI di mcp_server/mcp_server/ricerca_qdrant.py (docs/INTEGRAZIONE-RAG.md).
SEZIONI_CORPUS = (
    "Da sapere", "Come orientarsi", "Come arrivare", "Come spostarsi", "Cosa vedere", "Cosa fare", "Eventi e feste",
    "Acquisti", "Come divertirsi", "Dove mangiare", "Dove alloggiare", "Sicurezza", "Come restare in contatto",
    "Nei dintorni", "Informazioni utili",
)
# "Località, Sezione": la località inizia con una maiuscola e può contenere "del", "di", "d'" (San Daniele del Friuli)
_CITAZIONE = re.compile(
    r"([A-ZÀ-Ý][\w'’-]*(?:\s+(?:del|della|di|d'|[A-ZÀ-Ý][\w'’-]*))*)\s*,\s*("
    + "|".join(re.escape(s) for s in SEZIONI_CORPUS) + r")\b"
)


def _normalizza(testo: str) -> str:
    # Forma di confronto: minuscolo, senza accenti, punteggiatura come spazio, spazi compressi
    t = "".join(c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^0-9a-z]+", " ", t).split())


def _passaggi_utilizzabili(risultati_cerca: list[dict]):
    # Passaggi (dict) dei risultati di cerca_luoghi senza errore e non da affinare (lacuna 5b)
    for risultato in risultati_cerca:
        if not isinstance(risultato, dict) or risultato.get("errore"):
            continue
        affinamento = risultato.get("affinamento")
        if isinstance(affinamento, dict) and affinamento.get("necessario"):
            continue
        passaggi = risultato.get("risultati")
        if not isinstance(passaggi, list):
            continue
        yield from (p for p in passaggi if isinstance(p, dict))


def citazioni_non_valide(risposta: str, risultati_cerca: list[dict]) -> list[str]:
    # Lacuna 6a: citazioni "Località, Sezione" del testo che non corrispondono a nessun passaggio restituito
    # da cerca_luoghi (anche da affinare: conta che il passaggio sia stato recuperato). Solo diagnostica.
    recuperate = set()
    for risultato in risultati_cerca:
        if isinstance(risultato, dict) and isinstance(risultato.get("risultati"), list):
            recuperate |= {(_normalizza(str(p.get("localita", ""))), p.get("sezione"))
                           for p in risultato["risultati"] if isinstance(p, dict)}
    non_valide = []
    for localita, sezione in _CITAZIONE.findall(risposta or ""):
        testo = _normalizza(localita)
        if not any(s == sezione and l and (testo == l or testo.endswith(" " + l)) for l, s in recuperate):
            etichetta = f"{localita}, {sezione}"
            if etichetta not in non_valide:
                non_valide.append(etichetta)
    return non_valide


# --- Dati puntuali (lacuna 1, opzione 1): orari, prezzi, telefoni, anni e URL delle frasi con una citazione
# "Località, Sezione" devono comparire nel testo dei passaggi restituiti. Regole esatte, solo diagnostica.
_URL = re.compile(r"https?://[^\s)\]>]+")
_TELEFONO = re.compile(r"(?:\+39[\s.]*)?(?:\b0\d{1,4}|\b3\d{2})(?:[\s./-]?\d{2,8}){1,3}\b")
_ORARIO = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b")
_PREZZO = re.compile(r"€\s*(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*(?:€|euro\b)")
_ANNO = re.compile(r"\b(1\d{3}|20\d{2})\b")
_ORA_SEMPLICE = re.compile(r"\b(?:dalle|alle|ore|dopo le|entro le|fino alle)\s+(\d{1,2})\b")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")
_FINE_FRASE = re.compile(r"(?<=[.!?;])\s+|\n+")


def _cifre_telefono(testo: str) -> str:
    cifre = re.sub(r"\D", "", testo)
    return cifre[2:] if testo.lstrip().startswith("+39") else cifre


def _numero(testo: str) -> str:
    # "5,00" e "5" → "5"; "2.5" → "2.5"
    valore = float(testo.replace(",", "."))
    return str(int(valore)) if valore == int(valore) else str(valore)


def _togli(testo: str, inizio: int, fine: int) -> str:
    return testo[:inizio] + " " * (fine - inizio) + testo[fine:]


def _dati(testo: str) -> list[tuple[int, str, str, str]]:
    # (posizione, tipo, valore normalizzato, testo originale) dei dati puntuali; ogni carattere conta una volta sola
    trovati = []
    for tipo, schema in (("url", _URL), ("telefono", _TELEFONO), ("orario", _ORARIO), ("prezzo", _PREZZO),
                         ("anno", _ANNO), ("ora", _ORA_SEMPLICE)):
        for m in list(schema.finditer(testo)):
            originale = m.group(0).strip().rstrip(".,;:")
            if tipo == "url":
                valore = originale.rstrip("/")
            elif tipo == "telefono":
                valore = _cifre_telefono(m.group(0))
                if len(valore) < 6:
                    continue
            elif tipo == "orario":
                valore = f"{int(m.group(1))}:{m.group(2)}"
            elif tipo == "prezzo":
                valore = _numero(m.group(1) or m.group(2))
            elif tipo == "anno":
                valore = m.group(1)
            else:
                valore, originale = str(int(m.group(1))), m.group(1)
            trovati.append((m.start(), tipo, valore, originale))
            testo = _togli(testo, m.start(), m.end())
    return sorted(trovati)


def _riferimenti(risultati_cerca: list[dict]) -> dict[str, set[str]]:
    # Valori ammessi, ricavati dal testo (e dall'url) di tutti i passaggi restituiti
    rif = {"url": set(), "telefono": set(), "orario": set(), "prezzo": set(), "anno": set(), "numero": set(),
           "testo": set()}
    for risultato in risultati_cerca:
        if not isinstance(risultato, dict) or not isinstance(risultato.get("risultati"), list):
            continue
        for p in risultato["risultati"]:
            if not isinstance(p, dict):
                continue
            testo = str(p.get("testo", ""))
            rif["testo"].add(testo)
            if p.get("url"):
                rif["url"].add(str(p["url"]).rstrip("/"))
            for _, tipo, valore, _ in _dati(testo):
                if tipo in ("url", "telefono", "orario", "prezzo", "anno"):
                    rif[tipo].add(valore)
            rif["numero"] |= {_numero(n) for n in _NUMERO.findall(testo)}
    return rif


def _ammesso(tipo: str, valore: str, rif: dict[str, set[str]]) -> bool:
    if tipo == "url":
        return valore in rif["url"] or any(valore in t for t in rif["testo"])
    if tipo == "telefono":
        return valore in rif["telefono"]
    if tipo == "orario":
        ora, minuti = valore.split(":")
        return valore in rif["orario"] or (minuti == "00" and ora in rif["numero"])
    if tipo == "ora":
        return valore in rif["numero"] or any(o.split(":")[0] == valore for o in rif["orario"])
    return valore in rif[tipo]  # prezzo con prezzo, anno con anno


def dati_non_trovati(risposta: str, risultati_cerca: list[dict]) -> list[str]:
    # Dati puntuali delle frasi con citazione che non compaiono nei passaggi restituiti (nel testo della risposta)
    rif = _riferimenti(risultati_cerca)
    mancanti = []
    for frase in _FINE_FRASE.split(risposta or ""):
        if not _CITAZIONE.search(frase):
            continue
        for _, tipo, valore, originale in _dati(frase):
            if not _ammesso(tipo, valore, rif) and originale not in mancanti:
                mancanti.append(originale)
    return mancanti



# --- Fatti critici (lacuna 1, opzione B): orari, giorni, aperto/chiuso, gratuità e prezzi delle frasi con citazione
# vanno riportati tra virgolette copiando il passaggio; il testo tra virgolette deve comparire in un passaggio.
_VIRGOLETTE = re.compile(r"«([^»]+)»|“([^”]+)”|\"([^\"]+)\"")
_PAROLE_CRITICHE = re.compile(
    r"\b(?:luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|domenica|festiv[io]|feriali|"
    r"apert[oaie]|chius[oaie]|apertura|chiusura|gratuit[oaie]|gratis|a pagamento|ingresso libero)\b",
    re.IGNORECASE,
)


def fatti_critici_non_citati(risposta: str, risultati_cerca: list[dict]) -> list[str]:
    # Segnala (solo diagnostica): citazioni testuali assenti dai passaggi e fatti critici scritti fuori virgolette
    testi = [f" {_normalizza(t)} " for t in _riferimenti(risultati_cerca)["testo"]]
    segnalati: list[str] = []

    def aggiungi(voce: str) -> None:
        if voce not in segnalati:
            segnalati.append(voce)

    for frase in _FINE_FRASE.split(risposta or ""):
        if not _CITAZIONE.search(frase):
            continue
        fuori = frase
        for m in _VIRGOLETTE.finditer(frase):
            citato = next(g for g in m.groups() if g is not None)
            if not any(f" {_normalizza(citato)} " in t for t in testi):
                aggiungi(f"«{citato}» (non trovata nei passaggi)")
            fuori = _togli(fuori, m.start(), m.end())
        critici = [(m.start(), m.group(0)) for m in _PAROLE_CRITICHE.finditer(fuori)]
        critici += [(pos, originale) for pos, tipo, _, originale in _dati(fuori)
                    if tipo in ("orario", "ora", "prezzo")]
        for _, parola in sorted(critici):
            aggiungi(f"{parola} (fuori citazione)")
    return segnalati


# Campi del risultato di cerca_luoghi che la voce di tool_calls riporta nel dettaglio (se presenti)
CAMPI_DETTAGLIO = ("chiamata_id", "n_risultati", "punteggio_massimo", "k_richiesto", "k_usato")


def dettaglio_risultato(risultato: dict) -> dict | None:
    # Riepilogo della chiamata (id della ricerca, numero di passaggi, punteggio massimo, k, se serve affinare);
    # None se lo strumento non lo dà
    dettaglio = {c: risultato[c] for c in CAMPI_DETTAGLIO if c in risultato}
    affinamento = risultato.get("affinamento")
    if isinstance(affinamento, dict) and "necessario" in affinamento:
        dettaglio["affinamento_necessario"] = affinamento["necessario"]
    return dettaglio or None


def voce_tool_call(nome: str, argomenti: dict, risultato: dict, durata_ms: int,
                   id_chiamata: str | None = None, eseguita_il: str | None = None) -> dict:
    # Voce di tool_calls: i quattro campi del README più id della chiamata (assegnato dal modello),
    # orario di inizio (UTC, ISO 8601) e dettaglio del risultato
    return {"id": id_chiamata, "nome": nome, "argomenti": argomenti, "esito": esito(risultato),
            "durata_ms": durata_ms, "eseguita_il": eseguita_il, "dettaglio": dettaglio_risultato(risultato)}


def raccogli_fonti(risultati_cerca: list[dict], risposta: str | None = None) -> list[dict]:
    # Fonti uniche (documento, sezione, url) dai risultati di cerca_luoghi senza errore e non da affinare (5b),
    # in ordine di apparizione. Con `risposta`, solo quelle la cui etichetta "Località, Sezione" vi compare (5a).
    testo = f" {_normalizza(risposta)} " if risposta is not None else None
    fonti, viste = [], set()
    for p in _passaggi_utilizzabili(risultati_cerca):
        chiave = (p.get("localita"), p.get("sezione"), p.get("url"))
        if None in chiave or chiave in viste:
            continue
        if testo is not None and f" {_normalizza(f'{chiave[0]} {chiave[1]}')} " not in testo:
            continue
        viste.add(chiave)
        fonti.append({"documento": chiave[0], "sezione": chiave[1], "url": chiave[2]})
    return fonti
