from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at", "updated_at", check_fields=False)
    def _utc(self, valore: datetime) -> str:
        # Date sempre in UTC con fuso esplicito (SQLite, usato nei test, non conserva il fuso)
        if valore.tzinfo is None:
            valore = valore.replace(tzinfo=timezone.utc)
        return valore.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class ConversazioneNuova(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversazioneModifica(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class MessaggioNuovo(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class Conversazione(_Base):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class Messaggio(_Base):
    id: str
    role: str
    content: str
    sources: list = []
    tool_calls: list = []
    error: str | None = None
    filtri_proposti: list = []
    citazioni_non_valide: list = []
    dati_non_trovati: list = []
    fatti_critici_non_citati: list = []
    created_at: datetime


class ConversazioneCompleta(Conversazione):
    messages: list[Messaggio]
