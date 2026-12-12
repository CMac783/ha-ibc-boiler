"""Tests for the pure helpers (no Home Assistant needed)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_MODEL_PATH = (
    Path(__file__).resolve().parents[1] / "custom_components" / "ibc_boiler" / "model.py"
)
_spec = importlib.util.spec_from_file_location("ibc_model", _MODEL_PATH)
model = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(model)

# Real response from an IBC SL 14-115 G3 (request 19)
STATUS_RESPONSE = (
    '{ "rbid": 0, "object_no": 19, "BoilerID": 0, "Status": "Heating", '
    '"Warnings": "None", "Errors": "None", "MBH": 27, "SupplyT": 170, '
    '"ReturnT": 157, "TargetT": 173, "StackT": 151, "AirT": -32766, '
    '"IndoorT": -32766, "OutdoorT": -3, "SecondaryT": -32766, "TankT": 178, '
    '"InletPressure": 14.600000, "OutletPressure": 0.000000, '
    '"DeltaPressure": 14.600000, "Servicing": 4, "Cycles": 22, "MajorError": 0, '
    '"MinorError": 0, "SystemError": 0, "WarnFlags": 0, "Pumps": 4, '
    '"IsActiveMaster": 0, "OpStatus": 0 }'
)


def test_parse_real_response() -> None:
    data = model.parse_response(STATUS_RESPONSE)
    assert data["Status"] == "Heating"
    assert data["MBH"] == 27
    assert data["InletPressure"] == pytest.approx(14.6)


def test_parse_tolerates_surrounding_junk() -> None:
    assert model.parse_response('garbage {"a": 1}\r\n\x00')["a"] == 1


@pytest.mark.parametrize("text", ["", "<html></html>", "[1, 2]"])
def test_parse_rejects_non_objects(text: str) -> None:
    with pytest.raises(ValueError):
        model.parse_response(text)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(170, 42.5), (157, 39.25), (-3, -0.75), (0, 0.0), (-32766, None), (None, None), ("x", None)],
)
def test_decode_temperature(raw, expected) -> None:
    assert model.decode_temperature(raw) == expected


@pytest.mark.parametrize(
    ("mask", "loads"),
    [(0, []), (1, [1]), (4, [3]), (5, [1, 3]), (15, [1, 2, 3, 4]), (None, []), ("2", [2])],
)
def test_active_loads(mask, loads) -> None:
    assert model.active_loads(mask) == loads


def test_gas_rate() -> None:
    assert model.gas_rate(27) == pytest.approx(27 * 0.001055056)
    assert model.gas_rate(100, 1.1) == pytest.approx(0.1160562)
    assert model.gas_rate(0) == 0.0
    assert model.gas_rate(-5) == 0.0
    assert model.gas_rate(None) == 0.0


def test_split_single_load() -> None:
    rates = model.split_gas_rate(1.0, [3], [1, 2, 3])
    assert rates == {"load_1": 0.0, "load_2": 0.0, "load_3": 1.0, "other": 0.0, "total": 1.0}


def test_split_two_loads_evenly() -> None:
    rates = model.split_gas_rate(1.0, [1, 2], [1, 2, 3])
    assert rates["load_1"] == rates["load_2"] == 0.5
    assert rates["load_3"] == rates["other"] == 0.0


def test_split_unnamed_load_goes_to_other() -> None:
    rates = model.split_gas_rate(1.0, [4], [1, 2, 3])
    assert rates["other"] == 1.0
    assert "load_4" not in rates


def test_split_no_load_flagged_goes_to_other() -> None:
    assert model.split_gas_rate(0.5, [], [1])["other"] == 0.5


def test_split_burner_off() -> None:
    rates = model.split_gas_rate(0.0, [3], [3])
    assert rates["load_3"] == 0.0
    assert rates["other"] == 0.0


def test_accumulator_left_riemann_sum() -> None:
    acc = model.GasAccumulator(max_gap=7200)
    assert acc.update(0, {"total": 1.0}) == {"total": 0.0}
    # 1 GJ/h held for one hour -> 1 GJ, even though the new reading is 0
    assert acc.update(3600, {"total": 0.0})["total"] == pytest.approx(1.0)
    assert acc.update(7200, {"total": 0.0})["total"] == 0.0


def test_accumulator_skips_long_gaps() -> None:
    acc = model.GasAccumulator(max_gap=120)
    acc.update(0, {"total": 1.0})
    assert acc.update(600, {"total": 1.0})["total"] == 0.0
    assert acc.update(610, {"total": 1.0})["total"] == pytest.approx(10 / 3600)


def test_accumulator_new_keys() -> None:
    acc = model.GasAccumulator(max_gap=120)
    acc.update(0, {"total": 0.0})
    assert acc.update(10, {"total": 0.0, "load_1": 1.0}) == {"total": 0.0, "load_1": 0.0}


def test_realistic_day_of_heating() -> None:
    """27 MBH for 6 hours of a day, polled every 10 s -> about 0.171 GJ."""
    acc = model.GasAccumulator(max_gap=120)
    total = 0.0
    for second in range(0, 86400 + 1, 10):
        mbh = 27 if second < 6 * 3600 else 0
        rates = model.split_gas_rate(model.gas_rate(mbh), [3] if mbh else [], [1, 2, 3])
        total += acc.update(second, rates)["load_3"]
    assert total == pytest.approx(27 * 0.001055056 * 6, rel=1e-6)


# ---------------------------------------------------------------------------
# IBC AHU
# ---------------------------------------------------------------------------

# Real StatusFull response from an IBC AHU-800 (note the duplicated AuxAirInT key)
AHU_RESPONSE = """{
\t"object":\t"StatusFull",
\t"requested":\t"read",
\t"Dampers":\t1,
\t"PumpOn":\t0,
\t"AuxAirInT":\t199,
\t"Humidity":\t51,
\t"FanDuty":\t20,
\t"FanRPM":\t421,
\t"CoolAirT":\t199,
\t"AC_CoilT":\t199,
\t"Barometer":\t930.3400268554688,
\t"FreezeGuard":\t0,
\t"Cycle":\t5,
\t"InletT":\t17.820556640625,
\t"OutletT":\t18.059051513671876,
\t"AirInT":\t17.552108764648438,
\t"AuxAirInT":\t199,
\t"AirOutT":\t17.224517822265624,
\t"OutdoorT":\t199,
\t"Model":\t1,
\t"SiteID":\t"",
\t"Faults":\t0,
\t"Warnings":\t48
}"""


def test_parse_real_ahu_response() -> None:
    data = model.parse_response(AHU_RESPONSE)
    assert data["Cycle"] == 5
    assert data["FanRPM"] == 421
    assert data["AuxAirInT"] == 199


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (17.820556640625, 17.82),
        (199, None),
        (-101, None),
        (100, 100.0),
        (-100, -100.0),
        (0, 0.0),
        (None, None),
        ("abc", None),
        (True, None),
    ],
)
def test_decode_ahu_temperature(raw, expected) -> None:
    assert model.decode_ahu_temperature(raw) == expected


def test_real_ahu_temperatures() -> None:
    data = model.parse_response(AHU_RESPONSE)
    assert model.decode_ahu_temperature(data["InletT"]) == 17.82
    assert model.decode_ahu_temperature(data["AirOutT"]) == 17.22
    # Not connected on this unit
    for key in ("OutdoorT", "AuxAirInT", "CoolAirT", "AC_CoilT"):
        assert model.decode_ahu_temperature(data[key]) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0, "startup"), (2, "standby"), (3, "heating"), (5, "fan"), (7, "fault"),
     (8, "fault"), (-1, "fault"), (None, None), ("x", None)],
)
def test_ahu_cycle(raw, expected) -> None:
    assert model.ahu_cycle(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(1, "AHU800"), (4, "AHU2000"), (0, "Undefined"), (9, "Undefined"), (None, "Undefined")],
)
def test_ahu_model(raw, expected) -> None:
    assert model.ahu_model(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"), [(48, 48), ("3", 3), ("2.0", 2), (None, 0), (True, 1), ("x", 0)]
)
def test_as_int(raw, expected) -> None:
    assert model.as_int(raw) == expected


# --- AHU fan settings -------------------------------------------------------

# What the AHU's Advanced Settings page sent in a save the AHU accepted
# ("Success": 6), as the browser encoded it.
AHU_SAVE_QUERY = (
    "{%20%22object%22:%20%22Settings%22,%20%22request%22:%20%22save%22,"
    "%20%20%22FanOffDelay%22:%2045,%20%20%22FanOnlyMin%22:%2020,"
    "%20%20%22HeatFanMin1%22:%2040,%20%20%22HeatFanMin2%22:%2070,"
    "%20%20%22CoolFanMin1%22:%2080,%20%20%22CoolFanMin2%22:%20100%20}"
)


def test_ahu_save_payload_matches_the_web_page() -> None:
    from urllib.parse import quote

    payload = model.ahu_save_payload(
        {
            "FanOffDelay": 45,
            "FanOnlyMin": 20,
            "HeatFanMin1": 40,
            "HeatFanMin2": 70,
            "CoolFanMin1": 80,
            "CoolFanMin2": 100,
        }
    )
    # Same encoding the client uses (api.IBCAHUClient._async_send)
    assert quote(payload, safe="{}:,") == AHU_SAVE_QUERY


def test_ahu_save_payload_single_value() -> None:
    assert (
        model.ahu_save_payload({"FanOnlyMin": 35.0})
        == '{ "object": "Settings", "request": "save",  "FanOnlyMin": 35 }'
    )


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"HeatTargetT": 40},  # not a fan setting
        {"FanOnlyMin": 101},
        {"FanOnlyMin": -1},
        {"FanOnlyMin": 14},  # AHU refuses speeds below 15 %
        {"FanOnlyMin": 20.5},
        {"FanOnlyMin": True},
        {"FanOffDelay": 601},
    ],
)
def test_ahu_save_payload_rejects(values: dict) -> None:
    with pytest.raises(ValueError):
        model.ahu_save_payload(values)


def test_ahu_save_succeeded() -> None:
    reply = model.parse_response(
        '{\n\t"object":\t"Settings",\n\t"requested":\t"save",\n\t"Success":\t6\n}\n\n'
    )
    assert model.ahu_save_succeeded(reply, 6)
    # A save that only stored some values is a failure
    assert not model.ahu_save_succeeded(reply, 7)
    assert not model.ahu_save_succeeded({"requested": "read", "Success": 1}, 1)
    assert not model.ahu_save_succeeded({"requested": "save"}, 1)


def test_ahu_setting_limits_follow_the_other_speeds() -> None:
    settings = {
        "FanOnlyMin": 20,
        "HeatFanMin1": 40,
        "HeatFanMin2": 70,
        "CoolFanMin1": 80,
        "CoolFanMin2": 100,
        "FanOffDelay": 45,
    }
    # Seen on an AHU-800: fan only 71 saved, 84 refused, cool stage 1 at 80
    assert model.ahu_setting_limits("FanOnlyMin", settings) == (15, 80)
    assert model.ahu_setting_limits("HeatFanMin1", settings) == (15, 70)
    assert model.ahu_setting_limits("HeatFanMin2", settings) == (40, 100)
    assert model.ahu_setting_limits("CoolFanMin1", settings) == (20, 100)
    assert model.ahu_setting_limits("CoolFanMin2", settings) == (80, 100)
    assert model.ahu_setting_limits("FanOffDelay", settings) == (0, 600)
    # Before the settings are read: the plain ranges
    assert model.ahu_setting_limits("FanOnlyMin", None) == (15, 100)


@pytest.mark.parametrize(
    ("modes", "current", "expected"),
    [
        (["Auto low", "Low"], "Low", "Auto low"),  # Honeywell-style, fan held on
        (["Auto low", "Low"], "Auto low", None),  # already auto
        (["auto", "on", "circulate"], "on", "auto"),
        (["on", "off"], "on", None),  # no auto mode
        (["Auto", "Auto low", "On"], "On", "Auto"),  # exact auto preferred
        ([], "on", None),
        (["auto", "on"], None, None),
    ],
)
def test_thermostat_auto_fan_mode(modes, current, expected) -> None:
    assert model.thermostat_auto_fan_mode(modes, current) == expected


def test_ahu_fan_stopped() -> None:
    assert model.ahu_fan_stopped({"Cycle": 2, "FanDuty": 0, "FanRPM": 0})  # standby
    assert not model.ahu_fan_stopped({"Cycle": 5, "FanDuty": 20, "FanRPM": 425})  # fan
    # Between cycles with the fan still turning: not stopped
    assert not model.ahu_fan_stopped({"Cycle": 6, "FanDuty": 20, "FanRPM": 400})
    assert model.ahu_fan_stopped({"Cycle": 6, "FanDuty": 0, "FanRPM": 0})
    assert not model.ahu_fan_stopped({})
