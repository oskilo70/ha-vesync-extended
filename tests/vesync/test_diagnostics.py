"""Tests for the diagnostics data provided by the VeSync integration."""

from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
    get_diagnostics_for_device,
)
from pytest_homeassistant.typing import ClientSessionGenerator
from syrupy.assertion import SnapshotAssertion
from syrupy.matchers import path_type

from homeassistant.components.diagnostics import REDACTED
from homeassistant.components.vesync.const import DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.setup import async_setup_component


async def test_async_get_config_entry_diagnostics__no_devices(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    config_entry: ConfigEntry,
    config: ConfigType,
    snapshot: SnapshotAssertion,
    manager,
) -> None:
    """Test diagnostics for config entry."""
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    diag = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert isinstance(diag, dict)
    assert diag == snapshot


async def test_async_get_config_entry_diagnostics__single_humidifier(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    config_entry: ConfigEntry,
    config: ConfigType,
    snapshot: SnapshotAssertion,
    manager,
    humidifier,
) -> None:
    """Test diagnostics for config entry."""
    manager._dev_list["humidifiers"].append(humidifier)

    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    diag = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert isinstance(diag, dict)
    assert diag == snapshot


async def test_async_get_device_diagnostics__single_fan(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    hass_client: ClientSessionGenerator,
    config_entry: ConfigEntry,
    config: ConfigType,
    snapshot: SnapshotAssertion,
    manager,
    fan,
) -> None:
    """Test diagnostics for config entry."""
    manager._dev_list["fans"].append(fan)

    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "fan"), config_entry.entry_id
    )
    assert device is not None

    diag = await get_diagnostics_for_device(hass, hass_client, config_entry, device)

    assert isinstance(diag, dict)
    diag["home_assistant"]["entities"] = sorted(
        diag["home_assistant"]["entities"], key=lambda ent: ent["entity_id"]
    )
    assert diag == snapshot(
        matcher=path_type(
            {
                r".*\.last_changed$": (str,),
                r".*\.last_updated$": (str,),
                r".*\.last_reported$": (str,),
            },
            regex=True,
        )
    )


async def test_diagnostics_redacts_cid_and_last_response(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    config_entry: ConfigEntry,
    config: ConfigType,
    manager,
    fan,
    humidifier,
) -> None:
    """Test diagnostics for config entry redact cid and last_response."""
    # On a real device last_response is the raw cloud reply, not a method.
    fan.last_response = {"result": {"result": {"accountID": "ACC1", "token": "TOK1"}}}
    humidifier.last_response = {
        "result": {"result": {"accountID": "ACC2", "token": "TOK2"}}
    }
    manager._dev_list["fans"].append(fan)
    manager._dev_list["humidifiers"].append(humidifier)

    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    diag = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    for device in diag["devices"]:
        assert device["cid"] == REDACTED
        assert device["last_response"] == REDACTED

    def collect_strings(value: object) -> set[str]:
        """Collect every string in a diagnostics structure."""
        strings: set[str] = set()
        if isinstance(value, str):
            strings.add(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                strings |= collect_strings(key)
                strings |= collect_strings(item)
        elif isinstance(value, list):
            for item in value:
                strings |= collect_strings(item)
        return strings

    assert not collect_strings(diag) & {
        "200s-humidifier",
        "ACC1",
        "TOK1",
        "ACC2",
        "TOK2",
        "TESTACCOUNTID",
    }
    assert "ACC1" not in repr(diag)
    assert "TOK1" not in repr(diag)
    assert "ACC2" not in repr(diag)
    assert "TOK2" not in repr(diag)
