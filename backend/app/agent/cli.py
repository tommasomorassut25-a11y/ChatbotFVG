# Interfaccia di prova da terminale per l'agente. Cronologia e riassunto solo in memoria (niente su disco).
# Avvio (PowerShell, dalla cartella backend/, con il server MCP già avviato): ..\venv\Scripts\python.exe -m app.agent.cli
import os
import sys
from pathlib import Path

from app.agent.agente import rispondi
from app.agent.config import carica_env

# Radice del repository (backend/app/agent/cli.py → tre livelli sopra)
RADICE = Path(__file__).resolve().parents[3]
# Indirizzo del server MCP avviato in locale (default di MCP_SERVER_URL in config.py)
MCP_LOCALE = "http://localhost:8001/mcp"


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


def _mostra_server_mcp(output_fn) -> None:
    # Server MCP usato; con l'indirizzo del compose (mcp_server) in locale gli strumenti non si caricano
    url = (os.environ.get("MCP_SERVER_URL") or "").strip() or MCP_LOCALE
    output_fn(f"Server MCP: {url}")
    if "//mcp_server" in url:
        output_fn(f"Attenzione: 'mcp_server' si risolve solo dentro Docker Compose. In locale impostare "
                  f'$env:MCP_SERVER_URL = "{MCP_LOCALE}" prima di avviare la CLI.')


def main(input_fn=input, output_fn=print, rispondi_fn=rispondi) -> None:
    # Ciclo "Tu:" / "Assistente:" fino a "esci" o alla fine dell'input
    carica_env(".env")  # .env nella cartella corrente
    carica_env(str(RADICE / ".env"))  # .env nella radice del repository (non sovrascrive)
    messaggi, riassunto, messaggi_riassunti = [], None, 0
    output_fn("Assistente di viaggio FVG — scrivi 'esci' per terminare.")
    _mostra_server_mcp(output_fn)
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
