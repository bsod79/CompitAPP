"""Coordinator: un aggiornamento periodico per account, con archivio persistente ed eventi."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .archivio import Archivio, DatiAlunno
from .const import (CONF_ALUNNI, DEFAULT_INTERVALLO, DOMAIN, EVENTI, OPT_ALUNNI_ATTIVI,
                    OPT_INTERVALLO)
from .modelli import Alunno
from .providers import ErroreAutenticazione, ErroreProvider, Provider
from .testo import messaggio_novita

if TYPE_CHECKING:
    from . import CompitappConfigEntry

_LOGGER = logging.getLogger(__name__)


def identificativo_device(entry_id: str, alunno_id: str) -> tuple[str, str]:
    return (DOMAIN, f"{entry_id}_{alunno_id}")


class CompitappCoordinator(DataUpdateCoordinator[dict[str, DatiAlunno]]):
    """Legge il registro di tutti gli alunni di un account."""

    config_entry: CompitappConfigEntry

    def __init__(self, hass: HomeAssistant, entry: CompitappConfigEntry, provider: Provider) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(minutes=entry.options.get(OPT_INTERVALLO, DEFAULT_INTERVALLO)),
        )
        self.provider = provider
        self.store: Store[dict] = Store(hass, Archivio.VERSIONE, f"{DOMAIN}.{entry.entry_id}")
        self.archivio = Archivio()
        self.alunni: list[Alunno] = [Alunno.da_dict(a) for a in entry.data.get(CONF_ALUNNI, [])]
        self.errori: dict[str, str] = {}

    @property
    def alunni_attivi(self) -> list[Alunno]:
        attivi = self.config_entry.options.get(OPT_ALUNNI_ATTIVI)
        if not attivi:
            return self.alunni
        return [a for a in self.alunni if a.id in attivi]

    async def _async_setup(self) -> None:
        self.archivio = Archivio(await self.store.async_load())
        try:
            alunni = await self.provider.login()
        except ErroreAutenticazione as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ErroreProvider as err:
            raise UpdateFailed(str(err)) from err
        # Nuovi figli collegati all'account: si aggiungono da soli
        if [a.a_dict() for a in alunni] != self.config_entry.data.get(CONF_ALUNNI):
            self.alunni = alunni
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_ALUNNI: [a.a_dict() for a in alunni]},
            )

    async def _async_update_data(self) -> dict[str, DatiAlunno]:
        adesso = dt_util.now()
        attivi = self.alunni_attivi
        self.errori = {}
        novita = []
        for alunno in attivi:
            try:
                snap = await self.provider.scarica(alunno, self.archivio.ultimo_sync(alunno.id))
            except ErroreAutenticazione as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except ErroreProvider as err:
                _LOGGER.warning("Aggiornamento di %s non riuscito: %s", alunno.nome, err)
                self.errori[alunno.id] = str(err)
                continue
            novita.append(self.archivio.aggiorna(snap, adesso))

        if attivi and len(self.errori) == len(attivi):
            raise UpdateFailed(next(iter(self.errori.values())))

        await self.store.async_save(self.archivio.a_dict())
        for n in novita:
            self._lancia_eventi(n)
        return self._costruisci(adesso.date())

    def _costruisci(self, oggi) -> dict[str, DatiAlunno]:
        return {a.id: self.archivio.dati(a, oggi) for a in self.alunni_attivi}

    def device_id(self, alunno_id: str) -> str | None:
        identificativo = identificativo_device(self.config_entry.entry_id, alunno_id)
        registro = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registro, self.config_entry.entry_id):
            if identificativo in device.identifiers:
                return device.id
        return None

    def _lancia_eventi(self, novita) -> None:
        if not novita:
            return
        alunno = novita.alunno
        base = {
            "entry_id": self.config_entry.entry_id,
            "alunno_id": alunno.id,
            "alunno": alunno.nome,
            "device_id": self.device_id(alunno.id),
        }
        for tipo, elementi in novita.elementi.items():
            evento = EVENTI.get(tipo)
            if not evento:
                continue
            for el in elementi:
                titolo, messaggio = messaggio_novita(tipo, alunno.nome, el)
                self.hass.bus.async_fire(evento, {
                    **el.a_dict(), **base, "id": el.chiave, "titolo": titolo, "messaggio": messaggio,
                })
                _LOGGER.debug("%s: %s", evento, titolo)

    async def async_imposta_fatto(self, alunno_id: str, chiave: str, fatto: bool) -> None:
        """Segna un compito come fatto (o da fare) e aggiorna subito le entità."""
        if not self.archivio.imposta_fatto(alunno_id, chiave, fatto):
            return
        await self.store.async_save(self.archivio.a_dict())
        alunno = next((a for a in self.alunni if a.id == alunno_id), None)
        if alunno and self.data is not None:
            self.data[alunno_id] = self.archivio.dati(alunno, dt_util.now().date())
            self.async_update_listeners()
