# Costruzione dell'uscita dell'agente: lettura dei risultati degli strumenti, esiti, voci tool_calls, fonti.
# Le fonti sono costruite dal codice dai risultati di cerca_luoghi, mai dal testo del modello.
import json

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


def voce_tool_call(nome: str, argomenti: dict, risultato: dict, durata_ms: int) -> dict:
    # Voce di tool_calls nel formato del README
    return {"nome": nome, "argomenti": argomenti, "esito": esito(risultato), "durata_ms": durata_ms}


def raccogli_fonti(risultati_cerca: list[dict]) -> list[dict]:
    # Fonti uniche (documento, sezione, url) dai risultati di cerca_luoghi senza errore, in ordine di apparizione
    fonti, viste = [], set()
    for risultato in risultati_cerca:
        if not isinstance(risultato, dict) or risultato.get("errore"):
            continue
        passaggi = risultato.get("risultati")
        if not isinstance(passaggi, list):
            continue
        for p in passaggi:
            if not isinstance(p, dict):
                continue
            chiave = (p.get("localita"), p.get("sezione"), p.get("url"))
            if None in chiave or chiave in viste:
                continue
            viste.add(chiave)
            fonti.append({"documento": chiave[0], "sezione": chiave[1], "url": chiave[2]})
    return fonti
