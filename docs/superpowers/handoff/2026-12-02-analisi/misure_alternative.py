"""Livello C, opzione 1: misure alternative al coseno, valutate SOLO sulla metà di taratura.

Uso: python -I -X utf8 misure_alternative.py <radice worktree> <misure_b.jsonl> <uscita.jsonl>
Regime realistico: pertinenti e gruppo C con filtro località, gruppi A e B senza filtro.
"""
import json
import re
import statistics as st
import sys
from pathlib import Path

radice = Path(sys.argv[1])
sys.path.insert(0, str(radice / "mcp_server"))
from mcp_server.ricerca_qdrant import Ricerca, crea_embed_query  # noqa: E402

LOCALITA = {  # nome canonico → forme da togliere dalla query (dalla più lunga)
    "Trieste": ["Trieste"], "Udine": ["Udine"], "Pordenone": ["Pordenone"], "Gorizia": ["Gorizia"],
    "Cividale del Friuli": ["Cividale del Friuli", "Cividale"], "Aquileia": ["Aquileia"], "Grado": ["Grado"],
    "Lignano Sabbiadoro": ["Lignano Sabbiadoro", "Lignano"], "Palmanova": ["Palmanova"],
    "San Daniele del Friuli": ["San Daniele del Friuli", "San Daniele"], "Venzone": ["Venzone"],
    "Gemona del Friuli": ["Gemona del Friuli", "Gemona"], "Tarvisio": ["Tarvisio"], "Sauris": ["Sauris"],
    "Spilimbergo": ["Spilimbergo"], "Sacile": ["Sacile"], "Duino-Aurisina": ["Duino-Aurisina", "Duino"],
    "Muggia": ["Muggia"], "Tolmezzo": ["Tolmezzo"], "Valvasone Arzene": ["Valvasone Arzene", "Valvasone"],
}

embed = crea_embed_query("http://localhost:1234/v1", "text-embedding-nomic-embed-text-v1.5", "search_query:")
ricerca = Ricerca("http://localhost:6333", "wikivoyage_fvg", embed, soglia=0.0)
casi = {c["id"]: c for c in json.loads((radice / "mcp_server/tests/casi_scala.json").read_text(encoding="utf-8"))}
misure = [json.loads(l) for l in open(sys.argv[2], encoding="utf-8")]


def senza_localita(query: str, loc: str) -> str:
    for forma in LOCALITA[loc]:
        query = re.sub(rf"\b(a|ad|di|da|del)?\s*{re.escape(forma)}\b", " ", query, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", query).strip(" ?") or query


def top1(query: str, **filtri) -> float | None:
    ris = ricerca.cerca(query, k=1, **filtri)["risultati"]
    return ris[0]["punteggio"] if ris else None


righe = []
for m in misure:
    if m["meta"] != "taratura":
        continue
    caso = casi[m["id"]]
    con_loc = "localita" in caso
    # regime realistico: P e C con filtro località; A e B senza filtro
    if (con_loc and m["regime"] != "localita") or (not con_loc and m["regime"] != "nessuno"):
        continue
    p = m["punteggi"]
    r = {"id": m["id"], "gruppo": m["gruppo"], "coseno": p[0],
         "gap_decimo": p[0] - p[-1], "gap_media": p[0] - st.mean(p)}
    if con_loc:
        loc = caso["localita"]
        q_nuda = senza_localita(caso["query"], loc)
        r["query_nuda"] = q_nuda
        r["senza_localita"] = top1(q_nuda, localita=loc)
        r["contrasto"] = p[0] - top1(loc, localita=loc)
    else:  # nessuna località da togliere: la query resta com'è, il contrasto non si definisce
        r["senza_localita"] = p[0]
        r["contrasto"] = None
    righe.append(r)

with open(sys.argv[3], "w", encoding="utf-8") as f:
    for r in righe:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")


def valuta(nome: str, solo_con_loc: bool = False):
    pool = [r for r in righe if r.get(nome) is not None]
    if solo_con_loc:
        pool = [r for r in pool if r["gruppo"] in ("P", "C")]
    P = [r[nome] for r in pool if r["gruppo"] == "P"]
    E = [r[nome] for r in pool if r["gruppo"] != "P"]
    auc = sum((p > e) + 0.5 * (p == e) for p in P for e in E) / (len(P) * len(E))
    soglie = sorted(set(P + E))
    acc = max(sum(p >= s for p in P) + sum(e < s for e in E) for s in soglie) / (len(P) + len(E))
    etichetta = f"{nome}{' (P vs C)' if solo_con_loc else ''}"
    print(f"{etichetta:28s} nP={len(P):2d} nE={len(E):2d}  margine={min(P) - max(E):+.3f}  "
          f"AUC={auc:.3f}  acc_max={acc:.0%}")


print("TARATURA — regime realistico (P e C con filtro località, A e B senza)")
for nome in ("coseno", "gap_decimo", "gap_media", "senza_localita"):
    valuta(nome)
print("Solo P contro C (il gruppo difficile)")
for nome in ("coseno", "gap_decimo", "gap_media", "senza_localita", "contrasto"):
    valuta(nome, solo_con_loc=True)
print("\nQuery senza località (controllo del taglio):")
for r in righe:
    if "query_nuda" in r:
        print(f'  {r["id"]:4s} {r["query_nuda"]}')
