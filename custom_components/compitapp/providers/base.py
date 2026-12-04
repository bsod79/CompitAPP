"""Interfaccia comune dei provider di registro elettronico.

Per aggiungere un registro: creare una sottoclasse di `Provider`, implementare `login` e
`scarica`, e registrarla in `providers/__init__.py`. Non dipende da Home Assistant.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, ClassVar

import aiohttp

from ..modelli import Alunno, Snapshot

TIMEOUT = aiohttp.ClientTimeout(total=30)


class ErroreProvider(Exception):
    """Errore generico del registro."""


class ErroreAutenticazione(ErroreProvider):
    """Credenziali rifiutate: serve un nuovo login dell'utente."""


class ErroreConnessione(ErroreProvider):
    """Registro non raggiungibile o risposta non valida: si riprova al prossimo ciclo."""


class Provider(ABC):
    """Un account su un registro elettronico, con uno o più alunni collegati."""

    id: ClassVar[str]
    nome: ClassVar[str]
    # Campi di configurazione oltre a username/password (es. codice scuola per Argo)
    campi_extra: ClassVar[tuple[str, ...]] = ()
    # Cosa sa fornire il registro: le entità e le viste della card si adattano
    capacita: ClassVar[frozenset[str]] = frozenset(
        {"compiti", "voti", "assenze", "note", "comunicazioni", "promemoria", "lezioni"}
    )

    def __init__(self, sessione: aiohttp.ClientSession, credenziali: dict[str, Any]) -> None:
        self._sessione = sessione
        self._credenziali = credenziali

    @property
    def username(self) -> str:
        return str(self._credenziali.get("username", "")).strip()

    @property
    def password(self) -> str:
        return str(self._credenziali.get("password", ""))

    def id_account(self) -> str:
        """Identificativo univoco dell'account (per evitare di configurarlo due volte)."""
        parti = [self.id, *(str(self._credenziali.get(c, "")).strip().lower() for c in self.campi_extra),
                 self.username.lower()]
        return "_".join(parti)

    @abstractmethod
    async def login(self) -> list[Alunno]:
        """Verifica le credenziali e restituisce gli alunni collegati all'account."""

    @abstractmethod
    async def scarica(self, alunno: Alunno, ultimo_sync: datetime | None) -> Snapshot:
        """Legge i dati dell'alunno. `ultimo_sync` permette ai registri che lo supportano
        di restituire solo le variazioni (l'archivio conserva il resto)."""
