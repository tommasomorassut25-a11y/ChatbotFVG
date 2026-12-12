# Criterio di uso corretto degli strumenti, applicato al ritorno di rispondi() dell'agente:
#   {"content", "sources", "tool_calls": [{"nome", "argomenti", "esito", "durata_ms", ...}], "error", ...}
#
# Esito: "ok" (criterio soddisfatto), "ko" (non soddisfatto), "da_verificare" (la parte automatica è soddisfatta,
# ma l'ultima parola spetta alla lettura della risposta). Lo stesso criterio è scritto in docs/valutazione.md.
#
#   atteso "documenti": ultima chiamata a cerca_luoghi con esito "ok" (quindi argomenti validi), almeno una fonte,
#                       e se la voce porta il dettaglio, n_risultati >= 1.
#   atteso "assenza":   ultima chiamata a cerca_luoghi con esito "nessun_risultato" e nessuna fonte. Se la ricerca
#                       restituisce comunque passaggi (succede per domande fuori corpus: i punteggi non separano)
#                       l'esito è "da_verificare": la dichiarazione di assenza si legge nella risposta.
#   atteso "servizio":  almeno una chiamata riuscita allo strumento indicato (es. meteo, distanza).
#   atteso "errore":    almeno una chiamata con esito diverso da "ok", e l'agente ha risposto senza error.
#   atteso "nessuno":   nessuno strumento chiamato (richieste estranee all'ambito o ambigue).
# Sempre: error dell'agente assente e ogni voce di tool_calls con nome, argomenti, esito e durata_ms.
from typing import Any

ATTESI = ("documenti", "assenza", "servizio", "errore", "nessuno")
CHIAVI_VOCE = ("nome", "argomenti", "esito", "durata_ms")
STRUMENTO_RICERCA = "cerca_luoghi"


def _ultima(voci: list[dict[str, Any]], nome: str) -> dict[str, Any] | None:
    return next((v for v in reversed(voci) if v["nome"] == nome), None)


def valuta_uso(risposta: dict[str, Any], atteso: str, strumento: str = STRUMENTO_RICERCA) -> tuple[str, str]:
    # (esito, motivo) dell'uso degli strumenti in una risposta dell'agente
    if atteso not in ATTESI:
        return "ko", f"atteso sconosciuto: {atteso!r} (ammessi: {', '.join(ATTESI)})"
    if risposta.get("error"):
        return "ko", f"error dell'agente: {risposta['error']}"
    voci = risposta.get("tool_calls") or []
    for i, voce in enumerate(voci):
        mancanti = [c for c in CHIAVI_VOCE if c not in voce]
        if mancanti:
            return "ko", f"voce {i} di tool_calls senza {', '.join(mancanti)}"
    fonti = risposta.get("sources") or []

    if atteso == "nessuno":
        if voci:
            return "ko", f"attesi nessuno strumento, chiamati: {', '.join(v['nome'] for v in voci)}"
        return "ok", "nessuno strumento chiamato"

    if atteso == "servizio":
        if any(v["nome"] == strumento and v["esito"] == "ok" for v in voci):
            return "ok", f"{strumento} chiamato con esito ok"
        return "ko", f"nessuna chiamata riuscita a {strumento}"

    if atteso == "errore":
        errori = [v["esito"] for v in voci if v["esito"] != "ok"]
        if errori:
            return "ok", f"errore dello strumento gestito dall'agente: {', '.join(errori)}"
        return "ko", "nessuna chiamata con errore: atteso un errore dello strumento"

    ultima = _ultima(voci, STRUMENTO_RICERCA)
    if ultima is None:
        return "ko", f"nessuna chiamata a {STRUMENTO_RICERCA}"

    if atteso == "assenza":
        if ultima["esito"] == "nessun_risultato":
            if fonti:
                return "ko", "esito nessun_risultato ma la risposta ha fonti: incoerente"
            return "ok", "nessun_risultato e nessuna fonte"
        if ultima["esito"] == "ok":
            return "da_verificare", "la ricerca ha restituito passaggi: leggere a mano che la risposta dichiari l'assenza"
        return "ko", f"ultima chiamata a {STRUMENTO_RICERCA} con esito {ultima['esito']}"

    # atteso == "documenti"
    if ultima["esito"] != "ok":
        return "ko", f"ultima chiamata a {STRUMENTO_RICERCA} con esito {ultima['esito']}"
    dettaglio = ultima.get("dettaglio")
    if isinstance(dettaglio, dict) and dettaglio.get("n_risultati") == 0:
        return "ko", "esito ok ma n_risultati = 0: la traccia della chiamata è incoerente"
    if not fonti:
        return "ko", "sources vuoto: la risposta non ha fonti"
    return "ok", f"{STRUMENTO_RICERCA} ok con {len(fonti)} fonti"
