from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.conversations import router as conversations_router
from app.db.database import crea_tabelle


@asynccontextmanager
async def lifespan(app: FastAPI):
    crea_tabelle()
    yield


app = FastAPI(title="ChatbotFVG - backend", lifespan=lifespan)
app.include_router(conversations_router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
