# Prova di tenuta della soglia di accettazione (variante 1: località + sezione, ≥ 0,74), 2026-12-11.
# Criteri fissati PRIMA della misura:
#   (a) estranee accettate nel caso peggiore = 0 (il modello sceglie località e sezione del primo risultato senza filtri);
#   (b) pertinenti accettate con località e sezione attese >= 13/20 (taratura: 15/20, tolleranza 2 casi).
# Uso: python -I -X utf8 prova_tenuta.py <cartella mcp_server> <qdrant_url> <embedding_url>
import json, sys
sys.path.insert(0, sys.argv[1])
from mcp_server.ricerca_qdrant import crea_ricerca

r = crea_ricerca({"QDRANT_URL": sys.argv[2], "EMBEDDING_BASE_URL": sys.argv[3]})
casi = json.load(open(sys.argv[1] + "/tests/casi_scala.json", encoding="utf-8"))
for meta in ("taratura", "tenuta"):
    P = [c for c in casi if c["meta"] == meta and c["etichetta"] == "pertinente"]
    E = [c for c in casi if c["meta"] == meta and c["etichetta"] == "estranea"]
    acc_p, sotto = 0, []
    for c in P:
        a = c["attese"][0]
        x = r.cerca(c["query"], a["localita"], a["sezione"], 5)
        if x["errore"] is None and not x["affinamento"]["necessario"]:
            acc_p += 1
        else:
            sotto.append((x.get("punteggio_massimo"), c["id"], c["query"]))
    acc_e = []
    for c in E:
        libera = r.cerca(c["query"], "", "", 5)
        if libera["errore"]:
            continue
        top = libera["risultati"][0]
        x = r.cerca(c["query"], top["localita"], top["sezione"], 5)
        if x["errore"] is None and not x["affinamento"]["necessario"]:
            acc_e.append((x["punteggio_massimo"], c["id"], c["gruppo"], c["query"], top["localita"], top["sezione"]))
        massimo = x.get("punteggio_massimo")
        print(f"  [{meta}] {c['id']:4s} {c['gruppo']} caso peggiore {top['localita']} › {top['sezione']}: max={massimo}")
    print(f"== {meta.upper()}: pertinenti accettate {acc_p}/{len(P)}; estranee accettate (caso peggiore) {len(acc_e)}/{len(E)}")
    for s in sorted(sotto): print("   pertinente da affinare:", s)
    for e in sorted(acc_e, reverse=True): print("   ESTRANEA ACCETTATA:", e)
