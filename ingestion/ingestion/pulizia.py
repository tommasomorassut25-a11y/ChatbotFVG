"""Pulizia del testo estratto da Wikivoyage prima del chunking."""
from __future__ import annotations

import re

# Le voci "Cosa vedere" iniziano con un marcatore numerico preceduto da spazio (" 1 Basilica...").
_MARCATORE_VOCE = re.compile(r"^[ \t]+\d{1,3}[ \t]+(?=\S)", re.MULTILINE)


def pulisci(testo: str) -> str:
    testo = testo.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    testo = _MARCATORE_VOCE.sub("", testo)
    righe = [re.sub(r"[ \t]+", " ", riga).strip() for riga in testo.split("\n")]
    testo = "\n".join(righe)
    testo = re.sub(r"\n{3,}", "\n\n", testo)
    return testo.strip()
