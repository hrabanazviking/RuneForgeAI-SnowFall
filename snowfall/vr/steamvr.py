"""SteamVR location and driver-registration helpers (SF-050).

Everything here talks to the founder's own SteamVR install through
its shipped tools (vrpathreg) and config files (openvrpaths.vrpath,
steamvr.vrsettings). No address is hardcoded; every path comes from
config, the OpenVR paths file, or the standard Steam library
locations under the user's home.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


def openvr_paths_file() -> Path:
    return Path.home() / ".config" / "openvr" / "openvrpaths.vrpath"


def _read_openvr_paths():
    try:
        return json.loads(openvr_paths_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _is_steamvr_home(path) -> bool:
    if not path:
        return False
    root = Path(path).expanduser()
    return (root / "bin" / "linux64" / "vrserver").is_file() and (root / "bin" / "linux64" / "vrpathreg").is_file()


def find_steamvr_home(configured=""):
    """Locate a SteamVR install, or None. Order: explicit config,
    the OpenVR paths file's runtime entry, then the standard Steam
    library roots."""
    if configured:
        return Path(configured).expanduser() if _is_steamvr_home(configured) else None
    paths = _read_openvr_paths()
    for runtime in paths.get("runtime") or []:
        if _is_steamvr_home(runtime):
            return Path(runtime)
    home = Path.home()
    for root in (home / ".steam" / "steam", home / ".local" / "share" / "Steam"):
        candidate = root / "steamapps" / "common" / "SteamVR"
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if _is_steamvr_home(candidate):
            return candidate
    return None


def vrpathreg(steamvr_home) -> Path:
    return Path(steamvr_home) / "bin" / "linux64" / "vrpathreg"


def _run_vrpathreg(steamvr_home, *args) -> subprocess.CompletedProcess:
    return subprocess.run([str(vrpathreg(steamvr_home)), *args],
                          capture_output=True, text=True, timeout=30)


def register_driver(steamvr_home, driver_dir) -> None:
    result = _run_vrpathreg(steamvr_home, "adddriver", str(driver_dir))
    if result.returncode != 0:
        raise RuntimeError(f"vrpathreg adddriver failed: {result.stdout} {result.stderr}".strip())


def unregister_driver(steamvr_home, driver_dir) -> None:
    # Removal is best-effort at teardown: a driver dir that is not
    # registered is already the state we want.
    _run_vrpathreg(steamvr_home, "removedriver", str(driver_dir))


def registered_external_drivers():
    paths = _read_openvr_paths()
    return [str(p) for p in (paths.get("external_drivers") or [])]


def is_driver_registered(driver_dir) -> bool:
    target = str(Path(driver_dir))
    return any(str(Path(p)) == target for p in registered_external_drivers())


def vrserver_pids():
    """PIDs of running vrserver processes (exact-name match)."""
    try:
        result = subprocess.run(["pgrep", "-x", "vrserver"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(line) for line in result.stdout.split() if line.strip().isdigit()]


def steamvr_settings_path():
    paths = _read_openvr_paths()
    for config_dir in paths.get("config") or []:
        candidate = Path(config_dir) / "steamvr.vrsettings"
        if candidate.is_file():
            return candidate
    return None


def gpu_render_target_scale():
    """The render-target scale SteamVR's GPU-speed record applies to
    recommended render sizes, or None when no record exists. The
    SF-050 battery uses it to state the expected probe render size
    exactly instead of pretending SteamVR never scales."""
    path = steamvr_settings_path()
    if path is None:
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    gpu = doc.get("GpuSpeed") or {}
    scale = gpu.get("gpuSpeedRenderTargetScale")
    return float(scale) if isinstance(scale, (int, float)) and float(scale) > 0 else None


def vrserver_environment(base=None):
    """Environment for a vrserver child process.

    vrserver is a desktop-session program: started from a bare shell
    (a test runner, a device invoke) it cannot find the session bus
    or the X/Wayland sockets and its IPC namespace never comes up -
    clients then fail with IPC_ServerInitFailed. Fill the standard
    session variables from the user's runtime dir when they are
    absent; never override values the caller already has. All paths
    are discovered on the machine, nothing is hardcoded beyond the
    conventional per-user runtime location."""
    env = dict(os.environ if base is None else base)
    runtime = env.get("XDG_RUNTIME_DIR") or ""
    if not runtime or not Path(runtime).is_dir():
        candidate = Path(f"/run/user/{os.getuid()}")
        if candidate.is_dir():
            runtime = str(candidate)
            env["XDG_RUNTIME_DIR"] = runtime
    if runtime:
        bus = Path(runtime) / "bus"
        if "DBUS_SESSION_BUS_ADDRESS" not in env and bus.exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
        if "WAYLAND_DISPLAY" not in env:
            for name in ("wayland-0", "wayland-1"):
                if (Path(runtime) / name).exists():
                    env["WAYLAND_DISPLAY"] = name
                    break
    if "DISPLAY" not in env and Path("/tmp/.X11-unix/X0").exists():
        env["DISPLAY"] = ":0"
    if "XAUTHORITY" not in env and runtime:
        # SF-051: a scene application's compositor opens an SDL
        # window on the desktop session; without the session's X
        # authority file it cannot connect and every scene app fails
        # with Compositor_CannotConnectToDisplayServer. KDE/Wayland
        # sessions keep it as xauth_* in the runtime dir.
        for candidate in sorted(Path(runtime).glob("xauth_*")):
            if candidate.is_file():
                env["XAUTHORITY"] = str(candidate)
                break
    return env
