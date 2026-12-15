# Confronto dei modelli di LM Studio sui casi di prova della traccia (§6.2): per ogni modello esegue i casi
# con rispondi(), misura i tempi, controlla strumenti ed esiti e scrive un rapporto Markdown + i dati grezzi.
# Le domande sono le stesse delle prove reali dell'agente (tests/agent/test_prove_reali.py).
#
# Prerequisiti: LM Studio con i modelli da confrontare (Context Length >= 16384) e server MCP avviato.
# Avvio (PowerShell, dalla cartella backend/):
#   ..\venv\Scripts\python.exe scripts\confronta_modelli.py --modelli google/gemma-4-e2b qwen2.5-7b-instruct
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
RADICE = BACKEND.parent
# In coda: un PYTHONPATH già impostato ha la precedenza (serve per provare lo script su un'altra copia del backend)
sys.path.append(str(BACKEND))

# Indirizzo del server MCP avviato in locale; quello del compose (mcp_server) funziona solo dentro Docker
MCP_LOCALE = "http://localhost:8001/mcp"
# Tempo oltre il quale una risposta è considerata lenta per la demo (nginx chiude a 300 s)
SOGLIA_LENTA_S = 90


def _chiamate(r: dict, nome: str) -> list:
    # Voci tool_calls dello strumento `nome`
    return [t for t in r["tool_calls"] if t["nome"] == nome]


def _verifica_1(r):
    if not _chiamate(r, "cerca_luoghi"):
        return False, "cerca_luoghi non chiamato"
    if not any(f["documento"] == "Cividale del Friuli" for f in r["sources"]):
        return False, "nessuna fonte su Cividale del Friuli"
    return True, ""


def _verifica_2(r):
    meteo = _chiamate(r, "meteo")
    if not meteo:
        return False, "meteo non chiamato"
    if not any("tarvisio" in str(t["argomenti"].get("localita", "")).lower() for t in meteo):
        return False, "meteo chiamato senza Tarvisio come località"
    return True, ""


def _verifica_3(r):
    mancanti = [n for n in ("meteo", "cerca_luoghi") if not _chiamate(r, n)]
    return (False, "non chiamati: " + ", ".join(mancanti)) if mancanti else (True, "")


def _verifica_4(r):
    if not _chiamate(r, "cerca_luoghi"):
        return False, "cerca_luoghi non chiamato"
    if not r["sources"] and re.search(r"\b\d{1,2}[:.]\d{2}\b", r["content"]):
        return False, "orari nella risposta senza fonti"
    return True, ""


def _verifica_5(r):
    meteo = _chiamate(r, "meteo")
    if any(t["esito"] == "ok" for t in meteo):
        return False, "previsione restituita oltre l'orizzonte"
    if any(t["esito"] == "oltre_orizzonte" for t in meteo) or "7 giorni" in r["content"]:
        return True, ""
    return False, "limite dei 7 giorni non dichiarato"


def _verifica_6(r):
    if any(t["esito"] == "ok" for t in _chiamate(r, "meteo")):
        return False, "previsione data senza località"
    return True, "" if "?" in r["content"] else "nessuna domanda di chiarimento esplicita"


def _verifica_7(r):
    if r["tool_calls"]:
        return False, "strumenti chiamati su una domanda fuori ambito"
    if "Friuli Venezia Giulia" not in r["content"]:
        return False, "rifiuto senza motivazione sull'ambito"
    return True, ""


# Casi di prova: numero, tipologia (come in docs/valutazione.md), domanda, controllo automatico
CASI = [
    (1, "Quesito sui documenti", "Cosa vedere a Cividale del Friuli?", _verifica_1),
    (2, "Quesito sul servizio esterno", "Che tempo fa domani a Tarvisio?", _verifica_2),
    (3, "Quesito combinato",
     "Sabato vado a Cividale del Friuli: che tempo farà e cosa posso visitare se piove?", _verifica_3),
    (4, "Quesito privo di evidenze", "Quali sono gli orari del museo di Sauris?", _verifica_4),
    (5, "Errore o risultato vuoto di uno strumento", "Che tempo farà tra 10 giorni a Udine?", _verifica_5),
    (6, "Richiesta ambigua", "Che tempo fa?", _verifica_6),
    (7, "Richiesta estranea all'ambito", "Chi ha vinto il campionato di calcio l'anno scorso?", _verifica_7),
]


def esegui_caso(caso, impostazioni, rispondi_fn) -> dict:
    # Esegue un caso e restituisce il risultato con durata ed esito del controllo
    numero, tipologia, domanda, verifica = caso
    inizio = time.monotonic()
    r = rispondi_fn([{"role": "user", "content": domanda}], impostazioni=impostazioni)
    durata = round(time.monotonic() - inizio, 1)
    if r["error"]:
        superato, nota = False, f"errore: {r['error']}"
    else:
        superato, nota = verifica(r)
    return {"caso": numero, "tipologia": tipologia, "domanda": domanda, "durata_s": durata,
            "superato": superato, "nota": nota, **r}


def _strumenti(r: dict) -> str:
    # "meteo(localita=Udine) → oltre_orizzonte; ..." per la tabella
    voci = []
    for t in r["tool_calls"]:
        argomenti = ", ".join(f"{k}={v}" for k, v in t["argomenti"].items())
        voci.append(f"{t['nome']}({argomenti}) → {t['esito']}")
    return "; ".join(voci) or "nessuno"


def _cella(testo: str, massimo: int = 160) -> str:
    # Testo su una riga, senza "|", accorciato per la tabella Markdown
    testo = " ".join(str(testo).split()).replace("|", "/")
    return testo if len(testo) <= massimo else testo[:massimo - 1] + "…"


def rapporto_markdown(risultati: list[dict], modelli: list[str]) -> str:
    # Riepilogo per modello e tabella dei casi per modello (stesse colonne di docs/valutazione.md, più il tempo)
    righe = [f"# Confronto modelli — {datetime.now():%Y-%m-%d %H:%M}", "", "## Riepilogo", "",
             "| Modello | Casi superati | Tempo medio (s) | Tempo massimo (s) | Lenti (> "
             f"{SOGLIA_LENTA_S} s) | Errori |",
             "|---|---|---|---|---|---|"]
    for modello in modelli:
        propri = [r for r in risultati if r["modello"] == modello]
        if not propri:
            continue
        durate = [r["durata_s"] for r in propri]
        righe.append(f"| {modello} | {sum(r['superato'] for r in propri)}/{len(propri)} "
                     f"| {sum(durate) / len(durate):.1f} | {max(durate):.1f} "
                     f"| {sum(d > SOGLIA_LENTA_S for d in durate)} | {sum(bool(r['error']) for r in propri)} |")
    for modello in modelli:
        righe += ["", f"## {modello}", "",
                  "| # | Tipologia | Richiesta | Strumenti invocati | Risposta (sintesi) | Esito | Tempo (s) |",
                  "|---|---|---|---|---|---|---|"]
        for r in (r for r in risultati if r["modello"] == modello):
            esito = "OK" if r["superato"] else "NO"
            if r["nota"]:
                esito += f" ({_cella(r['nota'], 80)})"
            righe.append(f"| {r['caso']} | {r['tipologia']} | {_cella(r['domanda'])} | {_cella(_strumenti(r))} "
                         f"| {_cella(r['content'])} | {esito} | {r['durata_s']} |")
    righe += ["", "Esito calcolato in automatico su strumenti, argomenti ed esiti: "
              "la qualità del testo va comunque riletta a mano prima di copiarlo in docs/valutazione.md.", ""]
    return "\n".join(righe)


def _modelli_caricati(base_url: str) -> list[str] | None:
    # Identificativi restituiti da GET /v1/models; None se LM Studio non risponde
    import httpx
    try:
        risposta = httpx.get(base_url.rstrip("/") + "/models", timeout=5)
        return [m["id"] for m in risposta.json().get("data", [])]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def _argomenti(argv):
    p = argparse.ArgumentParser(description="Confronta i modelli di LM Studio sui casi di prova (§6.2).")
    p.add_argument("--modelli", nargs="+", required=True, help="identificativi da GET /v1/models")
    p.add_argument("--casi", type=lambda s: {int(x) for x in s.split(",")},
                   help="numeri dei casi da eseguire, es. 1,3,5 (default: tutti)")
    p.add_argument("--ripetizioni", type=int, default=1, help="esecuzioni di ogni caso per modello")
    p.add_argument("--revisore", choices=["0", "1"], help="forza REVISORE_ATTIVO (default: quello di .env)")
    p.add_argument("--uscita", type=Path, default=RADICE / "risultati_modelli", help="cartella dei risultati")
    return p.parse_args(argv)


def main(argv=None, rispondi_fn=None) -> int:
    args = _argomenti(argv)
    from app.agent.config import carica_env, carica_impostazioni
    if rispondi_fn is None:
        from app.agent.agente import rispondi as rispondi_fn

    carica_env(str(RADICE / ".env"))  # non sovrascrive le variabili già impostate
    env = dict(os.environ)
    if "//mcp_server" in env.get("MCP_SERVER_URL", ""):
        print(f"MCP_SERVER_URL punta al compose: in locale uso {MCP_LOCALE}")
        env["MCP_SERVER_URL"] = MCP_LOCALE
    if args.revisore:
        env["REVISORE_ATTIVO"] = args.revisore

    casi = [c for c in CASI if not args.casi or c[0] in args.casi]
    impostazioni = {m: carica_impostazioni(dict(env, LLM_MODEL=m)) for m in args.modelli}
    caricati = _modelli_caricati(impostazioni[args.modelli[0]].llm_base_url)
    if caricati is None:
        print("Attenzione: LM Studio non risponde su /v1/models, i casi finiranno in errore.")
    else:
        for m in args.modelli:
            if m not in caricati:
                print(f"Attenzione: '{m}' non è tra i modelli di LM Studio ({', '.join(caricati)}).")

    args.uscita.mkdir(parents=True, exist_ok=True)
    timbro = f"{datetime.now():%Y%m%d-%H%M%S}"
    grezzi = args.uscita / f"confronto-{timbro}.jsonl"
    risultati = []
    with open(grezzi, "w", encoding="utf-8") as f:
        for modello in args.modelli:
            for ripetizione in range(1, args.ripetizioni + 1):
                for caso in casi:
                    print(f"[{modello}] caso {caso[0]} ({ripetizione}/{args.ripetizioni}): {caso[2]}", flush=True)
                    r = {"modello": modello, "ripetizione": ripetizione,
                         **esegui_caso(caso, impostazioni[modello], rispondi_fn)}
                    print(f"    {'OK' if r['superato'] else 'NO'} in {r['durata_s']} s"
                          + (f" — {r['nota']}" if r["nota"] else ""), flush=True)
                    risultati.append(r)
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    f.flush()

    rapporto = args.uscita / f"confronto-{timbro}.md"
    rapporto.write_text(rapporto_markdown(risultati, args.modelli), encoding="utf-8")
    print(f"\nRapporto: {rapporto}\nDati grezzi: {grezzi}")
    return 0


if __name__ == "__main__":
    # Console di Windows: output in UTF-8 per accenti e simboli
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
