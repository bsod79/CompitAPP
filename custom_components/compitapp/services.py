"""Servizi: `compitapp.riepilogo` (testo e HTML pronti per mail/notifiche) e `compitapp.aggiorna`."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse,
                                callback)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from .archivio import DatiAlunno
from .const import DEFAULT_GIORNI_PROSSIMI, DOMAIN, OPT_GIORNI_PROSSIMI
from .coordinator import CompitappCoordinator
from .testo import riepilogo_compiti

SERVIZIO_RIEPILOGO = "riepilogo"
SERVIZIO_AGGIORNA = "aggiorna"

PERIODI = ("oggi", "domani", "prossimo_giorno_di_scuola", "settimana", "prossimi_giorni")

SCHEMA_RIEPILOGO = vol.Schema({
    vol.Optional("alunno"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("periodo", default="domani"): vol.In(PERIODI),
    vol.Optional("giorni"): vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
    vol.Optional("includi_orario", default=False): cv.boolean,
    vol.Optional("escludi_fatti", default=False): cv.boolean,
})
SCHEMA_AGGIORNA = vol.Schema({vol.Optional("alunno"): vol.All(cv.ensure_list, [cv.string])})


def _coordinator(hass: HomeAssistant) -> list[CompitappCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED]


def _alunni_scelti(hass: HomeAssistant, device_ids: list[str] | None) -> list[tuple[CompitappCoordinator, DatiAlunno]]:
    """(coordinator, dati) per i dispositivi indicati, o per tutti gli alunni."""
    scelti = []
    registro = dr.async_get(hass)
    identificativi = None
    if device_ids:
        identificativi = set()
        for device_id in device_ids:
            device = registro.async_get(device_id)
            if device is None:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="alunno_sconosciuto",
                                             translation_placeholders={"alunno": device_id})
            identificativi |= {i[1] for i in device.identifiers if i[0] == DOMAIN}
    for coord in _coordinator(hass):
        for alunno_id, dati in (coord.data or {}).items():
            if identificativi is None or f"{coord.config_entry.entry_id}_{alunno_id}" in identificativi:
                scelti.append((coord, dati))
    if not scelti:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nessun_alunno")
    return scelti


def _periodo(periodo: str, giorni: int, oggi: date, dati: DatiAlunno) -> tuple[date, date]:
    domani = oggi + timedelta(days=1)
    if periodo == "oggi":
        return oggi, oggi
    if periodo == "domani":
        return domani, domani
    if periodo == "prossimo_giorno_di_scuola":
        giorno = domani
        for _ in range(14):
            if dati.giorno_di_scuola(giorno):
                break
            giorno += timedelta(days=1)
        return giorno, giorno
    if periodo == "settimana":
        return domani, domani + timedelta(days=6)
    return domani, domani + timedelta(days=giorni - 1)


@callback
def async_registra_servizi(hass: HomeAssistant) -> None:
    async def riepilogo(call: ServiceCall) -> ServiceResponse:
        oggi = dt_util.now().date()
        periodo = call.data["periodo"]
        risultati: list[dict[str, Any]] = []
        for coord, dati in _alunni_scelti(hass, call.data.get("alunno")):
            giorni = call.data.get("giorni") or int(
                coord.config_entry.options.get(OPT_GIORNI_PROSSIMI, DEFAULT_GIORNI_PROSSIMI))
            dal, al = _periodo(periodo, giorni, oggi, dati)
            compiti = dati.compiti_tra(dal, al)
            if call.data["escludi_fatti"]:
                compiti = [c for c in compiti if not dati.e_fatto(c)]
            orario = dati.orario_del_giorno(dal) if call.data["includi_orario"] and dal == al else None
            testi = riepilogo_compiti(dati.alunno.nome, compiti, dal, al, oggi, dati.fatti, orario)
            risultati.append({
                "alunno": dati.alunno.nome,
                "alunno_id": dati.alunno.id,
                "dal": dal.isoformat(),
                "al": al.isoformat(),
                "giorno_di_scuola": dati.giorno_di_scuola(dal) if dal == al else True,
                "numero": len(compiti),
                "compiti": [{"data": c.data.isoformat(), "materia": c.materia, "testo": c.testo,
                             "fatto": dati.e_fatto(c)} for c in compiti],
                **testi,
            })
        totale = sum(r["numero"] for r in risultati)
        return {
            "numero": totale,
            "giorno_di_scuola": any(r["giorno_di_scuola"] for r in risultati),
            "titolo": risultati[0]["titolo"] if len(risultati) == 1 else "Compiti dei ragazzi",
            "testo": "\n\n".join(r["testo"] for r in risultati),
            "html": '<hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0">'.join(
                r["html"] for r in risultati),
            "alunni": risultati,
        }

    async def aggiorna(call: ServiceCall) -> None:
        coordinatori = {id(c): c for c, _ in _alunni_scelti(hass, call.data.get("alunno"))}
        for coord in coordinatori.values():
            await coord.async_request_refresh()

    hass.services.async_register(DOMAIN, SERVIZIO_RIEPILOGO, riepilogo, schema=SCHEMA_RIEPILOGO,
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, SERVIZIO_AGGIORNA, aggiorna, schema=SCHEMA_AGGIORNA)
