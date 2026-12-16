FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingestion ./ingestion
# ENTRYPOINT (non CMD): gli argomenti di "docker compose run ingestion ..." si accodano.
ENTRYPOINT ["python", "-m", "ingestion"]
