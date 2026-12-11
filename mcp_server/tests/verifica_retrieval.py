# Verifica del retrieval: hit@k sui casi con fonte attesa ed errori attesi.
#
# Uso (dalla radice del repository, con Qdrant e LM Studio raggiungibili e le variabili d'ambiente di .env):
#   python mcp_server/tests/verifica_retrieval.py                 # esito e tabella
#   python mcp_server/tests/verifica_retrieval.py --punteggi      # mostra punteggio del primo risultato e fascia
#   python mcp_server/tests/verifica_retrieval.py --soglia-hit 0.8
#   python mcp_server/tests/verifica_retrieval.py --k 10          # hit@10 invece dell'hit@5 dei casi
#
# Per controllare la soglia (0.5): eseguire con RAG_SCORE_THRESHOLD=0 e usare --punteggi.
import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cartella mcp_server/: contiene il pacchetto mcp_server

CASI_PREDEFINITI = Path(__file__).with_name("casi_retrieval.json")
QDRANT_IRRAGGIUNGIBILE = "http://127.0.0.1:9"

# Fasce del piano filtri (REPORT-D-R.md §5): si leggono dall'esito dello strumento, senza ricalcolare soglie.
# accettato = località e sezione con punteggio ≥ RAG_SOGLIA_ACCETTAZIONE; da affinare = affinamento.necessario;
# sotto soglia = nessun passaggio sopra RAG_SCORE_THRESHOLD (nessun_risultato); errore = altri errori.
FASCE = ("accettato", "da affinare", "sotto soglia", "errore")


def fascia(risposta: dict[str, Any]) -> str:
    if risposta.get("errore"):
        return "sotto soglia" if risposta["errore"] == "nessun_risultato" else "errore"
    affinamento = risposta.get("affinamento") or {}
    return "da affinare" if affinamento.get("necessario", True) else "accettato"


def conta_fasce(fasce: list[str]) -> dict[str, int]:
    conteggio = dict.fromkeys(FASCE, 0)
    for nome in fasce:
        conteggio[nome] += 1
    return conteggio


def valuta_caso(caso: dict[str, Any], risposta: dict[str, Any]) -> tuple[bool, str]:
    # (esito, motivo) di un caso: errore atteso, risultato non accettato oppure almeno una fonte attesa tra i risultati
    if caso.get("non_accettato"):
        esito = fascia(risposta)
        return esito in ("da affinare", "sotto soglia"), f"fascia={esito!r} (atteso: non accettato)"
    atteso = caso.get("errore_atteso")
    if atteso:
        return risposta.get("errore") == atteso, f"errore={risposta.get('errore')!r} (atteso {atteso!r})"
    if risposta.get("errore"):
        return False, f"errore inatteso: {risposta['errore']}"
    attese = {(a["localita"], a["sezione"]) for a in caso["attese"]}
    trovate = [(r["localita"], r["sezione"]) for r in risposta["risultati"]]
    for posizione, fonte in enumerate(trovate, start=1):
        if fonte in attese:
            return True, f"fonte attesa alla posizione {posizione}"
    return False, f"nessuna fonte attesa nei primi {caso.get('k', 5)}: {trovate}"


def _negativo(caso: dict[str, Any]) -> bool:
    # Caso senza fonte attesa: errore atteso oppure risultato da non accettare
    return bool(caso.get("errore_atteso") or caso.get("non_accettato"))


def riassumi(esiti: list[tuple[dict[str, Any], bool]]) -> dict[str, Any]:
    # hit rate sui casi con fonte attesa e stato dei casi negativi (errore atteso o non accettato)
    con_fonte = [ok for caso, ok in esiti if not _negativo(caso)]
    con_errore = [ok for caso, ok in esiti if _negativo(caso)]
    return {
        "hit_rate": sum(con_fonte) / len(con_fonte) if con_fonte else 1.0,
        "n_con_fonte": len(con_fonte),
        "errori_ok": all(con_errore),
        "n_errori": len(con_errore),
    }


def accettato(riassunto: dict[str, Any], soglia_hit: float) -> bool:
    return riassunto["hit_rate"] >= soglia_hit and riassunto["errori_ok"]


def main(argv: list[str] | None = None) -> int:
    from mcp_server.ricerca_qdrant import crea_ricerca  # import locale: i test delle funzioni pure non lo richiedono

    parser = argparse.ArgumentParser(description="Verifica del retrieval su Qdrant")
    parser.add_argument("--casi", type=Path, default=CASI_PREDEFINITI)
    parser.add_argument("--soglia-hit", type=float, default=0.8)
    parser.add_argument("--punteggi", action="store_true")
    parser.add_argument("--k", type=int, default=None, help="usa questo k (1-10) invece di quello dei casi")
    args = parser.parse_args(argv)

    casi = json.loads(args.casi.read_text(encoding="utf-8"))
    ricerca = crea_ricerca()
    esiti: list[tuple[dict[str, Any], bool]] = []
    fasce_con_fonte: list[str] = []
    for caso in casi:
        motore = crea_ricerca(qdrant_url=QDRANT_IRRAGGIUNGIBILE) if caso.get("qdrant_url_errato") else ricerca
        k = args.k or caso.get("k", 5)
        risposta = motore.cerca(
            caso["query"], caso.get("localita", ""), caso.get("sezione", ""), k,
            caso.get("versione"), caso.get("tipo_documento", ""),
        )
        ok, motivo = valuta_caso({**caso, "k": k}, risposta)
        esiti.append((caso, ok))
        primo = risposta["risultati"][0]["punteggio"] if risposta["risultati"] else None
        if not _negativo(caso):
            fasce_con_fonte.append(fascia(risposta))
        extra = f" top1={primo} ({fascia(risposta)})" if args.punteggi else ""
        print(f"{'OK  ' if ok else 'FAIL'} {caso['id']:<28} {motivo}{extra}")

    riassunto = riassumi(esiti)
    print(
        f"\nhit@k: {riassunto['hit_rate']:.0%} su {riassunto['n_con_fonte']} casi con fonte attesa | "
        f"errori attesi: {'tutti ok' if riassunto['errori_ok'] else 'ALCUNI FALLITI'} "
        f"({riassunto['n_errori']} casi)"
    )
    if args.punteggi:
        print("fasce (casi con fonte attesa): " + ", ".join(
            f"{nome} {n}" for nome, n in conta_fasce(fasce_con_fonte).items()))
    return 0 if accettato(riassunto, args.soglia_hit) else 1


if __name__ == "__main__":
    raise SystemExit(main())
