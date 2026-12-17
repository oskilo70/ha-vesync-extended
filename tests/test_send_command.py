"""Tests for the `vesync.send_command` status read-back.

The status is only meaningful for a Superior 6000S, and a failed read-back
must not lose the command's reply.
"""

import asyncio
import enum
import sys
import types
from types import SimpleNamespace
from typing import Any

from fakes import repo_root


def _stub(name: str, **attrs: Any) -> types.ModuleType:
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


class VeSyncSuperior6000S:
    """Stands in for pyvesync's class, which is_superior_6000s tests with."""


class VeSyncServerError(Exception):
    """pyvesync raises this from update() on a device-level error code."""


def _install_stubs() -> None:
    class SupportsResponse(enum.Enum):
        NONE = "none"
        OPTIONAL = "optional"
        ONLY = "only"

    class ServiceValidationError(Exception):
        pass

    class Schema:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    _stub(
        "probatio",
        Schema=Schema,
        Required=lambda key, **kwargs: key,
        Optional=lambda key, **kwargs: key,
    )
    _stub("pyvesync")
    _stub("pyvesync.base_devices")
    _stub("pyvesync.base_devices.vesyncbasedevice", VeSyncBaseDevice=object)
    _stub("pyvesync.devices")
    _stub(
        "pyvesync.devices.vesynchumidifier",
        VeSyncSuperior6000S=VeSyncSuperior6000S,
    )
    _stub("pyvesync.utils")
    _stub("pyvesync.utils.helpers", Helpers=SimpleNamespace())
    _stub("homeassistant")
    _stub(
        "homeassistant.core",
        HomeAssistant=object,
        ServiceCall=object,
        ServiceResponse=dict,
        SupportsResponse=SupportsResponse,
        callback=lambda func: func,
    )
    _stub("homeassistant.exceptions", ServiceValidationError=ServiceValidationError)
    _stub("homeassistant.helpers")
    _stub("homeassistant.helpers.config_validation", string=str)
    _stub("homeassistant.helpers.device_registry")
    _stub("homeassistant.helpers.service")
    # `from .const import DOMAIN` needs a package for the relative import.
    pkg = _stub("vesync_under_test")
    pkg.__path__ = []
    _stub("vesync_under_test.const", DOMAIN="vesync")


def _load() -> types.ModuleType:
    _install_stubs()
    import importlib.util

    path = repo_root() / "custom_components/vesync/superior6000s.py"
    spec = importlib.util.spec_from_file_location(
        "vesync_under_test.superior6000s", path
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# What pyvesync's PurifierVitalDetailsResult carries for a Vital 100S/200S or
# an Everest Air: the status keys a 6000S status has, plus more.
VITAL_STATUS = {
    "powerSwitch": 1,
    "filterLifePercent": 80,
    "workMode": "auto",
    "manualSpeedLevel": 1,
    "fanSpeedLevel": 1,
    "AQLevel": 1,
    "PM25": 3,
}

# What a Superior 6000S reports: the humidifier keys and the extra fields
# only this model carries.
SUPERIOR_STATUS = {
    "powerSwitch": 1,
    "filterLifePercent": 100,
    "workMode": "auto",
    "humidity": 45,
    "humiditySet": 50,
    "dryingRemain": 0,
}

# What a coordinator poll left on the device before the command ran.
PREVIOUS_POLL = {
    "powerSwitch": 1,
    "filterLifePercent": 90,
    "workMode": "autoPro",
    "humidity": 44,
}


class _Reply:
    """The part of a pyvesync device send_command relies on."""

    device_name = "Device"

    async def call_bypassv2_api(self, method: str, data: dict | None = None):
        return {
            "code": 0,
            "msg": "request success",
            "result": {"code": 0, "result": {}},
        }


class VitalPurifier(_Reply):
    """A non-6000S device whose status reply holds the 6000S status keys."""

    device_name = "Bedroom Vital 200S"

    def __init__(self) -> None:
        self.last_response: Any = None

    async def update(self) -> None:
        # Helpers.process_dev_response stores the whole reply on the device.
        self.last_response = SimpleNamespace(
            response_data={
                "code": 0,
                "msg": "request success",
                "result": {"code": 0, "result": dict(VITAL_STATUS)},
            }
        )


class Superior6000S(VeSyncSuperior6000S, _Reply):
    """A Superior 6000S whose status read-back succeeds."""

    device_name = "Living room 6000S"

    def __init__(self) -> None:
        self.last_response: Any = None

    async def update(self) -> None:
        self.last_response = SimpleNamespace(
            response_data={
                "code": 0,
                "msg": "request success",
                "result": {"code": 0, "result": dict(SUPERIOR_STATUS)},
            }
        )


class Superior6000SServerError(Superior6000S):
    """A Superior 6000S whose status read-back hits a cloud error."""

    def __init__(self) -> None:
        super().__init__()
        # The coordinator's previous poll is still on the device: pyvesync only
        # replaces last_response when the read succeeds.
        self.last_response = SimpleNamespace(
            response_data={
                "code": 0,
                "msg": "request success",
                "result": {"code": 0, "result": dict(SUPERIOR_STATUS)},
            }
        )

    async def update(self) -> None:
        raise VeSyncServerError("server error")


class PolledSuperior6000S(Superior6000S):
    """A Superior 6000S the coordinator has already polled."""

    def __init__(self) -> None:
        super().__init__()
        self.last_response = SimpleNamespace(
            response_data={
                "code": 0,
                "msg": "request success",
                "result": {"code": 0, "result": dict(PREVIOUS_POLL)},
            }
        )

    async def update(self) -> None:
        raise VeSyncServerError("server error")


class FakeCoordinator:
    """Records the refresh calls the action makes."""

    def __init__(self) -> None:
        self.extra_status_calls = 0
        self.listener_calls = 0

    def capture_extra_status(self) -> None:
        self.extra_status_calls += 1

    def async_update_listeners(self) -> None:
        self.listener_calls += 1


def _run(
    mod: types.ModuleType, device: _Reply
) -> tuple[dict[str, Any], FakeCoordinator]:
    """Call the action with ``device`` and return (reply, coordinator)."""
    coordinator = FakeCoordinator()
    mod._find_device = lambda hass, device_id: (coordinator, device)
    call = SimpleNamespace(
        hass=None,
        data={
            "device_id": "abc",
            "method": "getPurifierStatus",
            "data": {"foo": "bar"},
        },
    )
    reply = asyncio.run(mod._async_handle_send_command(call))
    return reply, coordinator


def test_a_non_6000s_device_gets_no_status() -> None:
    """A Vital purifier carries the same status keys but is not a 6000S."""
    mod = _load()
    reply, coordinator = _run(mod, VitalPurifier())
    assert reply["status"] is None, (
        "the status keys are not unique to a 6000S, so a Vital purifier "
        f"must not get one back: {reply['status']}"
    )
    assert reply["method"] == "getPurifierStatus"
    assert reply["data"] == {"foo": "bar"}
    assert reply["code"] == 0
    assert reply["msg"] == "request success"
    assert reply["device_code"] == 0
    assert coordinator.extra_status_calls == 1
    assert coordinator.listener_calls == 1


def test_a_failed_read_back_keeps_the_reply() -> None:
    """A cloud error on the read-back must not raise or lose the reply."""
    mod = _load()
    reply, coordinator = _run(mod, Superior6000SServerError())
    assert reply["status"] is None
    assert reply["device_code"] == 0
    assert coordinator.extra_status_calls == 1
    assert coordinator.listener_calls == 1


def test_a_failed_read_back_on_a_6000s_reports_no_status() -> None:
    """The failed read-back must not hand back the previous poll's status."""
    mod = _load()
    reply, coordinator = _run(mod, PolledSuperior6000S())
    assert reply["status"] is None, (
        "the read-back failed, so status must be null, but it is the status "
        f"from before the command: {reply['status']}"
    )
    assert reply["device_code"] == 0
    assert coordinator.extra_status_calls == 1
    assert coordinator.listener_calls == 1


def test_a_6000s_gets_the_status_read_back() -> None:
    """The 6000S keeps its status in the reply."""
    mod = _load()
    reply, coordinator = _run(mod, Superior6000S())
    assert reply["status"] == SUPERIOR_STATUS
    assert coordinator.extra_status_calls == 1
    assert coordinator.listener_calls == 1
