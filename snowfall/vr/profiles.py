"""Headset profile library for the SnowFall VR pack (SF-050).

A profile is the identity of a headset the virtual driver wears:
model, manufacturer, serial, tracking system, per-eye render size,
display frequency, field of view, and the SteamVR controller type.
The library ships as data (the delivered default below, mirroring
config.example.toml's [vr.profiles.*] tables); config may add or
override profiles wholesale. Adding a headset is adding a profile -
never a new code path (docs/VR-DESIGN.md).

Specs are the manufacturers' published figures (Meta, Valve, HTC,
PICO, December 2026). Where a manufacturer publishes no H/V split
(Index, Vive, Pico 4), the FOV values are the nominal simulation
values the driver presents, marked as such in the profile comments
in config.example.toml; the identity battery grades model,
manufacturer, serial, render size, display frequency, and
controller type - the fields a SteamVR application branches on.

Simulation scope, honestly: a profile presents the device's reported
properties and controller input profile to SteamVR. It does not
emulate any vendor's proprietary link software.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

# The input sources the native driver creates components for
# (vr/driver/src/controller_driver.cpp). The generated input profile
# declares exactly these paths.
INPUT_SOURCES = {
    "/input/system/click": {"type": "button", "order": 1},
    "/input/a/click": {"type": "button", "order": 2},
    "/input/b/click": {"type": "button", "order": 3},
    "/input/grip/click": {"type": "button", "order": 4},
    "/input/thumbstick/click": {"type": "button", "order": 5},
    "/input/thumbstick": {"type": "joystick", "order": 6},
    "/input/trigger/click": {"type": "button", "order": 7},
    "/input/trigger/value": {"type": "trigger", "order": 8},
    "/output/haptic": {"type": "vibration", "order": 9},
}

_STRING_FIELDS = ("model", "manufacturer", "serial_number", "tracking_system", "controller_type")
_INT_FIELDS = ("render_width", "render_height")
_FLOAT_FIELDS = ("display_frequency", "fov_horizontal_deg", "fov_vertical_deg")


@dataclass(frozen=True)
class HeadsetProfile:
    key: str
    model: str
    manufacturer: str
    serial_number: str
    tracking_system: str
    render_width: int
    render_height: int
    display_frequency: float
    display_frequencies: tuple = ()
    fov_horizontal_deg: float = 100.0
    fov_vertical_deg: float = 100.0
    controller_type: str = ""

    @property
    def input_profile_filename(self) -> str:
        return f"{self.controller_type}_profile.json"

    @property
    def input_profile_path(self) -> str:
        return "{snowfall_vr}/input/" + self.input_profile_filename


# The delivered library. Frequencies list every manufacturer-published
# rate; display_frequency is the rate the driver advertises.
DEFAULT_PROFILES = {
    "quest3": {
        "model": "Meta Quest 3", "manufacturer": "Oculus",
        "serial_number": "SFV1-QUEST3-0001", "tracking_system": "oculus",
        "render_width": 2064, "render_height": 2208,
        "display_frequency": 90.0, "display_frequencies": [72.0, 90.0, 120.0],
        "fov_horizontal_deg": 110.0, "fov_vertical_deg": 96.0,
        "controller_type": "oculus_touch",
    },
    "quest3s": {
        "model": "Meta Quest 3S", "manufacturer": "Oculus",
        "serial_number": "SFV1-QUEST3S-0001", "tracking_system": "oculus",
        "render_width": 1832, "render_height": 1920,
        "display_frequency": 90.0, "display_frequencies": [72.0, 90.0, 120.0],
        "fov_horizontal_deg": 96.0, "fov_vertical_deg": 90.0,
        "controller_type": "oculus_touch",
    },
    "index": {
        "model": "Valve Index", "manufacturer": "Valve",
        "serial_number": "SFV1-INDEX-0001", "tracking_system": "lighthouse",
        "render_width": 1440, "render_height": 1600,
        "display_frequency": 120.0, "display_frequencies": [80.0, 90.0, 120.0, 144.0],
        "fov_horizontal_deg": 108.0, "fov_vertical_deg": 104.0,
        "controller_type": "knuckles",
    },
    "vive": {
        "model": "HTC Vive", "manufacturer": "HTC",
        "serial_number": "SFV1-VIVE-0001", "tracking_system": "lighthouse",
        "render_width": 1080, "render_height": 1200,
        "display_frequency": 90.0, "display_frequencies": [90.0],
        "fov_horizontal_deg": 100.0, "fov_vertical_deg": 110.0,
        "controller_type": "vive_controller",
    },
    "pico4": {
        "model": "PICO 4", "manufacturer": "PICO",
        "serial_number": "SFV1-PICO4-0001", "tracking_system": "pico",
        "render_width": 2160, "render_height": 2160,
        "display_frequency": 90.0, "display_frequencies": [72.0, 90.0],
        "fov_horizontal_deg": 105.0, "fov_vertical_deg": 105.0,
        "controller_type": "pico_controller",
    },
}


def _coerce_profile(key, raw):
    if not isinstance(raw, dict):
        raise ValueError(f"vr profile {key!r}: profile must be a table")
    values = {"key": key}
    for name in _STRING_FIELDS:
        value = raw.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"vr profile {key!r}: {name} must be a non-empty string")
        values[name] = value
    for name in _INT_FIELDS:
        value = raw.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"vr profile {key!r}: {name} must be a positive integer")
        values[name] = value
    for name in _FLOAT_FIELDS:
        value = raw.get(name)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or float(value) <= 0.0:
            raise ValueError(f"vr profile {key!r}: {name} must be a positive number")
        values[name] = float(value)
    rates = raw.get("display_frequencies", [values["display_frequency"]])
    if not isinstance(rates, (list, tuple)) or not rates or any(
            not isinstance(r, (int, float)) or isinstance(r, bool) or float(r) <= 0.0 for r in rates):
        raise ValueError(f"vr profile {key!r}: display_frequencies must be a non-empty list of positive numbers")
    values["display_frequencies"] = tuple(float(r) for r in rates)
    if values["display_frequency"] not in values["display_frequencies"]:
        raise ValueError(f"vr profile {key!r}: display_frequency must be one of display_frequencies")
    if not (30.0 <= values["fov_horizontal_deg"] <= 220.0 and 30.0 <= values["fov_vertical_deg"] <= 220.0):
        raise ValueError(f"vr profile {key!r}: field of view out of bounds")
    return HeadsetProfile(**values)


def load_profiles(overrides=None):
    """The profile library: delivered defaults merged with config
    overrides (an override replaces the whole profile of that key).
    Raises ValueError on any malformed profile - fail closed."""
    raw_library = {k: dict(v) for k, v in DEFAULT_PROFILES.items()}
    if overrides:
        if not isinstance(overrides, dict):
            raise ValueError("vr profiles: overrides must be a table of tables")
        for key, raw in overrides.items():
            raw_library[str(key)] = raw
    return {key: _coerce_profile(key, raw) for key, raw in raw_library.items()}


def get_profile(library, name):
    profile = library.get(name)
    if profile is None:
        raise ValueError(f"unknown vr headset profile: {name!r} (library: {', '.join(sorted(library))})")
    return profile


def input_profile_json(profile):
    """The SteamVR device input profile for the profile's controller
    type, declaring exactly the sources the driver creates."""
    doc = {
        "jsonid": "input_profile",
        "controller_type": profile.controller_type,
        "input_bindingui_mode": "controller_handed",
        "input_source": INPUT_SOURCES,
        "default_bindings": [],
    }
    return json.dumps(doc, indent=4) + "\n"


def driver_settings_json(profile, control_socket="", frame_socket="", frame_max_edge=512, frame_rate_hz=30.0):
    """The driver's default.vrsettings content for a profile: the
    identity the native driver reads through IVRSettings at load."""
    doc = {
        "driver_snowfall_vr": {
            "enable": True,
            "profileName": profile.key,
            "modelNumber": profile.model,
            "manufacturerName": profile.manufacturer,
            "serialNumber": profile.serial_number,
            "trackingSystemName": profile.tracking_system,
            "renderWidth": profile.render_width,
            "renderHeight": profile.render_height,
            "displayFrequency": profile.display_frequency,
            "fovHorizontalDeg": profile.fov_horizontal_deg,
            "fovVerticalDeg": profile.fov_vertical_deg,
            "controllerType": profile.controller_type,
            "inputProfilePath": profile.input_profile_path,
            "controlSocket": control_socket,
            "frameSocket": frame_socket,
            "frameMaxEdge": int(frame_max_edge),
            "frameRateHz": float(frame_rate_hz),
        }
    }
    return json.dumps(doc, indent=4) + "\n"
