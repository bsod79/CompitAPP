"""Entità base: ogni alunno è un dispositivo con le proprie entità."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .archivio import DatiAlunno
from .coordinator import CompitappCoordinator, identificativo_device
from .modelli import Alunno


class CompitappEntity(CoordinatorEntity[CompitappCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CompitappCoordinator, alunno: Alunno, chiave: str) -> None:
        super().__init__(coordinator)
        self.alunno = alunno
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{alunno.id}_{chiave}"
        self._attr_translation_key = chiave
        modello = " · ".join(x for x in (alunno.classe, alunno.scuola) if x) or None
        self._attr_device_info = DeviceInfo(
            identifiers={identificativo_device(entry_id, alunno.id)},
            name=alunno.nome_completo or alunno.nome,
            manufacturer=coordinator.provider.nome,
            model=modello,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def dati(self) -> DatiAlunno | None:
        return (self.coordinator.data or {}).get(self.alunno.id)

    @property
    def available(self) -> bool:
        # Se il registro non risponde si continuano a mostrare gli ultimi dati letti
        return self.dati is not None
