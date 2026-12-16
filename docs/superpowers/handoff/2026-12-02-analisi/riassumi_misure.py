"""Riassume le misure del livello B. Statistiche sui punteggi SOLO sulla metà di taratura;
della tenuta si riportano solo i conteggi (nessun punteggio), per non contaminare il livello D."""
import json
import statistics as st
import sys
from collections import defaultdict

righe = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
print("righe totali:", len(righe), "| con errore:", [(r["id"], r["regime"], r["errore"]) for r in righe if r["errore"]])

conteggi = defaultdict(int)
for r in righe:
    conteggi[(r["regime"], r["meta"])] += 1
print("righe per regime/metà:", dict(conteggi))

# Recupero (hit@5) su tutte le pertinenti: è metrica di retrieval, non di taratura della scala
for regime in ("nessuno", "localita", "localita_sezione"):
    p = [r for r in righe if r["etichetta"] == "pertinente" and r["regime"] == regime]
    h5 = sum(1 for r in p if r["rango_atteso"] and r["rango_atteso"] <= 5)
    h10 = sum(1 for r in p if r["rango_atteso"])
    mancati = [r["id"] for r in p if not (r["rango_atteso"] and r["rango_atteso"] <= 5)]
    print(f"[{regime}] hit@5 {h5}/{len(p)}  hit@10 {h10}/{len(p)}  mancati@5: {mancati}")


def descrivi(valori):
    if not valori:
        return "—"
    q = st.quantiles(valori, n=4) if len(valori) > 1 else [valori[0]] * 3
    return (f"n={len(valori):2d} min={min(valori):.3f} q1={q[0]:.3f} med={q[1]:.3f} "
            f"q3={q[2]:.3f} max={max(valori):.3f}")


print("\nTARATURA — top1 per regime e gruppo")
tar = [r for r in righe if r["meta"] == "taratura"]
for regime in ("nessuno", "localita", "localita_sezione"):
    print(f"== {regime}")
    for gruppo in ("P", "A", "B", "C"):
        v = [r["top1"] for r in tar if r["regime"] == regime and r["gruppo"] == gruppo and r["top1"] is not None]
        if v:
            print(f"   {gruppo}: {descrivi(v)}")
    pert = [r["top1"] for r in tar if r["regime"] == regime and r["gruppo"] == "P"]
    estr = [r["top1"] for r in tar if r["regime"] == regime and r["gruppo"] != "P" and r["top1"] is not None]
    if pert and estr:
        print(f"   margine (min P − max estranee) = {min(pert) - max(estr):+.3f}")

print("\nTARATURA — estranee più alte (nessuno filtro)")
for r in sorted((r for r in tar if r["regime"] == "nessuno" and r["gruppo"] != "P"), key=lambda r: -r["top1"])[:6]:
    print(f'   {r["id"]:4s} {r["gruppo"]} {r["top1"]:.3f}  → {r["top1_fonte"]}')
print("TARATURA — pertinenti più basse (nessuno filtro)")
for r in sorted((r for r in tar if r["regime"] == "nessuno" and r["gruppo"] == "P"), key=lambda r: r["top1"])[:6]:
    print(f'   {r["id"]:4s} {r["top1"]:.3f}  rango={r["rango_atteso"]}  → {r["top1_fonte"]}')
