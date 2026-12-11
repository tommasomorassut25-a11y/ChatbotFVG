"""Livello B: misura i coseni grezzi dei casi di casi_scala.json in tre regimi.

Uso: python -I misura_scala.py <radice worktree rag-ricerca> <uscita.jsonl>
Regimi: nessuno (tutti), localita (pertinenti + estranee C), localita_sezione (solo pertinenti).
"""
import json
import sys
from pathlib import Path

radice = Path(sys.argv[1])
sys.path.insert(0, str(radice / "mcp_server"))
from mcp_server.ricerca_qdrant import Ricerca, crea_embed_query  # noqa: E402

embed = crea_embed_query("http://localhost:1234/v1", "text-embedding-nomic-embed-text-v1.5", "search_query:")
ricerca = Ricerca("http://localhost:6333", "wikivoyage_fvg", embed, soglia=0.0)
casi = json.loads((radice / "mcp_server/tests/casi_scala.json").read_text(encoding="utf-8"))


def regimi(caso):
    yield "nessuno", {}
    if "localita" in caso:
        yield "localita", {"localita": caso["localita"]}
    if caso["etichetta"] == "pertinente":
        yield "localita_sezione", {"localita": caso["localita"], "sezione": caso["attese"][0]["sezione"]}


def rango_atteso(caso, risultati):
    attese = {(a["localita"], a["sezione"]) for a in caso.get("attese", [])}
    for i, r in enumerate(risultati, 1):
        if (r["localita"], r["sezione"]) in attese:
            return i
    return None


errori = 0
with open(sys.argv[2], "w", encoding="utf-8") as uscita:
    for caso in casi:
        for regime, filtri in regimi(caso):
            risposta = ricerca.cerca(caso["query"], k=10, **filtri)
            ris = risposta["risultati"]
            if risposta.get("errore"):
                errori += 1
            riga = {
                "id": caso["id"], "etichetta": caso["etichetta"], "gruppo": caso["gruppo"],
                "meta": caso["meta"], "regime": regime, "errore": risposta.get("errore"),
                "top1": ris[0]["punteggio"] if ris else None,
                "punteggi": [r["punteggio"] for r in ris],
                "top1_fonte": f'{ris[0]["localita"]} › {ris[0]["sezione"]}' if ris else None,
                "rango_atteso": rango_atteso(caso, ris),
            }
            uscita.write(json.dumps(riga, ensure_ascii=False) + "\n")
print(f"misure scritte; risposte con errore: {errori}")
