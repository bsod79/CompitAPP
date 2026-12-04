"""Test dell'integrazione in un Home Assistant di prova (registro simulato)."""
from __future__ import annotations

import os
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.compitapp.const import DOMAIN
from custom_components.compitapp.modelli import (Alunno, Compito, Comunicazione, Lezione,
                                                 Promemoria, Snapshot, Voto)
from custom_components.compitapp.providers import ErroreAutenticazione, ErroreConnessione

ARGO = "custom_components.compitapp.providers.argo.ArgoProvider"
MARCO = Alunno(id="SG1:777", nome="Marco", cognome="Rossi", classe="2B", scuola="IC Verdi")
GIULIA = Alunno(id="SG1:778", nome="Giulia", cognome="Rossi", classe="5A", scuola="IC Verdi")
CREDENZIALI = {"provider": "argo", "codice_scuola": "SG1", "username": "genitore", "password": "segreta"}


class Registro:
    """Registro simulato: ogni alunno ha uno Snapshot modificabile dai test."""

    def __init__(self) -> None:
        oggi = dt_util.now().date()
        domani = oggi + timedelta(days=1)
        self.dati = {
            MARCO.id: Snapshot(
                alunno=MARCO,
                compiti=[Compito(data=domani, materia="Matematica", testo="Es. 1-5 pag. 30"),
                         Compito(data=domani, materia="Italiano", testo="Leggere il capitolo 3")],
                voti=[Voto(data=oggi - timedelta(days=3), materia="Matematica", valore="8", numero=8.0),
                      Voto(data=oggi - timedelta(days=1), materia="Italiano", valore="5½", numero=5.5)],
                comunicazioni=[Comunicazione(data=oggi, titolo="Uscita didattica", letta=False, uid="bac:1")],
                promemoria=[Promemoria(data=domani, testo="Portare il flauto")],
                lezioni=[Lezione(data=oggi - timedelta(days=7 * s), ora=1, materia="MATEMATICA") for s in range(3)],
            ),
            GIULIA.id: Snapshot(alunno=GIULIA),
        }
        self.errore: Exception | None = None

    async def scarica(self, alunno, ultimo_sync):
        if self.errore:
            raise self.errore
        return self.dati[alunno.id]


@pytest.fixture
def registro():
    r = Registro()
    with patch(f"{ARGO}.login", AsyncMock(return_value=[MARCO, GIULIA])), \
         patch(f"{ARGO}.scarica", side_effect=r.scarica):
        yield r


def _entita(hass: HomeAssistant, entry, dominio: str, chiave: str, alunno=MARCO) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(dominio, DOMAIN, f"{entry.entry_id}_{alunno.id}_{chiave}")
    assert entity_id, f"{dominio} {chiave} non trovato"
    return entity_id


async def _configura(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Argo", unique_id="argo_sg1_genitore",
                            data={**CREDENZIALI, "alunni": [MARCO.a_dict(), GIULIA.a_dict()]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_config_flow(hass: HomeAssistant, registro) -> None:
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"provider": "argo"})
    assert r["step_id"] == "credenziali"
    assert "codice_scuola" in r["data_schema"].schema
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"codice_scuola": " sg1 ", "username": "genitore", "password": "segreta"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["data"]["codice_scuola"] == "sg1"
    assert [a["nome"] for a in r["data"]["alunni"]] == ["Marco", "Giulia"]
    await hass.async_block_till_done()

    # Lo stesso account non si configura due volte
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"provider": "argo"})
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"codice_scuola": "SG1", "username": "genitore", "password": "x"})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "already_configured"


@pytest.mark.parametrize(("errore", "chiave"), [
    (ErroreAutenticazione("no"), "invalid_auth"), (ErroreConnessione("giù"), "cannot_connect")])
async def test_config_flow_errori(hass: HomeAssistant, errore, chiave) -> None:
    with patch("custom_components.compitapp.providers.classeviva.ClasseVivaProvider.login",
               AsyncMock(side_effect=errore)):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"provider": "classeviva"})
        assert "codice_scuola" not in r["data_schema"].schema
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"username": "u", "password": "p"})
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": chiave}


async def test_entita(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    domani = (dt_util.now().date() + timedelta(days=1)).isoformat()

    st = hass.states.get(_entita(hass, entry, "sensor", "compiti_domani"))
    assert st.state == "2"
    assert st.attributes["data"] == domani
    assert [x["materia"] for x in st.attributes["lista"]] == ["Italiano", "Matematica"]
    assert "Es. 1-5 pag. 30" in st.attributes["testo"]

    assert hass.states.get(_entita(hass, entry, "sensor", "media_voti")).state == "6.75"
    assert hass.states.get(_entita(hass, entry, "sensor", "ultimo_voto")).state == "5½"
    assert hass.states.get(_entita(hass, entry, "sensor", "comunicazioni")).state == "1"
    assert hass.states.get(_entita(hass, entry, "sensor", "compiti_domani", GIULIA)).state == "0"

    registro_attr = hass.states.get(_entita(hass, entry, "sensor", "registro")).attributes
    assert registro_attr["compitapp_card"] is True
    assert registro_attr["todo_entity"] == _entita(hass, entry, "todo", "compiti")
    assert registro_attr["alunno"]["classe"] == "2B"
    assert registro_attr["orario"][0]["materia"] == "Matematica"
    assert len(registro_attr["compiti"]) == 2

    todo = _entita(hass, entry, "todo", "compiti")
    assert hass.states.get(todo).state == "2"
    cal = _entita(hass, entry, "calendar", "compiti")
    risposta = await hass.services.async_call(
        "calendar", "get_events",
        {"start_date_time": dt_util.now(), "end_date_time": dt_util.now() + timedelta(days=3)},
        target={"entity_id": cal}, blocking=True, return_response=True)
    titoli = [e["summary"] for e in risposta[cal]["events"]]
    assert len(titoli) == 3 and any("Portare il flauto" in t for t in titoli)

    # I blueprint vengono installati nella configurazione
    assert os.path.exists(hass.config.path("blueprints", "automation", DOMAIN, "compitapp_mail_compiti.yaml"))


async def test_compito_fatto(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    todo = _entita(hass, entry, "todo", "compiti")
    chiave = registro.dati[MARCO.id].compiti[0].chiave
    await hass.services.async_call("todo", "update_item", {"item": chiave, "status": "completed"},
                                   target={"entity_id": todo}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(todo).state == "1"
    compiti = hass.states.get(_entita(hass, entry, "sensor", "registro")).attributes["compiti"]
    assert {c["id"]: c["fatto"] for c in compiti}[chiave] is True

    # Resta fatto anche dopo un riavvio dell'integrazione
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(todo).state == "1"


async def test_eventi_novita(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    voti = async_capture_events(hass, "compitapp_nuovo_voto")
    compiti = async_capture_events(hass, "compitapp_nuovo_compito")

    oggi = dt_util.now().date()
    registro.dati[MARCO.id].voti.append(Voto(data=oggi, materia="Storia", valore="9", numero=9.0))
    registro.dati[MARCO.id].compiti.append(Compito(data=oggi + timedelta(days=2), materia="Storia", testo="Cap. 4"))
    await hass.services.async_call(DOMAIN, "aggiorna", {}, blocking=True)
    await hass.async_block_till_done()

    assert len(voti) == 1 and len(compiti) == 1
    dati = voti[0].data
    assert (dati["materia"], dati["valore"], dati["alunno"]) == ("Storia", "9", "Marco")
    assert dati["device_id"] and "Storia: 9" in dati["messaggio"]
    assert compiti[0].data["titolo"] == "📚 Nuovo compito per Marco"


async def test_servizio_riepilogo(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    r = await hass.services.async_call(DOMAIN, "riepilogo", {"periodo": "domani"},
                                       blocking=True, return_response=True)
    assert r["numero"] == 2
    assert [a["alunno"] for a in r["alunni"]] == ["Marco", "Giulia"]
    assert "Compiti di Marco per domani" in r["testo"] and "Nessun compito" in r["testo"]
    assert "<table" in r["html"]

    marco = next(d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
                 if d.name == "Marco Rossi")
    r = await hass.services.async_call(DOMAIN, "riepilogo",
                                       {"alunno": marco.id, "periodo": "settimana", "escludi_fatti": True},
                                       blocking=True, return_response=True)
    assert [a["alunno"] for a in r["alunni"]] == ["Marco"] and r["numero"] == 2
    assert r["titolo"].startswith("Compiti di Marco per da ")


async def test_alunni_attivi(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {
        "intervallo_minuti": 60, "soglia_voto": 6, "giorni_prossimi": 5, "alunni_attivi": [GIULIA.id]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(minutes=60)
    assert [a.id for a in entry.runtime_data.alunni_attivi] == [GIULIA.id]


async def test_errori(hass: HomeAssistant, registro) -> None:
    entry = await _configura(hass)
    sensore = _entita(hass, entry, "sensor", "compiti_domani")

    # Registro irraggiungibile: restano gli ultimi dati letti
    registro.errore = ErroreConnessione("timeout")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(sensore).state == "2"

    # Password cambiata: Home Assistant chiede di rifare il login
    registro.errore = ErroreAutenticazione("password errata")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    flussi = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flussi] == ["reauth"]

    registro.errore = None
    r = await hass.config_entries.flow.async_configure(flussi[0]["flow_id"], {"password": "nuova"})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reauth_successful"
    assert entry.data["password"] == "nuova"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("expected_lingering_timers", [True])   # trigger orario dell'automazione
async def test_blueprint_mail(hass: HomeAssistant, registro) -> None:
    """Il blueprint chiede il riepilogo e lo passa al servizio di notifica, con l'HTML."""
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.common import async_mock_service

    await _configura(hass)
    chiamate = async_mock_service(hass, "notify", "prova")
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "mail", "alias": "Mail compiti", "use_blueprint": {
            "path": f"{DOMAIN}/compitapp_mail_compiti.yaml",
            "input": {"servizio_notifica": "notify.prova", "destinatari": "a@b.it, c@d.it"}}},
        {"id": "novita", "alias": "Novità", "use_blueprint": {
            "path": f"{DOMAIN}/compitapp_notifica_novita.yaml",
            "input": {"servizio_notifica": "notify.prova", "eventi": ["compitapp_nuovo_voto"], "soglia_voti": 6}}},
    ]})
    await hass.async_block_till_done()

    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.mail_compiti"}, blocking=True)
    await hass.async_block_till_done()
    assert len(chiamate) == 1
    dati = chiamate[0].data
    assert dati["title"] == "Compiti dei ragazzi"
    assert "Leggere il capitolo 3" in dati["message"]
    assert dati["target"] == ["a@b.it", "c@d.it"]
    assert "<table" in dati["data"]["html"]

    # Notifica novità: solo i voti sotto la soglia indicata
    oggi = dt_util.now().date()
    registro.dati[MARCO.id].voti += [Voto(data=oggi, materia="Storia", valore="9", numero=9.0),
                                     Voto(data=oggi, materia="Arte", valore="4½", numero=4.5)]
    await hass.services.async_call(DOMAIN, "aggiorna", {}, blocking=True)
    await hass.async_block_till_done()
    assert len(chiamate) == 2
    assert chiamate[1].data["message"] == "Arte: 4½"
