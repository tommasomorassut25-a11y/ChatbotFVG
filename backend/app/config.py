from pydantic_settings import BaseSettings


# Configurazione della parte "Applicazione" (API e database).
# LLM, server MCP e parametri dell'agente li legge l'agente stesso (app/agent/config.py).
class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://chatbot:chatbot@postgres:5432/chatbot"


settings = Settings()
