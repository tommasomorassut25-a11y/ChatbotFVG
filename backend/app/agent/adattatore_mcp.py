# Caricamento degli strumenti dal server MCP (streamable HTTP) come tool LangChain.
import sys

from langchain_mcp_adapters.client import MultiServerMCPClient


async def carica_strumenti(url: str) -> list:
    # Strumenti meteo, distanza, cerca_luoghi del server MCP; se non raggiungibile → [] (spec §6.6)
    try:
        client = MultiServerMCPClient({"fvg": {"url": url, "transport": "streamable_http"}})
        return await client.get_tools()
    except Exception as e:
        print(f"[grafo] server MCP non disponibile: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr, flush=True)
        return []
