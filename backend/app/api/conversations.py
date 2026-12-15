import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import (Conversazione, ConversazioneCompleta, ConversazioneModifica, ConversazioneNuova,
                             Messaggio, MessaggioNuovo)
from app.db.database import get_db
from app.db.models import Conversation, Message

router = APIRouter(prefix="/api/conversations", tags=["conversazioni"])
log = logging.getLogger(__name__)

TITOLO_PREDEFINITO = "Nuova conversazione"
LUNGHEZZA_TITOLO = 60
# Chiavi di rispondi() salvate con il messaggio dell'assistente (liste, vuote se assenti)
CHIAVI_LISTA = ("sources", "tool_calls", "filtri_proposti", "citazioni_non_valide", "dati_non_trovati",
                "fatti_critici_non_citati")
ERRORE_AGENTE = "Si è verificato un errore imprevisto nell'assistente. Riprova tra poco."


def get_rispondi():
    # Dipendenza sostituita nei test con un agente finto; import qui per non caricare il grafo all'avvio
    from app.agent.agente import rispondi

    return rispondi


def _adesso() -> datetime:
    return datetime.now(timezone.utc)


def _titolo(testo: str) -> str:
    # Titolo della conversazione: inizio del primo messaggio dell'utente, su una riga
    riga = " ".join(testo.split())
    return riga if len(riga) <= LUNGHEZZA_TITOLO else riga[:LUNGHEZZA_TITOLO - 1].rstrip() + "…"


def _conversazione(db: Session, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata")
    return conv


def _cronologia(conv: Conversation) -> list[dict]:
    # Cronologia della sola conversazione per l'agente: le risposte con errore restano visibili ma non si ripassano
    return [{"role": m.role, "content": m.content} for m in conv.messages
            if not (m.role == "assistant" and m.error)]


@router.get("", response_model=list[Conversazione])
def elenca(db: Session = Depends(get_db)):
    return db.scalars(select(Conversation).order_by(Conversation.updated_at.desc())).all()


@router.post("", response_model=Conversazione, status_code=201)
def crea(dati: ConversazioneNuova | None = None, db: Session = Depends(get_db)):
    titolo = (dati.title or "").strip() if dati else ""
    conv = Conversation(title=titolo or TITOLO_PREDEFINITO)
    db.add(conv)
    db.commit()
    return conv


@router.get("/{conversation_id}", response_model=ConversazioneCompleta)
def leggi(conversation_id: str, db: Session = Depends(get_db)):
    return _conversazione(db, conversation_id)


@router.patch("/{conversation_id}", response_model=Conversazione)
def rinomina(conversation_id: str, dati: ConversazioneModifica, db: Session = Depends(get_db)):
    titolo = dati.title.strip()
    if not titolo:
        raise HTTPException(status_code=422, detail="Il titolo non può essere vuoto")
    conv = _conversazione(db, conversation_id)
    conv.title = titolo[:200]
    db.commit()
    return conv


@router.delete("/{conversation_id}", status_code=204)
def elimina(conversation_id: str, db: Session = Depends(get_db)):
    db.delete(_conversazione(db, conversation_id))
    db.commit()
    return Response(status_code=204)


# `def` e non `async def`: rispondi() è sincrona e gira nel threadpool di FastAPI
@router.post("/{conversation_id}/messages", response_model=Messaggio)
def invia(conversation_id: str, dati: MessaggioNuovo, db: Session = Depends(get_db),
          rispondi=Depends(get_rispondi)):
    testo = dati.content.strip()
    if not testo:
        raise HTTPException(status_code=422, detail="Il messaggio non può essere vuoto")
    conv = _conversazione(db, conversation_id)

    # Il messaggio dell'utente si salva prima di chiamare l'agente
    if not conv.messages and conv.title == TITOLO_PREDEFINITO:
        conv.title = _titolo(testo)
    conv.messages.append(Message(role="user", content=testo, seq=len(conv.messages)))
    conv.updated_at = _adesso()
    db.commit()

    try:
        r = rispondi(_cronologia(conv), conv.riassunto, conv.messaggi_riassunti)
    except Exception:  # rispondi() non dovrebbe sollevare: rete di sicurezza per non perdere il turno
        log.exception("rispondi() ha sollevato un'eccezione")
        r = {"content": ERRORE_AGENTE, "error": ERRORE_AGENTE}

    errore = r.get("error")
    risposta = Message(role="assistant", content=r.get("content") or errore or "", error=errore,
                       seq=len(conv.messages),
                       **{k: r.get(k) if isinstance(r.get(k), list) else [] for k in CHIAVI_LISTA})
    conv.messages.append(risposta)
    if not errore:
        conv.riassunto = r.get("riassunto")
        conv.messaggi_riassunti = r.get("messaggi_riassunti") or 0
    conv.updated_at = _adesso()
    db.commit()
    return risposta
