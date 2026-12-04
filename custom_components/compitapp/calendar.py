"""Calendario per alunno: compiti (giorno di consegna) e promemoria dei docenti."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CompitappConfigEntry
from .entity import CompitappEntity
from .testo import emoji_materia

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: CompitappConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(CompitappCalendar(coordinator, a) for a in coordinator.alunni_attivi)


def _riga(testo: str, n: int = 80) -> str:
    prima = (testo or "").strip().split("\n")[0]
    return prima if len(prima) <= n else prima[: n - 1] + "…"


class CompitappCalendar(CompitappEntity, CalendarEntity):
    def __init__(self, coordinator, alunno) -> None:
        super().__init__(coordinator, alunno, "compiti")

    def _eventi(self) -> list[CalendarEvent]:
        d = self.dati
        if not d:
            return []
        eventi = []
        for c in d.compiti:
            fatto = "✅ " if d.e_fatto(c) else ""
            eventi.append(CalendarEvent(
                start=c.data, end=c.data + timedelta(days=1),
                summary=f"{fatto}{emoji_materia(c.materia)} {c.materia}: {_riga(c.testo)}",
                description=c.testo, uid=c.chiave,
            ))
        for p in d.promemoria:
            eventi.append(CalendarEvent(
                start=p.data, end=p.data + timedelta(days=1),
                summary=f"📌 {_riga(p.testo)}",
                description=f"{p.testo}\n\n{p.docente}".strip(), uid=p.chiave,
            ))
        return sorted(eventi, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        oggi = dt_util.now().date()
        return next((e for e in self._eventi() if e.start >= oggi), None)

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime,
                               end_date: datetime) -> list[CalendarEvent]:
        inizio, fine = _a_giorno(start_date), _a_giorno(end_date)
        return [e for e in self._eventi() if e.start < fine and e.end > inizio]


def _a_giorno(v: datetime | date) -> date:
    if isinstance(v, datetime):
        return dt_util.as_local(v).date()
    return v
