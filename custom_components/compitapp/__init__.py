"""CompitAPP: registro elettronico (Argo, ClasseViva) in Home Assistant."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .const import CONF_PROVIDER, DOMAIN, URL_CARD
from .coordinator import CompitappCoordinator
from .providers import PROVIDERS

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR, Platform.TODO]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type CompitappConfigEntry = ConfigEntry[CompitappCoordinator]

_CARTELLA = Path(__file__).parent
_MARCATORE_BLUEPRINT = "# compitapp:aggiornamento-automatico"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    from .services import async_registra_servizi

    async_registra_servizi(hass)
    await _registra_card(hass)
    await hass.async_add_executor_job(_installa_blueprint, hass.config.path("blueprints", "automation", DOMAIN))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CompitappConfigEntry) -> bool:
    provider = PROVIDERS[entry.data[CONF_PROVIDER]](async_get_clientsession(hass), dict(entry.data))
    coordinator = CompitappCoordinator(hass, entry, provider)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Il sensore "Registro" riporta gli id di lista e calendario: ora che esistono, si riscrive
    coordinator.async_update_listeners()
    # A mezzanotte "oggi" e "domani" cambiano: si ricalcolano i sensori senza leggere il registro
    @callback
    def _nuovo_giorno(_now) -> None:
        coordinator.async_update_listeners()

    entry.async_on_unload(async_track_time_change(hass, _nuovo_giorno, hour=0, minute=0, second=5))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CompitappConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: CompitappConfigEntry) -> None:
    from homeassistant.helpers.storage import Store

    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()


async def _registra_card(hass: HomeAssistant) -> None:
    """Rende disponibile `custom:compitapp-card` nelle dashboard senza configurare risorse."""
    if hass.http is None:
        return
    from homeassistant.components.http import StaticPathConfig

    file_card = _CARTELLA / "frontend" / "compitapp-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(URL_CARD, str(file_card), False)])
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.loader import async_get_integration

        versione = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{URL_CARD}?v={versione}")


def _installa_blueprint(destinazione: str) -> None:
    """Copia i blueprint in config/blueprints/automation/compitapp.

    Un blueprint già presente viene aggiornato solo se contiene ancora il marcatore di
    aggiornamento automatico: chi lo personalizza può toglierlo per tenere le sue modifiche."""
    dest = Path(destinazione)
    try:
        dest.mkdir(parents=True, exist_ok=True)
        for sorgente in (_CARTELLA / "blueprints").glob("*.yaml"):
            target = dest / sorgente.name
            nuovo = sorgente.read_text(encoding="utf-8")
            if target.exists():
                attuale = target.read_text(encoding="utf-8")
                if attuale == nuovo or _MARCATORE_BLUEPRINT not in attuale:
                    continue
            shutil.copyfile(sorgente, target)
            _LOGGER.info("Blueprint CompitAPP installato: %s", target)
    except OSError as err:
        _LOGGER.warning("Impossibile installare i blueprint CompitAPP: %s", err)
