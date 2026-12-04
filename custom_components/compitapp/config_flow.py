"""Configurazione da interfaccia: scelta del registro, credenziali, opzioni."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (ConfigEntry, ConfigFlow, ConfigFlowResult,
                                          OptionsFlowWithReload)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (NumberSelector, NumberSelectorConfig,
                                            NumberSelectorMode, SelectOptionDict,
                                            SelectSelector, SelectSelectorConfig,
                                            SelectSelectorMode, TextSelector,
                                            TextSelectorConfig, TextSelectorType)

from .const import (CONF_ALUNNI, CONF_CODICE_SCUOLA, CONF_PROVIDER, DEFAULT_GIORNI_PROSSIMI,
                    DEFAULT_INTERVALLO, DEFAULT_SOGLIA, DOMAIN, OPT_ALUNNI_ATTIVI,
                    OPT_GIORNI_PROSSIMI, OPT_INTERVALLO, OPT_SOGLIA)
from .modelli import Alunno
from .providers import PROVIDERS, ErroreAutenticazione, ErroreConnessione

_LOGGER = logging.getLogger(__name__)

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class CompitappConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._provider_id: str | None = None

    async def _verifica(self, dati: dict[str, Any]) -> tuple[list[Alunno], str, dict[str, str]]:
        cls = PROVIDERS[dati[CONF_PROVIDER]]
        provider = cls(async_get_clientsession(self.hass), dati)
        errori: dict[str, str] = {}
        alunni: list[Alunno] = []
        try:
            alunni = await provider.login()
            if not alunni:
                errori["base"] = "nessun_alunno"
        except ErroreAutenticazione:
            errori["base"] = "invalid_auth"
        except ErroreConnessione:
            errori["base"] = "cannot_connect"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Errore inatteso durante il login")
            errori["base"] = "unknown"
        return alunni, provider.id_account(), errori

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._provider_id = user_input[CONF_PROVIDER]
            return await self.async_step_credenziali()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_PROVIDER): SelectSelector(SelectSelectorConfig(
                options=[SelectOptionDict(value=k, label=v.nome) for k, v in PROVIDERS.items()],
                mode=SelectSelectorMode.LIST, translation_key="provider",
            )),
        }))

    async def async_step_credenziali(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._provider_id
        cls = PROVIDERS[self._provider_id]
        errori: dict[str, str] = {}
        if user_input is not None:
            dati = {CONF_PROVIDER: self._provider_id, **{k: v.strip() if k != CONF_PASSWORD else v
                                                          for k, v in user_input.items()}}
            alunni, id_account, errori = await self._verifica(dati)
            if not errori:
                await self.async_set_unique_id(id_account)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"{cls.nome} ({dati[CONF_USERNAME]})",
                    data={**dati, CONF_ALUNNI: [a.a_dict() for a in alunni]},
                )
        campi: dict[Any, Any] = {}
        if CONF_CODICE_SCUOLA in cls.campi_extra:
            campi[vol.Required(CONF_CODICE_SCUOLA)] = str
        campi[vol.Required(CONF_USERNAME)] = str
        campi[vol.Required(CONF_PASSWORD)] = _PASSWORD
        return self.async_show_form(
            step_id="credenziali", data_schema=self.add_suggested_values_to_schema(
                vol.Schema(campi), {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD}),
            errors=errori, description_placeholders={"registro": cls.nome},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errori: dict[str, str] = {}
        if user_input is not None:
            dati = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            _alunni, _id, errori = await self._verifica(dati)
            if not errori:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]})
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            errors=errori, description_placeholders={"account": entry.title},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CompitappOptionsFlow:
        return CompitappOptionsFlow()


class CompitappOptionsFlow(OptionsFlowWithReload):
    """Le opzioni cambiate ricaricano l'integrazione (intervallo, figli seguiti)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[OPT_INTERVALLO] = int(user_input[OPT_INTERVALLO])
            user_input[OPT_GIORNI_PROSSIMI] = int(user_input[OPT_GIORNI_PROSSIMI])
            return self.async_create_entry(data=user_input)

        opz = self.config_entry.options
        alunni = [Alunno.da_dict(a) for a in self.config_entry.data.get(CONF_ALUNNI, [])]
        schema: dict[Any, Any] = {
            vol.Required(OPT_INTERVALLO, default=opz.get(OPT_INTERVALLO, DEFAULT_INTERVALLO)):
                NumberSelector(NumberSelectorConfig(min=15, max=240, step=5, mode=NumberSelectorMode.BOX,
                                                    unit_of_measurement="min")),
            vol.Required(OPT_SOGLIA, default=opz.get(OPT_SOGLIA, DEFAULT_SOGLIA)):
                NumberSelector(NumberSelectorConfig(min=1, max=10, step=0.25, mode=NumberSelectorMode.BOX)),
            vol.Required(OPT_GIORNI_PROSSIMI, default=opz.get(OPT_GIORNI_PROSSIMI, DEFAULT_GIORNI_PROSSIMI)):
                NumberSelector(NumberSelectorConfig(min=1, max=14, step=1, mode=NumberSelectorMode.BOX)),
        }
        if len(alunni) > 1:
            schema[vol.Optional(OPT_ALUNNI_ATTIVI, default=opz.get(OPT_ALUNNI_ATTIVI) or [a.id for a in alunni])] = \
                SelectSelector(SelectSelectorConfig(
                    options=[SelectOptionDict(value=a.id, label=a.nome_completo or a.nome) for a in alunni],
                    multiple=True, mode=SelectSelectorMode.LIST,
                ))
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
