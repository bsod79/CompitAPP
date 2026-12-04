"""Orario settimanale ricostruito dalle lezioni del registro.

Né Argo né ClasseViva espongono un orario settimanale affidabile, ma ogni lezione registrata
porta data, ora, materia e docente: dalle lezioni delle ultime settimane si ricava l'orario
reale, che si aggiorna da solo quando la scuola lo cambia. Non dipende da Home Assistant.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Iterable

_MINUSCOLE = {"e", "ed", "di", "del", "della", "dei", "delle", "in", "la", "il", "lo", "a", "al"}


def normalizza_materia(nome: str) -> str:
    """'ARTE E IMMAGINE' → 'Arte e Immagine'"""
    parole = (nome or "").strip().lower().split()
    return " ".join(p if (i > 0 and p in _MINUSCOLE) else p.capitalize() for i, p in enumerate(parole))


def normalizza_docente(nome: str) -> str:
    """'M. RAO' → 'M. Rao'"""
    return " ".join(
        p.capitalize() if len(p) > 2 or not p.endswith(".") else p.upper()
        for p in (nome or "").strip().split()
    )


def _ricostruisci(lezioni, dal: date, al: date) -> list[dict]:
    uniche: dict[tuple, str] = {}
    for lz in lezioni:
        materia = (lz.materia or "").strip()
        if not lz.data or not materia or not isinstance(lz.ora, int) or lz.ora < 1:
            continue
        if not (dal <= lz.data <= al) or lz.data.weekday() > 5:
            continue
        uniche.setdefault((lz.data, lz.ora, materia), (lz.docente or "").strip())

    # Ultima ora registrata in ogni giornata: una giornata corta non "vale" per le ore successive
    ultima_ora: dict[date, int] = defaultdict(int)
    for d, ora, _m in uniche:
        ultima_ora[d] = max(ultima_ora[d], ora)
    date_per_giorno: dict[int, set] = defaultdict(set)
    for d in ultima_ora:
        date_per_giorno[d.weekday()].add(d)

    pesi = defaultdict(lambda: defaultdict(float))   # (giorno, ora) → materia → peso
    visti = defaultdict(lambda: defaultdict(set))    # (giorno, ora) → materia → date
    docenti: dict[tuple, dict] = defaultdict(dict)
    for (d, ora, materia), docente in sorted(uniche.items()):
        rango = sorted(date_per_giorno[d.weekday()]).index(d) + 1   # più recente = peso maggiore
        chiave = (d.weekday(), ora)
        pesi[chiave][materia] += rango
        visti[chiave][materia].add(d)
        if docente:
            docenti[chiave][materia] = docente

    slot = []
    for (giorno, ora), per_materia in pesi.items():
        # Il sabato è giorno di scuola solo con lezioni in almeno 2 sabati (non un recupero isolato)
        if giorno == 5 and len(date_per_giorno[5]) < 2:
            continue
        materia = max(per_materia, key=lambda m: (per_materia[m], max(visti[(giorno, ora)][m])))
        utili = sum(1 for d in date_per_giorno[giorno] if ultima_ora[d] >= ora)
        if len(visti[(giorno, ora)][materia]) < (utili + 1) // 2:
            continue
        slot.append({
            "giorno": giorno,
            "ora": ora,
            "materia": normalizza_materia(materia),
            "docente": normalizza_docente(docenti[(giorno, ora)].get(materia, "")),
        })
    return sorted(slot, key=lambda s: (s["giorno"], s["ora"]))


def ricostruisci_orario(lezioni: Iterable, oggi: date | None = None) -> list[dict]:
    """Lista di {'giorno': 0-5, 'ora', 'materia', 'docente'} dalle ultime 3 settimane
    (60 giorni se sono vuote, es. dopo le vacanze)."""
    oggi = oggi or date.today()
    lezioni = list(lezioni or [])
    for giorni in (21, 60):
        slot = _ricostruisci(lezioni, oggi - timedelta(days=giorni), oggi)
        if slot:
            return slot
    return []


def giorni_di_scuola(orario: list[dict]) -> set[int]:
    """Giorni della settimana con lezione; senza orario si assume lunedì-venerdì."""
    return {s["giorno"] for s in orario} or {0, 1, 2, 3, 4}
