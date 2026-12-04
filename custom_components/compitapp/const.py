"""Costanti dell'integrazione CompitAPP."""
from __future__ import annotations

DOMAIN = "compitapp"

CONF_PROVIDER = "provider"
CONF_CODICE_SCUOLA = "codice_scuola"
CONF_ALUNNI = "alunni"

OPT_INTERVALLO = "intervallo_minuti"
OPT_SOGLIA = "soglia_voto"
OPT_GIORNI_PROSSIMI = "giorni_prossimi"
OPT_ALUNNI_ATTIVI = "alunni_attivi"

DEFAULT_INTERVALLO = 30
DEFAULT_SOGLIA = 6.0
DEFAULT_GIORNI_PROSSIMI = 3

# Evento Home Assistant per ogni tipo di novità
EVENTI = {
    "compiti": "compitapp_nuovo_compito",
    "voti": "compitapp_nuovo_voto",
    "assenze": "compitapp_nuova_assenza",
    "note": "compitapp_nuova_nota",
    "comunicazioni": "compitapp_nuova_comunicazione",
    "promemoria": "compitapp_nuovo_promemoria",
}

URL_CARD = "/compitapp/compitapp-card.js"
