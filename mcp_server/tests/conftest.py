# Configurazione comune dei test del server MCP.
# I test si eseguono dalla cartella mcp_server/: pytest aggiunge quella cartella a sys.path,
# così il pacchetto interno si importa come `mcp_server.<modulo>`.

import pytest

from mcp_server.contatore import Contatore


@pytest.fixture
def contatore_tmp(tmp_path):
    # Contatore su un file SQLite temporaneo, con il limite di default (1000)
    return Contatore(str(tmp_path / "c.sqlite"), limite=1000)


import json
from pathlib import Path

import httpx

# Cartella con le risposte reali di Open-Meteo salvate come fixture
DATI = Path(__file__).parent / "dati"


def handler_geocoding(request: httpx.Request) -> httpx.Response:
    # Risponde con la fixture scelta dal parametro `name` (es. "San Giorgio" -> geocoding_san_giorgio.json)
    nome = request.url.params["name"].lower().replace(" ", "_")
    return httpx.Response(200, json=json.loads((DATI / f"geocoding_{nome}.json").read_text(encoding="utf-8")))
