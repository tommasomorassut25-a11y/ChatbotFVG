# Stessa prova del caso peggiore sulle estranee e delle pertinenti, ma SENZA la strada 2 (query non arricchita)
import json, sys
sys.path.insert(0, sys.argv[1])
import mcp_server.ricerca_qdrant as m
m.query_con_localita = lambda q, l: q
r = m.crea_ricerca({"QDRANT_URL": sys.argv[2], "EMBEDDING_BASE_URL": sys.argv[3]})
casi = json.load(open(sys.argv[1] + "/tests/casi_scala.json", encoding="utf-8"))
for meta in ("taratura", "tenuta"):
    P = [c for c in casi if c["meta"] == meta and c["etichetta"] == "pertinente"]
    E = [c for c in casi if c["meta"] == meta and c["etichetta"] == "estranea"]
    ap = sum(not r.cerca(c["query"], c["attese"][0]["localita"], c["attese"][0]["sezione"], 5)["affinamento"]["necessario"] for c in P)
    ae = 0; per_gruppo = {}
    for c in E:
        lib = r.cerca(c["query"], "", "", 5)
        if lib["errore"]: continue
        t = lib["risultati"][0]; x = r.cerca(c["query"], t["localita"], t["sezione"], 5)
        if x["errore"] is None and not x["affinamento"]["necessario"]:
            ae += 1; per_gruppo[c["gruppo"]] = per_gruppo.get(c["gruppo"], 0) + 1
    print(f"{meta}: pertinenti {ap}/{len(P)}, estranee accettate {ae}/{len(E)} per gruppo {per_gruppo}")
