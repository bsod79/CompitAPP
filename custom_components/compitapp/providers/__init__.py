"""Registro dei provider disponibili."""
from __future__ import annotations

from .argo import ArgoProvider
from .base import ErroreAutenticazione, ErroreConnessione, ErroreProvider, Provider
from .classeviva import ClasseVivaProvider

PROVIDERS: dict[str, type[Provider]] = {
    ArgoProvider.id: ArgoProvider,
    ClasseVivaProvider.id: ClasseVivaProvider,
}

__all__ = [
    "PROVIDERS",
    "ErroreAutenticazione",
    "ErroreConnessione",
    "ErroreProvider",
    "Provider",
]
