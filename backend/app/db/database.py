from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


# pool_pre_ping: dopo un riavvio di postgres le connessioni vecchie vengono scartate invece di dare errore
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    # Dipendenza FastAPI: una sessione per richiesta, chiusa alla fine
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def crea_tabelle(bind=engine) -> None:
    # Prototipo senza migrazioni: le tabelle mancanti si creano all'avvio del backend
    from app.db import models  # noqa: F401 (registra i modelli su Base.metadata)

    Base.metadata.create_all(bind)
