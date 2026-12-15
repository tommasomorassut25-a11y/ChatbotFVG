import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _adesso() -> datetime:
    return datetime.now(timezone.utc)


def _nuovo_id() -> str:
    return str(uuid.uuid4())


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_nuovo_id)
    title: Mapped[str] = mapped_column(String(200), default="Nuova conversazione")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_adesso, index=True)
    # Riassunto della cronologia restituito da rispondi(), ripassato al turno successivo
    riassunto: Mapped[str | None] = mapped_column(Text, nullable=True)
    messaggi_riassunti: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.seq")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_nuovo_id)
    # Posizione del messaggio nella conversazione (created_at da solo può coincidere)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Ritorno di rispondi(): scelte da proporre all'utente e diagnostica di fedeltà ai documenti
    filtri_proposti: Mapped[list] = mapped_column(JSON, default=list)
    citazioni_non_valide: Mapped[list] = mapped_column(JSON, default=list)
    dati_non_trovati: Mapped[list] = mapped_column(JSON, default=list)
    fatti_critici_non_citati: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_adesso)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
