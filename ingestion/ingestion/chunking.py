"""Chunking strutturale delle pagine Wikivoyage.

Confine = intestazione (H2 -> section, H3 -> subsection), poi paragrafo (una voce
"Cosa vedere" e' un paragrafo). Le unita' piccole si fondono con le sorelle dello
stesso H2; i paragrafi troppo lunghi si spezzano per frase, con overlap.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

INTESTAZIONE = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$")
FINE_FRASE = re.compile(r"(?<=[.!?])\s+")

# Il testo che precede la prima intestazione (frase introduttiva) va in questa sezione.
SEZIONE_INTRO = "Da sapere"
SEZIONI_SCARTATE = frozenset({"Altri progetti"})
# Sezioni H2 informative osservate sulle 20 pagine; stessa lista di SEZIONI in mcp_server/mcp_server/ricerca_qdrant.py
# (un test del server MCP le confronta).
SEZIONI_ATTESE = frozenset(
    {
        "Da sapere",
        "Come orientarsi",
        "Come arrivare",
        "Come spostarsi",
        "Cosa vedere",
        "Cosa fare",
        "Eventi e feste",
        "Acquisti",
        "Come divertirsi",
        "Dove mangiare",
        "Dove alloggiare",
        "Sicurezza",
        "Come restare in contatto",
        "Nei dintorni",
        "Informazioni utili",
    }
)


# Sezioni i cui paragrafi sono voci con il nome del luogo in apertura ("Basilica patriarcale di Santa Maria Assunta, Piazza...").
# Quando una voce lunga si spezza, ogni pezzo successivo ripete il nome: senza, il pezzo non dice di quale luogo parla.
SEZIONI_CON_VOCI = frozenset({"Cosa vedere", "Cosa fare"})
_NOME_VOCE = re.compile(r"^(?:\d{1,3}\s+)?(?P<nome>[^,.\n]{2,80}?(?:\s*\([^)\n]{1,100}\))?)\s*[,.]")


def _nome_voce(paragrafo: str) -> str | None:
    """Nome del luogo con cui comincia una voce (fino alla prima virgola o al primo punto), o None."""
    m = _NOME_VOCE.match(paragrafo.lstrip())
    if not m:
        return None
    nome = m.group("nome").strip()
    return nome if 1 <= len(nome.split()) <= 8 else None


@dataclass(frozen=True)
class Chunk:
    section: str
    subsection: str | None
    text: str
    chunk_index: int = 0


@dataclass
class _Unita:
    section: str
    subsection: str | None
    righe: list[str]


def _dividi_in_unita(testo: str) -> list[_Unita]:
    unita: list[_Unita] = []
    corrente = _Unita(SEZIONE_INTRO, None, [])
    for riga in testo.split("\n"):
        m = INTESTAZIONE.match(riga)
        if m and len(m.group(1)) == 2:
            unita.append(corrente)
            corrente = _Unita(m.group(2), None, [])
        elif m and len(m.group(1)) == 3:
            unita.append(corrente)
            corrente = _Unita(corrente.section, m.group(2), [])
        elif m:  # H4 o piu': il titolo resta nel corpo come riga
            corrente.righe.append(m.group(2))
        else:
            corrente.righe.append(riga)
    unita.append(corrente)
    return [u for u in unita if "".join(u.righe).strip()]


def _paragrafi(righe: list[str]) -> list[str]:
    paragrafi: list[str] = []
    corrente: list[str] = []
    for riga in righe:
        if riga.strip():
            corrente.append(riga.strip())
        elif corrente:
            paragrafi.append("\n".join(corrente))
            corrente = []
    if corrente:
        paragrafi.append("\n".join(corrente))
    return paragrafi


def _taglio_duro(testo: str, max_chars: int) -> list[str]:
    return [testo[i : i + max_chars] for i in range(0, len(testo), max_chars)]


def _atomi(paragrafo: str, max_chars: int) -> list[tuple[str, str]]:
    """Spezza un paragrafo troppo lungo in (separatore, testo): righe, poi frasi, poi tagli duri."""
    atomi: list[tuple[str, str]] = []
    for i, riga in enumerate(paragrafo.split("\n")):
        sep_riga = "\n" if i else ""
        frasi = [riga] if len(riga) <= max_chars else FINE_FRASE.split(riga)
        for j, frase in enumerate(frasi):
            sep = sep_riga if j == 0 else " "
            if len(frase) <= max_chars:
                atomi.append((sep, frase))
            else:
                for k, pezzo in enumerate(_taglio_duro(frase, max_chars)):
                    atomi.append((sep if k == 0 else " ", pezzo))
    return atomi


def _impacchetta(atomi: list[tuple[str, str]], max_chars: int) -> list[str]:
    pezzi: list[str] = []
    corrente = ""
    for sep, testo in atomi:
        candidato = f"{corrente}{sep}{testo}" if corrente else testo
        if corrente and len(candidato) > max_chars:
            pezzi.append(corrente)
            corrente = testo
        else:
            corrente = candidato
    if corrente:
        pezzi.append(corrente)
    return pezzi


def _con_overlap(pezzi: list[str], overlap_chars: int) -> list[str]:
    """Antepone a ogni pezzo (tranne il primo) la coda del precedente, da confine di parola."""
    if overlap_chars <= 0 or len(pezzi) < 2:
        return pezzi
    risultato = [pezzi[0]]
    for precedente, pezzo in zip(pezzi, pezzi[1:]):
        coda = precedente[-overlap_chars:]
        if " " in coda:
            coda = coda.split(" ", 1)[1]
        risultato.append(f"{coda} {pezzo}")
    return risultato


def _spezza_unita(unita: _Unita, max_chars: int, overlap_chars: int) -> list[str]:
    pezzi: list[str] = []
    buffer = ""
    for paragrafo in _paragrafi(unita.righe):
        if len(paragrafo) > max_chars:
            if buffer:
                pezzi.append(buffer)
                buffer = ""
            sotto = _con_overlap(_impacchetta(_atomi(paragrafo, max_chars), max_chars), overlap_chars)
            nome = _nome_voce(paragrafo) if unita.section in SEZIONI_CON_VOCI else None
            if nome:
                sotto = [sotto[0]] + [f"{nome} (continua): {pezzo}" for pezzo in sotto[1:]]
            pezzi.extend(sotto)
            continue
        candidato = f"{buffer}\n\n{paragrafo}" if buffer else paragrafo
        if buffer and len(candidato) > max_chars:
            pezzi.append(buffer)
            buffer = paragrafo
        else:
            buffer = candidato
    if buffer:
        pezzi.append(buffer)
    return pezzi


def _unisci(gruppo: list[Chunk]) -> Chunk:
    if len(gruppo) == 1:
        return gruppo[0]
    sottosezioni = {c.subsection for c in gruppo}
    if len(sottosezioni) == 1:
        return Chunk(gruppo[0].section, sottosezioni.pop(), "\n\n".join(c.text for c in gruppo))
    parti = [f"{c.subsection}\n{c.text}" if c.subsection else c.text for c in gruppo]
    return Chunk(gruppo[0].section, None, "\n\n".join(parti))


def _fondi(pezzi: list[Chunk], min_chars: int, max_chars: int, merge_chars: int) -> list[Chunk]:
    """Accorpa i pezzi vicini dello stesso H2 finché il totale resta entro merge_chars (mai oltre max_chars).

    Un pezzo sotto min_chars si accorpa al successivo anche oltre merge_chars, purché entro max_chars.
    """
    limite = min(merge_chars, max_chars)
    gruppi: list[list[Chunk]] = []
    for pezzo in pezzi:
        if gruppi:
            corrente = _unisci(gruppi[-1]).text
            unito = _unisci([*gruppi[-1], pezzo]).text
            if len(unito) <= limite or (len(corrente) < min_chars and len(unito) <= max_chars):
                gruppi[-1].append(pezzo)
                continue
        gruppi.append([pezzo])
    if len(gruppi) > 1 and len(_unisci(gruppi[-1]).text) < min_chars:
        if len(_unisci([*gruppi[-2], *gruppi[-1]]).text) <= max_chars:
            gruppi[-2].extend(gruppi.pop())
    return [_unisci(g) for g in gruppi]


def spezza_in_chunk(
    testo: str,
    min_chars: int = 250,
    max_chars: int = 2000,
    overlap_chars: int = 200,
    merge_chars: int = 1200,
) -> list[Chunk]:
    """Trasforma il testo pulito di una pagina in chunk con section/subsection.

    merge_chars: le sottosezioni e i paragrafi vicini dello stesso H2 si accorpano finche' il totale resta entro questo valore.
    max_chars e' la dimensione prima dell'overlap: un chunk con overlap puo' superarla di al piu' overlap_chars,
    piu' la lunghezza del nome ripetuto nei pezzi successivi di una voce lunga ("Nome (continua): ...").
    """
    per_sezione: dict[str, list[Chunk]] = {}
    for unita in _dividi_in_unita(testo):
        if unita.section in SEZIONI_SCARTATE:
            continue
        for pezzo in _spezza_unita(unita, max_chars, overlap_chars):
            per_sezione.setdefault(unita.section, []).append(
                Chunk(unita.section, unita.subsection, pezzo)
            )
    chunk: list[Chunk] = []
    for pezzi in per_sezione.values():
        chunk.extend(_fondi(pezzi, min_chars, max_chars, merge_chars))
    return [replace(c, chunk_index=i) for i, c in enumerate(chunk)]
