"""Relative humidity, which some Mysa accessories advertise over HomeKit."""

from unittest.mock import AsyncMock, patch

from aiohomekit.model import Accessories
from aiohomekit.model.characteristics import CharacteristicsTypes
from aiohomekit.testing import FakeController
import pytest

from mysa_client.homekit import Field, HomeKitProtocol, HomeKitWriteRejectedError
from tests.homekit_helpers import (
    HKID,
    PAIRING_DATA,
    fake_characteristic_address,
    load_json,
    make_controller,
    update_fake_characteristic,
)

HUMIDITY = CharacteristicsTypes.RELATIVE_HUMIDITY_CURRENT
THERMOSTAT = "0000004A-0000-1000-8000-0026BB765291"
# Standard HAP definition; not copied from a device.
CHARACTERISTIC = {
    "type": "00000010-0000-1000-8000-0026BB765291",
    "iid": 715,
    "perms": ["pr", "ev"],
    "format": "float",
    "value": 45,
    "unit": "percentage",
    "minValue": 0,
    "maxValue": 100,
    "minStep": 1,
}


async def _device(separate_service: bool = False):
    profile = load_json("homekit_bb_v2_0_l.json")
    services = profile[0]["services"]
    if separate_service:
        services.append(
            {
                "iid": 712,
                "type": "00000082-0000-1000-8000-0026BB765291",
                "characteristics": [CHARACTERISTIC],
            }
        )
    else:
        thermostat = next(
            s for s in services if s["type"].upper() in (THERMOSTAT, "4A")
        )
        thermostat["characteristics"].append(CHARACTERISTIC)
    controller = FakeController()
    await controller.async_start()
    pairing = await controller.add_paired_device(
        Accessories.from_list(profile), alias=HKID
    )
    pairing.pairing_data = dict(PAIRING_DATA)
    controller.aliases[HKID] = pairing
    device = HomeKitProtocol.from_controller(controller).load_pairing(PAIRING_DATA)
    await device.async_connect()
    return pairing, device


async def test_absent_without_the_characteristic() -> None:
    """The Lite does not advertise humidity."""
    controller = await make_controller(paired=True)
    device = HomeKitProtocol.from_controller(controller).load_pairing(PAIRING_DATA)
    await device.async_connect()
    assert Field.CURRENT_HUMIDITY not in device.supported_fields
    await device.async_close()


@pytest.mark.parametrize("separate_service", [False, True])
async def test_reads_and_follows_events(separate_service: bool) -> None:
    """Humidity is read from the thermostat or a humidity sensor service."""
    pairing, device = await _device(separate_service)
    assert device.state[Field.CURRENT_HUMIDITY] == 45.0
    assert isinstance(device.state[Field.CURRENT_HUMIDITY], float)
    assert fake_characteristic_address(pairing, HUMIDITY) in set(pairing.subscriptions)
    update_fake_characteristic(pairing, HUMIDITY, 52)
    assert device.state[Field.CURRENT_HUMIDITY] == 52.0
    await device.async_close()


async def test_cannot_be_written() -> None:
    """Humidity is a measurement."""
    pairing, device = await _device()
    with (
        patch.object(pairing, "put_characteristics", new=AsyncMock()) as put,
        pytest.raises(HomeKitWriteRejectedError, match="read-only"),
    ):
        await device.async_write({Field.CURRENT_HUMIDITY: 50.0})
    put.assert_not_called()
    await device.async_close()
