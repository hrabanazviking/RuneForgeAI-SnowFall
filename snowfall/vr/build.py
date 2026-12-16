"""Build + assembly of the SnowFall VR driver directory (SF-050).

Compiles the native driver (and the probe, when a SteamVR home is
known) with CMake and assembles a SteamVR-loadable driver directory:

    <driver_dir>/
        driver.vrdrivermanifest
        bin/linux64/driver_snowfall_vr.so
        resources/settings/default.vrsettings   (rendered per profile)
        resources/input/<controller_type>_profile.json

The build is a plain local compile - no containers, no services.
Build outputs live outside the repo (the session's state dir); the
repo carries only sources.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from snowfall.vr import profiles as profiles_mod

DRIVER_NAME = "snowfall_vr"


def driver_source_dir(repo_root) -> Path:
    return Path(repo_root) / "vr" / "driver"


def build_driver(repo_root, build_dir, steamvr_home=None, jobs=4):
    """Configure + build the driver and probe. Returns a dict with
    the build dir, the shared library, and the probe (or None).
    Raises RuntimeError with the compiler log tail on failure."""
    source = driver_source_dir(repo_root)
    if not (source / "CMakeLists.txt").is_file():
        raise RuntimeError(f"VR driver sources not found under {source}")
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    configure = ["cmake", "-S", str(source), "-B", str(build_dir), "-DCMAKE_BUILD_TYPE=Release"]
    if steamvr_home:
        configure.append(f"-DSTEAMVR_HOME={steamvr_home}")
    log = []
    for command in (configure, ["cmake", "--build", str(build_dir), "-j", str(jobs)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        log.append(result.stdout + result.stderr)
        if result.returncode != 0:
            raise RuntimeError("VR driver build failed:\n" + "\n".join(log)[-4000:])
    library = build_dir / "lib" / "driver_snowfall_vr.so"
    if not library.is_file():
        raise RuntimeError(f"VR driver build produced no library at {library}")
    probe = build_dir / "bin" / "snowfall_vr_probe"
    return {
        "build_dir": build_dir,
        "library": library,
        "probe": probe if probe.is_file() else None,
        "log": "\n".join(log),
    }


def build_sample_app(repo_root, build_dir, steamvr_home=None, jobs=4):
    """SF-054: configure + build the VR sample application (the
    hellovr-class proof app). Returns a dict with the build dir and
    the executable path (or None when no SteamVR home is known)."""
    source = Path(repo_root) / "vr" / "driver"
    if not (source / "CMakeLists.txt").is_file() or not (Path(repo_root) / "vr" / "scene_app" / "scene_app.cpp").is_file():
        raise RuntimeError(f"VR scene app sources not found under {source.parent}")
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    configure = ["cmake", "-S", str(source), "-B", str(build_dir), "-DCMAKE_BUILD_TYPE=Release"]
    if steamvr_home:
        configure.append(f"-DSTEAMVR_HOME={steamvr_home}")
    log = []
    for command in (configure, ["cmake", "--build", str(build_dir), "-j", str(jobs)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        log.append(result.stdout + result.stderr)
        if result.returncode != 0:
            raise RuntimeError("VR sample app build failed:\n" + "\n".join(log)[-4000:])
    app = build_dir / "bin" / "snowfall_vr_scene_app"
    return {"build_dir": build_dir, "app": app if app.is_file() else None, "log": "\n".join(log)}


def assemble_driver_dir(repo_root, library, dest_dir, profile, control_socket="", frame_socket="", frame_max_edge=512, frame_rate_hz=30.0):
    """Assemble (or refresh) the loadable driver directory for a
    profile: manifest, library, rendered settings, input profile."""
    source = driver_source_dir(repo_root)
    dest = Path(dest_dir)
    (dest / "bin" / "linux64").mkdir(parents=True, exist_ok=True)
    (dest / "resources" / "settings").mkdir(parents=True, exist_ok=True)
    (dest / "resources" / "input").mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "driver.vrdrivermanifest", dest / "driver.vrdrivermanifest")
    shutil.copy2(library, dest / "bin" / "linux64" / "driver_snowfall_vr.so")
    (dest / "resources" / "settings" / "default.vrsettings").write_text(
        profiles_mod.driver_settings_json(profile, str(control_socket), frame_socket=str(frame_socket), frame_max_edge=frame_max_edge, frame_rate_hz=frame_rate_hz), encoding="utf-8")
    (dest / "resources" / "input" / profile.input_profile_filename).write_text(
        profiles_mod.input_profile_json(profile), encoding="utf-8")
    return dest
