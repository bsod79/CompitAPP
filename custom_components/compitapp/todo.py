"""Lista di cose da fare per alunno: i compiti, da spuntare quando sono fatti."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.components.todo import (TodoItem, TodoItemStatus, TodoListEntity,
                                           TodoListEntityFeature)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CompitappConfigEntry
from .const import DOMAIN
from .entity import CompitappEntity

PARALLEL_UPDATES = 0
GIORNI_PASSATI = 7   # i compiti già consegnati restano in lista per una settimana


async def async_setup_entry(hass: HomeAssistant, entry: CompitappConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(CompitappTodo(coordinator, a) for a in coordinator.alunni_attivi)


class CompitappTodo(CompitappEntity, TodoListEntity):
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, coordinator, alunno) -> None:
        super().__init__(coordinator, alunno, "compiti")

    @property
    def todo_items(self) -> list[TodoItem] | None:
        d = self.dati
        if not d:
            return None
        limite = dt_util.now().date() - timedelta(days=GIORNI_PASSATI)
        return [
            TodoItem(
                uid=c.chiave,
                summary=f"{c.materia}: {c.testo.splitlines()[0][:120] if c.testo else ''}",
                description=c.testo,
                due=c.data,
                status=TodoItemStatus.COMPLETED if d.e_fatto(c) else TodoItemStatus.NEEDS_ACTION,
            )
            for c in d.compiti if c.data >= limite
        ]

    async def async_update_todo_item(self, item: TodoItem) -> None:
        d = self.dati
        if not d or not any(c.chiave == item.uid for c in d.compiti):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="compito_non_trovato")
        await self.coordinator.async_imposta_fatto(
            self.alunno.id, item.uid, item.status == TodoItemStatus.COMPLETED
        )
