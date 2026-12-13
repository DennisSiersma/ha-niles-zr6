"""Fixtures for the Home Assistant integration tests."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402
from test_protocol import FakeZR6  # noqa: E402

from custom_components.niles_zr6.const import (  # noqa: E402
    CONF_NUM_ZONES,
    CONF_SOURCES,
    CONF_ZONE_NAMES,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations, socket_enabled):
    """Allow loading custom_components and local sockets (fake ZR-6)."""
    return


@pytest.fixture
async def fake_zr6():
    """A fake ZR-6 behind a real TCP socket."""
    server = FakeZR6()
    await server.start()
    yield server
    await server.stop()


@pytest.fixture
def mock_entry(fake_zr6):
    """A config entry pointing at the fake ZR-6."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Niles ZR-6 (127.0.0.1)",
        unique_id=f"127.0.0.1:{fake_zr6.port}",
        data={
            "host": "127.0.0.1",
            "port": fake_zr6.port,
            CONF_NUM_ZONES: 2,
            CONF_ZONE_NAMES: {"1": "Kitchen", "2": "Patio"},
            CONF_SOURCES: [f"Source {i}" for i in range(1, 7)],
        },
    )
