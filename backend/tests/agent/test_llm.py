# Test di build_llm contro un piccolo server locale compatibile OpenAI (senza LM Studio).
# Riproduce il bug "Event loop is closed": rispondi() usa un asyncio.run nuovo a ogni domanda,
# quindi il client HTTP asincrono non può essere condiviso tra due event loop.
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.agent.config import carica_impostazioni
from app.agent.llm import build_llm


class _Gestore(BaseHTTPRequestHandler):
    # Risponde a POST /v1/chat/completions con una risposta fissa, tenendo viva la connessione
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        corpo = json.dumps({
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *args):
        pass  # niente log del server di prova


@pytest.fixture
def server_openai():
    # Server HTTP locale su una porta libera, fermato a fine test
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Gestore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    server.shutdown()


def test_due_event_loop_consecutivi(server_openai):
    # Due domande consecutive, ognuna con il suo asyncio.run (come due chiamate a rispondi): entrambe riescono
    imp = carica_impostazioni({"LLM_MODEL": "m", "LLM_BASE_URL": server_openai})

    async def domanda():
        return (await build_llm(imp).ainvoke("ciao")).content

    assert asyncio.run(domanda()) == "ok"
    assert asyncio.run(domanda()) == "ok"


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
def test_client_condiviso_e_chiuso(server_openai):
    # Un client per domanda, passato ai modelli e chiuso a fine domanda: nessuna connessione lasciata aperta
    import gc

    import httpx
    imp = carica_impostazioni({"LLM_MODEL": "m", "LLM_BASE_URL": server_openai})

    async def domanda():
        async with httpx.AsyncClient(timeout=5) as client:
            principale = build_llm(imp, http_async_client=client)
            router = build_llm(imp, temperatura=0, http_async_client=client)
            return (await principale.ainvoke("ciao")).content + (await router.ainvoke("ciao")).content

    assert asyncio.run(domanda()) == "okok"
    assert asyncio.run(domanda()) == "okok"
    gc.collect()
