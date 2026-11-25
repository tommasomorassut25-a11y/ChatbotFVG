# Interfaccia di prova da terminale per l'agente. Cronologia e riassunto solo in memoria (niente su disco).
# Avvio (PowerShell, dalla cartella backend/, con il server MCP già avviato): ..\venv\Scripts\python.exe -m app.agent.cli
import sys
from pathlib import Path

from app.agent.agente import rispondi
from app.agent.config import carica_env

# Radice del repository (backend/app/agent/cli.py → tre livelli sopra)
RADICE = Path(__file__).resolve().parents[3]


def _stampa_dettagli(risposta: dict, output_fn) -> None:
    # Fonti e strumenti usati sotto la risposta
    if risposta.get("sources"):
        output_fn("Fonti:")
        for f in risposta["sources"]:
            output_fn(f"- {f['documento']}, {f['sezione']}: {f['url']}")
    if risposta.get("tool_calls"):
        output_fn("Strumenti:")
        for t in risposta["tool_calls"]:
            output_fn(f"- {t['nome']} → {t['esito']} ({t['durata_ms']} ms)")


def main(input_fn=input, output_fn=print, rispondi_fn=rispondi) -> None:
    # Ciclo "Tu:" / "Assistente:" fino a "esci" o alla fine dell'input
    carica_env(".env")  # .env nella cartella corrente
    carica_env(str(RADICE / ".env"))  # .env nella radice del repository (non sovrascrive)
    messaggi, riassunto, messaggi_riassunti = [], None, 0
    output_fn("Assistente di viaggio FVG — scrivi 'esci' per terminare.")
    while True:
        try:
            domanda = input_fn("Tu: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not domanda:
            continue
        if domanda.lower() == "esci":
            break
        output_fn("(sto pensando...)")
        tentativo = messaggi + [{"role": "user", "content": domanda}]
        risposta = rispondi_fn(tentativo, riassunto=riassunto, messaggi_riassunti=messaggi_riassunti)
        if risposta.get("error"):
            # errore: messaggio con il suggerimento di diagnosi; la domanda non entra nella cronologia
            output_fn(f"Errore: {risposta['error']}")
            continue
        output_fn(f"Assistente: {risposta['content']}")
        _stampa_dettagli(risposta, output_fn)
        messaggi = tentativo + [{"role": "assistant", "content": risposta["content"]}]
        riassunto, messaggi_riassunti = risposta.get("riassunto"), risposta.get("messaggi_riassunti", 0)


if __name__ == "__main__":
    # Console di Windows: output in UTF-8 per accenti e simboli
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
