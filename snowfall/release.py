"""v1 release preparation (SF-049) - the final roadmap slice.

Assembles the v1 release from the shipped tree: the built packages'
source (SF-044 installer tree), the documentation set (SF-045/SF-046),
the benchmark baselines and gate (SF-048), and a clean-room statement
backed by a mechanical check (CLEANROOM.md is the prose; this module
is the proof). Outward steps are PREPARED, never performed: no tag is
pushed, nothing is uploaded, no announcement is made - those wait for
Volmarr's explicit word, per the standing pause-lines.

The pre-gate queue from the round-34 release classification (C-172)
landed inside this same slice: the SF-002 fix wave (six core.py defects,
canonical setting-driven state machine) and the conformance corpus
banking (tests/conformance/, grading the shipped modules). The final
gate below therefore runs against a tree where the BLOCKING reds'
falsifiers are present; the NAMED-MISS reds (C-009 live game proof,
C-093 per-compositor matrix) stay named in the report - a named miss
is never laundered into a pass.
"""
from __future__ import annotations
import hashlib, json, os, subprocess, sys
from pathlib import Path

RELEASE_VERSION = "1.0.0"
RELEASE_TAG = "v1.0.0"

_ROOT_FILES = ("pyproject.toml", "Makefile", "build.sh", "install.sh", "config.example.toml",
               "LICENSE", "CLEANROOM.md", "README.md", "PROJECT_MEMORY_MAP.md")
_ROOT_DIRS = ("snowfall", "packaging", "docs", "assets", "tests")
_FORBIDDEN_SUFFIXES = (".pyc", ".jsonl", ".key", ".pem", ".log", ".sqlite", ".db")
_FORBIDDEN_PARTS = ("__pycache__", ".git")
_FORBIDDEN_NAMES = ("install-record.json",)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_forbidden(rel: str) -> bool:
    parts = Path(rel).parts
    if any(p in _FORBIDDEN_PARTS for p in parts):
        return True
    if rel.endswith(_FORBIDDEN_SUFFIXES):
        return True
    if Path(rel).name in _FORBIDDEN_NAMES:
        return True
    low = rel.lower()
    return "journal" in low and not low.startswith("docs/") or low.endswith(".frame") or "/frames/" in low


def _candidates(source_root: Path):
    out = []
    for name in _ROOT_FILES:
        p = source_root / name
        if p.is_file():
            out.append(name)
    for name in _ROOT_DIRS:
        d = source_root / name
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file():
                    out.append(str(p.relative_to(source_root)))
    for p in sorted(source_root.glob("*.png")):
        out.append(p.name)
    return [r for r in out if not _is_forbidden(r)]


def build_bundle(source_root, out_dir) -> dict:
    """Copy the allowlisted release tree and write its manifest.
    Everything in the manifest is present; nothing outside the manifest
    (no journals, keys, frames, or user data) is inside the bundle."""
    source_root = Path(source_root); out_dir = Path(out_dir)
    if out_dir.exists():
        import shutil; shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    files = []
    for rel in _candidates(source_root):
        dst = out_dir / rel; dst.parent.mkdir(parents=True, exist_ok=True)
        data = (source_root / rel).read_bytes(); dst.write_bytes(data)
        files.append({"path": rel, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
    manifest = {"product": "SnowFall", "version": RELEASE_VERSION, "tag": RELEASE_TAG,
                "file_count": len(files), "files": files}
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    (out_dir / "VERSION").write_text(RELEASE_TAG + "\n", encoding="utf-8")
    return {"bundle": str(out_dir), "version": RELEASE_VERSION, "tag": RELEASE_TAG,
            "file_count": len(files), "manifest": manifest}


def verify_bundle(bundle_dir) -> dict:
    """Contents test: the bundle is inventoried against its manifest -
    every manifest entry present with a matching hash, and nothing
    outside the manifest inside the bundle."""
    bundle_dir = Path(bundle_dir)
    manifest = json.loads((bundle_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    listed = {f["path"]: f for f in manifest["files"]}
    present = {}
    for p in sorted(bundle_dir.rglob("*")):
        if p.is_file():
            present[str(p.relative_to(bundle_dir))] = p
    extra = sorted(set(present) - set(listed) - {"MANIFEST.json", "VERSION"})
    missing, mismatched, forbidden = [], [], []
    for rel, f in listed.items():
        if rel not in present:
            missing.append(rel); continue
        if _sha(present[rel]) != f["sha256"]:
            mismatched.append(rel)
        if _is_forbidden(rel):
            forbidden.append(rel)
    return {"ok": not (extra or missing or mismatched or forbidden),
            "file_count": len(listed), "extra": extra, "missing": missing,
            "mismatched": mismatched, "forbidden": forbidden}


def cleanroom_check(source_root, study_root=None) -> dict:
    """Clean-room test: no shipped file is a copy of any studied-system
    file (hash equality over the whole study tree), no long line from a
    studied text file appears in a shipped source file, and the study
    clone is never referenced by any build path file."""
    source_root = Path(source_root)
    if study_root is None:
        env = os.environ.get("SNOWFALL_STUDY_ROOT", "")
        study_root = Path(env) if env else Path.home() / "src" / "freefall-study"
    study_root = Path(study_root)
    build_refs = []
    for name in ("build.sh", "Makefile", "pyproject.toml", "install.sh"):
        p = source_root / name
        if p.is_file() and ("freefall-study" in p.read_text(encoding="utf-8", errors="ignore")
                            or "freefall_study" in p.read_text(encoding="utf-8", errors="ignore")):
            build_refs.append(name)
    if not study_root.is_dir():
        return {"ok": not build_refs, "study_present": False, "copied_files": [],
                "copied_lines": [], "build_path_refs": build_refs,
                "note": "study clone absent on this machine; hash/line checks vacuous, build-path check real"}
    study_hashes = {}
    long_lines = set()
    for p in study_root.rglob("*"):
        if p.is_file() and ".git" not in p.parts:
            if p.stat().st_size < 16:
                continue  # trivial files (empty __init__.py etc.) carry no copied work
            try:
                study_hashes.setdefault(_sha(p), str(p.relative_to(study_root)))
            except OSError:
                continue
            if p.suffix in (".py", ".md", ".txt", ".swift", ".json", ".toml"):
                try:
                    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                        line = line.strip()
                        if len(line) >= 120:
                            long_lines.add(line)
                except OSError:
                    pass
    copied_files, copied_lines = [], []
    for rel in _candidates(source_root):
        p = source_root / rel
        if p.stat().st_size >= 16 and _sha(p) in study_hashes:
            copied_files.append(rel)
        if p.suffix == ".py":
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip() in long_lines:
                    copied_lines.append(rel); break
    return {"ok": not (copied_files or copied_lines or build_refs), "study_present": True,
            "study_files_hashed": len(study_hashes), "copied_files": copied_files,
            "copied_lines": copied_lines, "build_path_refs": build_refs}


_LEG_SCRIPT = r'''
import json, sys
legs = {}
# voice leg: push-to-talk over the shipped fixture source + shipped transcriber
try:
    from snowfall.client.audio import EnergyTranscriber, PushToTalk, WavFixtureSource, make_speech_like_wav
    ptt = PushToTalk(WavFixtureSource(make_speech_like_wav(seconds=0.6)), transcriber=EnergyTranscriber(), chunk_ms=200)
    assert ptt.press(); ptt.pump_all(); final = ptt.release()
    legs["voice"] = {"ok": bool(final and final.get("final") and final.get("chunks", 0) >= 1), "chunks": final.get("chunks", 0) if final else 0}
except Exception as exc:
    legs["voice"] = {"ok": False, "error": repr(exc)}
# background leg: semantic tier against the shipped fixture a11y app
try:
    from snowfall.client.background import BackgroundSession, FixtureA11yApp, TargetBinding, UserSeat
    elements = {"field": {"role": "text field", "actions": (), "editable": True},
                "save": {"role": "button", "actions": ("activate",), "editable": False}}
    app = FixtureA11yApp(elements=elements)
    s = BackgroundSession(TargetBinding(app.app_id, app.window_id, app.pid), app, seat=UserSeat(pointer=(500, 400), focused="other"))
    r = s.run_step({"name": "type-title", "element": "field", "action": "set_text", "arg": "release smoke"})
    legs["background"] = {"ok": bool(r.get("ok")), "route": r.get("route", "")}
except Exception as exc:
    legs["background"] = {"ok": False, "error": repr(exc)}
# drive leg: one seat step through the shipped actuator stack
try:
    from snowfall.config import Config
    from snowfall.protocol.core import Journal, State, StateMachine
    from snowfall.brain.interrupt import InterruptController
    from snowfall.brain.modes import issue_token
    from snowfall.client.background import DriveSession, UserSeat
    from snowfall.client.injection import DisplayInfo, FixtureApplication, FixtureBackend, PortalRemoteDesktopTransport, SeatActuator
    journal = Journal(); machine = StateMachine(journal); machine.walk_to_ready(); machine.transition(State.LIVE, "smoke")
    ctl = InterruptController(config=Config(), machine=machine, journal=journal)
    app = FixtureApplication(elements={("main", "field"): (10, 10, 300, 60), ("main", "button"): (10, 100, 200, 160)})
    act = SeatActuator(PortalRemoteDesktopTransport(FixtureBackend(app)), issue_token("sess-r", "drive"),
                       controller=ctl, displays=[DisplayInfo("main", 0, 0, 800, 600, 1.0)], journal=journal)
    d = DriveSession(act, app, UserSeat(pointer=(500, 400), focused="editor"), controller=ctl)
    r = d.run_step({"name": "click-field", "actions": [{"verb": "click", "x": 50, "y": 30}]})
    legs["drive"] = {"ok": bool(r.get("ok") or r.get("executed")), "result": {k: r.get(k) for k in ("ok", "executed", "paused")}}
except Exception as exc:
    legs["drive"] = {"ok": False, "error": repr(exc)}
# stop leg: the shipped stop battery, small n, budgets are the shipped budgets
try:
    from snowfall.client.stop_battery import latency_battery
    rep = latency_battery()
    legs["stop"] = {"ok": bool(rep.get("all_within_budgets")), "triggers": len(rep.get("reports", []))}
except Exception as exc:
    legs["stop"] = {"ok": False, "error": repr(exc)}
print(json.dumps(legs))
'''


def final_smoke(bundle_dir, home_dir, gate_out=None) -> dict:
    """Final smoke test: the exact release bundle, installed fresh,
    passes the install battery (SF-044 smoke, SF-037-shaped), one voice
    task, one Background task, one Drive task, and the stop battery -
    the whole product, as shipped, in one run. Headless fixture proof;
    live_proven is False and stays printed."""
    from snowfall.installer import Installer
    bundle_dir = Path(bundle_dir); home_dir = Path(home_dir)
    installer = Installer(home_dir, source_root=bundle_dir)
    installed = installer.install(approve=lambda t: True, portal_backend_available=True)
    if not installed.get("installed"):
        return {"ok": False, "stage": "install", "install": installed, "live_proven": False}
    smoke = installer.smoke()
    env = dict(os.environ); env["PYTHONPATH"] = str(installer.prefix)
    proc = subprocess.run([sys.executable, "-c", _LEG_SCRIPT], capture_output=True, text=True,
                          env=env, cwd=str(home_dir), timeout=300)
    try:
        legs = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        legs = {"voice": {"ok": False, "error": "leg script failed"}, "background": {"ok": False},
                "drive": {"ok": False}, "stop": {"ok": False}, "stderr": proc.stderr[-500:]}
    gate = None
    if gate_out is not None:
        from snowfall.release_gate import run_release_gate
        gate = run_release_gate(gate_out)
    ok = bool(smoke.get("ok")) and all(legs.get(k, {}).get("ok") for k in ("voice", "background", "drive", "stop"))
    if gate is not None:
        ok = ok and bool(gate.get("may_ship"))
    return {"ok": ok, "install": {"installed": True}, "installer_smoke": smoke,
            "legs": legs, "release_gate": ({"verdict": gate.get("verdict"), "may_ship": gate.get("may_ship")} if gate else None),
            "live_proven": False}


def prepare_release(source_root, out_dir, smoke_home, gate_out=None) -> dict:
    """The whole SF-049 assembly in one call. Outward steps are listed
    as prepared-not-performed; the tag is named, never pushed here."""
    source_root = Path(source_root); out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir = out_dir / "bundle"
    built = build_bundle(source_root, bundle_dir)
    contents = verify_bundle(bundle_dir)
    cleanroom = cleanroom_check(source_root)
    smoke = final_smoke(bundle_dir, smoke_home, gate_out=gate_out or (out_dir / "gate"))
    report = {"product": "SnowFall", "version": RELEASE_VERSION, "tag": RELEASE_TAG,
              "tag_prepared_not_pushed": True, "outward_steps_performed": [],
              "bundle": {"file_count": built["file_count"]}, "contents_test": contents,
              "cleanroom_test": cleanroom, "final_smoke": smoke,
              "named_misses": ["C-009 live Steam game proof (Volmarr's call, Ruling 2)",
                               "C-093 per-compositor matrix cells not all green"],
              "live_proven": False,
              "ok": bool(contents["ok"] and cleanroom["ok"] and smoke["ok"])}
    (out_dir / "release-report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str), encoding="utf-8")
    lines = [f"# SnowFall {RELEASE_TAG} — release preparation report", "",
             f"- Bundle: {built['file_count']} files, manifest-verified: {contents['ok']}",
             f"- Clean-room check: {cleanroom['ok']} (study present: {cleanroom['study_present']})",
             f"- Final smoke (installed fresh): {smoke['ok']} — live_proven False (headless fixture proof)",
             f"- Release gate: {smoke.get('release_gate')}",
             "- Tag: prepared, NOT pushed. Announcements/uploads: prepared, NOT performed — Volmarr's word first.",
             "", "## Named misses (never laundered into passes)", ""]
    lines += [f"- {m}" for m in report["named_misses"]]
    (out_dir / "release-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="snowfall.release")
    ap.add_argument("--source", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--out", required=True)
    ap.add_argument("--smoke-home", required=True)
    a = ap.parse_args(argv)
    report = prepare_release(a.source, a.out, a.smoke_home)
    print(json.dumps({"ok": report["ok"], "version": report["version"], "tag": report["tag"],
                      "files": report["bundle"]["file_count"]}, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
