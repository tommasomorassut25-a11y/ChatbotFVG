# Configurazione comune dei test del server MCP.
# I test si eseguono dalla cartella mcp_server/: pytest aggiunge quella cartella a sys.path,
# così il pacchetto interno si importa come `mcp_server.<modulo>`.

import pytest

from mcp_server.contatore import Contatore


@pytest.fixture
def contatore_tmp(tmp_path):
    # Contatore su un file SQLite temporaneo, con il limite di default (1000)
    return Contatore(str(tmp_path / "c.sqlite"), limite=1000)
