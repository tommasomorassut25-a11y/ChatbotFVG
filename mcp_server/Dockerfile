# Immagine del server MCP (meteo, distanza, cerca_luoghi) in streamable HTTP su :8001/mcp
FROM python:3.11-slim

WORKDIR /app

# Dipendenze prima del codice, per sfruttare la cache dei livelli
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Solo il pacchetto del server (test e dati esclusi da .dockerignore)
COPY mcp_server/ mcp_server/

EXPOSE 8001

CMD ["python", "-m", "mcp_server.server"]
