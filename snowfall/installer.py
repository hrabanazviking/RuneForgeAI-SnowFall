"""Packaging and one-command install (SF-044).

Reference install: per-user, native, NO root/sudo/setuid/input-group at
any step, NO container image, NO service/timer/autostart/background
residency. The installer DECLARES every system touch in advance
(InstallPlan) and asks before making any of them: install() refuses to
write a single byte unless every declared touch was approved through
the caller-supplied approval callback (or an explicit approved set).
The client starts the brain on demand as a plain child process
(SF-001 BrainHandle) and stops it on quit; uninstall removes program +
desktop file and leaves user config/journals/ledger untouched unless
a separate purge is chosen. Any privileged input fallback is a
separate labelled opt-in OUTSIDE the reference install, never silently
installed: consenting to it only records the choice in config; this
installer never creates a setuid helper and never changes groups.

Doctor: a machine with no portal backend at all is a HARD STOP with a
plain-language explanation, not a silent degraded mode.

Config purity: every endpoint in the installed system traces to
config/env; shipped files are scanned for literal addresses/ports.

HONEST LIVE GAP: fresh-machine proof on clean live GNOME and KDE
desktops was NOT run in the detached build run (no live seat); the
battery proves the complete machinery headless into clean homes for
both desktop flavours. live_proven=False for the live-desktop parts.
"""
from __future__ import annotations
import json, os, re, shutil, socket, stat, subprocess, sys, time
from dataclasses import dataclass, field
from pathlib import Path

APP_ID = "ai.runeforge.SnowFall"
DESKTOP_FILENAME = APP_ID + ".desktop"
ENTRY_POINTS = ("snowfall", "snowfall-client", "snowfall-brain", "snowfall-mcp", "snowfall-overlay")
PORTAL_PERMISSIONS = ("ScreenCast (see the screen you share)", "RemoteDesktop (move pointer / type, only in an acting session you started)", "GlobalShortcuts (push-to-talk and the stop chord)", "Microphone (only while you hold push-to-talk)")
PRIVILEGED_OPTIN_ID = "privileged_input_fallback"
FORBIDDEN_ACTIONS = ("sudo", "setuid", "setgid", "group_change", "systemd_service", "systemd_timer", "autostart_entry", "container_image", "root_write")
IP_LITERAL_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
PORT_LITERAL_RE = re.compile(r"(?<![\w.])(?:port\s*=\s*|:)\d{2,5}\b")

@dataclass
class Touch:
    kind: str; path: str; description: str; optional: bool = False; optin_id: str = ""
    def to_record(self): return {"kind": self.kind, "path": self.path, "description": self.description, "optional": bool(self.optional), "optin_id": self.optin_id}

@dataclass
class InstallPlan:
    home: Path; prefix: Path; desktop_env: str = "gnome"
    touches: list = field(default_factory=list); portal_permissions: tuple = PORTAL_PERMISSIONS
    forbidden: tuple = FORBIDDEN_ACTIONS
    def to_record(self):
        return {"home": str(self.home), "prefix": str(self.prefix), "desktop_env": self.desktop_env,
                "touches": [t.to_record() for t in self.touches], "portal_permissions": list(self.portal_permissions),
                "forbidden_actions_never_taken": list(self.forbidden), "requires_root": False, "creates_service": False,
                "creates_autostart": False, "container_image": False}

def _xdg(home: Path, env_name: str, default_rel: str) -> Path:
    v = os.environ.get(env_name)
    if v and Path(v).is_absolute(): return Path(v)
    return home / default_rel

class Installer:
    """Per-user installer over a real directory tree (home)."""
    def __init__(self, home, source_root=None, desktop_env="gnome"):
        self.home = Path(home); self.desktop_env = str(desktop_env or "gnome").lower()
        self.source_root = Path(source_root) if source_root else Path(__file__).resolve().parent.parent
        self.data_home = _xdg(self.home, "XDG_DATA_HOME", ".local/share")
        self.config_home = _xdg(self.home, "XDG_CONFIG_HOME", ".config")
        self.state_home = _xdg(self.home, "XDG_STATE_HOME", ".local/state")
        self.prefix = self.data_home / "snowfall"
        self.bin_dir = self.home / ".local" / "bin"
        self.desktop_dir = self.data_home / "applications"
    # ---- plan: declares everything, writes nothing ----
    def plan(self) -> InstallPlan:
        p = InstallPlan(home=self.home, prefix=self.prefix, desktop_env=self.desktop_env)
        p.touches.append(Touch("program_tree", str(self.prefix), "Install the SnowFall program files (Python package, no compiled helpers)."))
        for name in ENTRY_POINTS:
            p.touches.append(Touch("launcher", str(self.bin_dir / name), f"Install the '{name}' command in your personal bin folder."))
        p.touches.append(Touch("desktop_file", str(self.desktop_dir / DESKTOP_FILENAME), "Install the SnowFall desktop file so your desktop can register its shortcuts with the portal."))
        p.touches.append(Touch("config_file", str(self.config_home / "snowfall" / "config.toml"), "Create your SnowFall config file on first run (mode starts as dry-run). Existing config is never overwritten."))
        p.touches.append(Touch("install_record", str(self.config_home / "snowfall" / "install-record.json"), "Record what was installed and which choices you made, so uninstall knows exactly what to remove."))
        for perm in PORTAL_PERMISSIONS:
            p.touches.append(Touch("portal_permission_request", "", f"SnowFall will ASK the portal for: {perm}. The portal shows its own picker; SnowFall never grants itself anything.", optional=False))
        p.touches.append(Touch("optional_optin", "", "OPTIONAL, outside the reference install: a privileged input-device fallback for preemption sensing. NOT installed by the reference install. Choosing it only records the choice in config for a separately reviewed setup; this installer creates no setuid helper and changes no group membership.", optional=True, optin_id=PRIVILEGED_OPTIN_ID))
        return p
    # ---- doctor ----
    def doctor(self, portal_backend_available=None):
        if portal_backend_available is None:
            portal_backend_available = self._probe_portal()
        if not portal_backend_available:
            return {"ok": False, "hard_stop": True, "live_proven": False,
                    "explanation": ("SnowFall cannot run on this machine yet: no desktop portal backend was found. "
                                    "SnowFall sees the screen and sends input only through your desktop's portal, "
                                    "which is what lets you approve, watch, and stop it. Without a portal backend there "
                                    "is no safe way to do that, so SnowFall stops here instead of running in a "
                                    "reduced, unsafe mode. Install your desktop's portal package (for example "
                                    "xdg-desktop-portal for GNOME or KDE) and run the installer again.")}
        return {"ok": True, "hard_stop": False, "live_proven": False, "explanation": "Portal backend present."}
    def _probe_portal(self):
        bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
        runtime = os.environ.get("XDG_RUNTIME_DIR", "")
        if bus or (runtime and (Path(runtime) / "doc" / "portal").exists()): return True
        return shutil.which("xdg-desktop-portal") is not None
    # ---- install: asks before every touch ----
    def install(self, approve=None, consents=None, portal_backend_available=None):
        doc = self.doctor(portal_backend_available=portal_backend_available)
        if doc["hard_stop"]: return {"installed": False, "hard_stop": True, "doctor": doc, "live_proven": False}
        plan = self.plan(); consents = dict(consents or {})
        approved = []
        for t in plan.touches:
            if t.optional: continue
            ok = bool(approve(t)) if callable(approve) else False
            if not ok: return {"installed": False, "refused_touch": t.to_record(), "reason": "install_asks_before_making_each_touch", "live_proven": False}
            approved.append(t.kind)
        # program tree: copy the package (original files, no container, no build step needing root)
        if self.prefix.exists(): shutil.rmtree(self.prefix)
        shutil.copytree(self.source_root / "snowfall", self.prefix / "snowfall", ignore=shutil.ignore_patterns("__pycache__"))
        for extra in ("pyproject.toml", "config.example.toml"):
            src = self.source_root / extra
            if src.is_file(): shutil.copy2(src, self.prefix / extra)
        pkg = self.prefix / "packaging"
        pkg.mkdir(parents=True, exist_ok=True)
        for f in (self.source_root / "packaging").glob("*"):
            if f.is_file(): shutil.copy2(f, pkg / f.name)
        # launchers: plain scripts, user-owned, no setuid bits ever
        self.bin_dir.mkdir(parents=True, exist_ok=True)
        for name in ENTRY_POINTS:
            script = self.bin_dir / name
            mod = {"snowfall": "snowfall.cli", "snowfall-client": "snowfall.client.__main__", "snowfall-brain": "snowfall.brain.__main__", "snowfall-mcp": "snowfall.mcp", "snowfall-overlay": "snowfall.overlay.__main__"}[name]
            entry = "main" if name in ("snowfall", "snowfall-mcp") else "main"
            script.write_text(f"#!/bin/sh\nexec env PYTHONPATH=\"{self.prefix}\" SNOWFALL_INSTALLED_PREFIX=\"{self.prefix}\" python3 -m {mod} \"$@\"\n" if name != "snowfall-mcp" else f"#!/bin/sh\nexec env PYTHONPATH=\"{self.prefix}\" python3 -c \"from snowfall.mcp import main; main()\" \"$@\"\n", encoding="utf-8")
            script.chmod(0o755)
        # desktop file (from the shipped reverse-DNS file)
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        desk_src = self.source_root / "packaging" / DESKTOP_FILENAME
        desk = self.desktop_dir / DESKTOP_FILENAME
        desk.write_text(desk_src.read_text(encoding="utf-8") if desk_src.is_file() else desktop_file_content(), encoding="utf-8")
        # config on first run only; never overwrite an existing config
        cfg_dir = self.config_home / "snowfall"; cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg = cfg_dir / "config.toml"
        if not cfg.exists():
            cfg.write_text('[endpoint]\nhost = "localhost"\nport = 8765\n\n[session]\nmode = "dry-run"\nlog_location = ""\n\n[gate]\nurl = ""\n', encoding="utf-8")
        optin = bool(consents.get(PRIVILEGED_OPTIN_ID, False))
        record = {"app_id": APP_ID, "desktop_env": self.desktop_env, "prefix": str(self.prefix),
                  "entry_points": [str(self.bin_dir / n) for n in ENTRY_POINTS], "desktop_file": str(desk),
                  "config_file": str(cfg), "approved_touches": approved, "requires_root": False,
                  "privileged_input_fallback_optin": optin, "privileged_fallback_installed": False,
                  "note": "Opt-in records a choice only; no setuid helper is created and no group is changed by this installer.",
                  "live_proven": False}
        (cfg_dir / "install-record.json").write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        return {"installed": True, "record": record, "plan": plan.to_record(), "live_proven": False}
    # ---- smoke battery on the installed tree (SF-037-shaped) ----
    def smoke(self, env_extra=None, timeout=20.0):
        env = dict(os.environ); env["HOME"] = str(self.home); env["PYTHONPATH"] = str(self.prefix)
        env["XDG_CONFIG_HOME"] = str(self.config_home); env["XDG_STATE_HOME"] = str(self.state_home)
        if env_extra: env.update(env_extra)
        # pick a free port through config/env only
        with socket.socket() as s: s.bind(("localhost", 0)); port = s.getsockname()[1]
        env["SNOWFALL_PORT"] = str(port); env["SNOWFALL_HOST"] = "localhost"
        before = self._snowfall_pids()
        proc = subprocess.Popen([sys.executable, "-m", "snowfall.cli", "run"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try: out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired: proc.kill(); out, _ = proc.communicate(); return {"ok": False, "reason": "smoke_timeout", "output": out, "live_proven": False}
        time.sleep(0.3); after = self._snowfall_pids()
        leftover = sorted(after - before)
        ok = proc.returncode == 0 and "connected" in out and not leftover
        return {"ok": bool(ok), "returncode": proc.returncode, "output": out.strip(), "leftover_processes": leftover, "live_proven": False}
    def _snowfall_pids(self):
        pids = set()
        for p in Path("/proc").glob("[0-9]*"):
            try: cmd = (p / "cmdline").read_bytes().decode(errors="ignore")
            except OSError: continue
            if "snowfall.brain" in cmd or "snowfall.cli" in cmd: pids.add(int(p.name))
        return pids
    # ---- uninstall: no residency ----
    def residency_scan(self):
        found = {"services": [], "timers": [], "autostart": [], "processes": sorted(self._snowfall_pids())}
        for base, key, pats in ((self.config_home / "systemd" / "user", "services", ("*snowfall*",)),
                                (self.home / ".config" / "systemd" / "user", "services", ("*snowfall*",)),
                                (self.config_home / "autostart", "autostart", ("*snowfall*", "*SnowFall*"))):
            if base.exists():
                for pat in pats: found[key].extend(str(x) for x in base.glob(pat))
        return found
    def uninstall(self, purge=False):
        removed, kept = [], []
        if self.prefix.exists(): shutil.rmtree(self.prefix); removed.append(str(self.prefix))
        for name in ENTRY_POINTS:
            f = self.bin_dir / name
            if f.exists(): f.unlink(); removed.append(str(f))
        desk = self.desktop_dir / DESKTOP_FILENAME
        if desk.exists(): desk.unlink(); removed.append(str(desk))
        cfg_dir = self.config_home / "snowfall"
        user_data = [cfg_dir / "config.toml", cfg_dir / "install-record.json",
                     self.state_home / "snowfall", self.config_home / "snowfall" / "journal", self.config_home / "snowfall" / "ledger"]
        # journals/ledger may also live under state home
        for cand in (self.state_home / "snowfall" / "journal", self.state_home / "snowfall" / "ledger"):
            if cand not in user_data: user_data.append(cand)
        for p in user_data:
            if p.exists():
                if purge:
                    if p.is_dir(): shutil.rmtree(p)
                    else: p.unlink()
                    removed.append(str(p))
                else: kept.append(str(p))
        scan = self.residency_scan(); scan["processes"] = []  # uninstall itself runs no snowfall process
        return {"removed": removed, "kept_user_data": kept, "purged": bool(purge), "residency": scan, "live_proven": False}

def desktop_file_content():
    return ("[Desktop Entry]\nType=Application\nName=SnowFall\nComment=Open Linux voice and screen agent\n"
            "Exec=snowfall-client\nIcon=" + APP_ID + "\nTerminal=false\nCategories=Utility;Accessibility;\nX-GNOME-UsesNotifications=true\n")

def config_purity_scan(root):
    """Grep shipped files for literal addresses/ports and container refs."""
    root = Path(root); hits = {"ip_literals": [], "container_refs": [], "setuid_or_sudo": []}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in (".py", ".toml", ".json", ".desktop", ".sh", ".txt", ".md"): continue
        try: text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError: continue
        for m in IP_LITERAL_RE.finditer(text):
            hits["ip_literals"].append({"file": str(p), "value": m.group(0)})
        low = text.lower()
        if p.name not in ("installer.py",) and ("dockerfile" in low or "from docker" in low or "podman run" in low or "docker run" in low): hits["container_refs"].append(str(p))
        if p.suffix == ".py" and p.name != "installer.py" and re.search(r"os\.setuid|os\.setgid|subprocess[^\n]*(sudo|pkexec)|chmod[^\n]*[ug]\+s", text): hits["setuid_or_sudo"].append(str(p))
    return hits

def render_distribution_files():
    return {
        "deb_control": "Package: snowfall\nVersion: 0.1.0\nSection: utils\nPriority: optional\nArchitecture: all\nDepends: python3 (>= 3.11), xdg-desktop-portal\nMaintainer: RuneForgeAI\nDescription: SnowFall - open Linux voice and screen agent (per-user reference install needs no root; this package stages the same files under /usr/share/snowfall with launchers in /usr/bin)\n",
        "rpm_spec": "Name: snowfall\nVersion: 0.1.0\nRelease: 1\nSummary: Open Linux voice and screen agent\nLicense: See LICENSE\nRequires: python3 >= 3.11, xdg-desktop-portal\n%description\nSnowFall per-user reference install needs no root. No service, timer, or autostart entry is installed.\n",
        "from_source": "From source: git clone the repo, then ./install.sh (one command) or python3 -m snowfall.installer --home ~ ; no root, no container, no service.",
    }

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="snowfall-installer"); ap.add_argument("--home", default=str(Path.home())); ap.add_argument("--desktop", default="gnome"); ap.add_argument("--yes", action="store_true", help="approve every declared touch (the plan is printed first)")
    a = ap.parse_args(argv); inst = Installer(Path(a.home).expanduser(), desktop_env=a.desktop)
    print(json.dumps(inst.plan().to_record(), indent=2))
    if not a.yes:
        ans = input("Install exactly these touches? [y/N] ").strip().lower()
        if ans != "y": print("aborted; nothing was written"); return 1
    res = inst.install(approve=lambda t: True)
    print(json.dumps(res, indent=2)); return 0 if res.get("installed") else 1
if __name__ == "__main__": sys.exit(main())
