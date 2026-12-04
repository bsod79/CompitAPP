"""Fixture comuni."""
from __future__ import annotations

import sys

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"

if sys.platform == "win32":
    # Su Windows l'event loop di asyncio apre un socketpair TCP locale, che pytest-socket
    # blocca: si lasciano liberi i socket (le richieste HTTP restano comunque simulate).
    import pytest_socket

    pytest_socket.disable_socket = lambda *args, **kwargs: None
    pytest_socket.socket_allow_hosts = lambda *args, **kwargs: None


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Carica le integrazioni da custom_components/ in tutti i test."""
    yield
