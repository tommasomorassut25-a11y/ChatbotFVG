"""Elenco delle località del corpus e normalizzazione dei nomi."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Localita:
    nome: str  # nome canonico (README); è anche la chiave di filtro in Qdrant
    titolo: str  # titolo della pagina su it.wikivoyage
    alias: tuple[str, ...] = ()


LOCALITA: tuple[Localita, ...] = (
    Localita("Trieste", "Trieste"),
    Localita("Udine", "Udine"),
    Localita("Pordenone", "Pordenone"),
    Localita("Gorizia", "Gorizia"),
    Localita("Cividale del Friuli", "Cividale del Friuli", ("Cividale",)),
    Localita("Aquileia", "Aquileia"),
    Localita("Grado", "Grado (Italia)"),
    Localita("Lignano Sabbiadoro", "Lignano Sabbiadoro", ("Lignano",)),
    Localita("Palmanova", "Palmanova"),
    Localita("San Daniele del Friuli", "San Daniele del Friuli", ("San Daniele",)),
    Localita("Venzone", "Venzone"),
    Localita("Gemona del Friuli", "Gemona del Friuli", ("Gemona",)),
    Localita("Tarvisio", "Tarvisio"),
    Localita("Sauris", "Sauris"),
    Localita("Spilimbergo", "Spilimbergo"),
    Localita("Sacile", "Sacile"),
    Localita("Duino-Aurisina", "Duino", ("Duino", "Aurisina")),
    Localita("Muggia", "Muggia"),
    Localita("Tolmezzo", "Tolmezzo"),
    Localita("Valvasone Arzene", "Valvasone", ("Valvasone", "Arzene")),
)


def normalizza(testo: str) -> str:
    """Minuscolo, senza accenti né punteggiatura, con spazi singoli."""
    senza_accenti = "".join(
        c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", senza_accenti.lower()).strip()


def trova_localita(nome: str) -> Localita | None:
    """Cerca una località per nome canonico, titolo Wikivoyage o alias."""
    chiave = normalizza(nome)
    for loc in LOCALITA:
        nomi = {normalizza(loc.nome), normalizza(loc.titolo), *map(normalizza, loc.alias)}
        if chiave in nomi:
            return loc
    return None
