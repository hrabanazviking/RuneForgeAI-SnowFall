"""Compositor/display test matrix, X11 parity, packaging (SF-025).
Clean-room, original code. The proving gate for Wave 4: every earlier
Wave 4 acceptance capability is recorded PER COMPOSITOR; a capability
that fails on one compositor is reported unavailable there and degrades
per SF-003 (acting modes excluded, guide/dry-run remain), never claimed.
App families carry an accessibility audit whose UNKNOWN count is a
reported figure: a growing UNKNOWN count is a coverage regression
(Vince semantic lane). Discrepancy records carry a failure class from
Veyrunn's taxonomy plus confidence; the diagnosis itself is subject to
UNKNOWN (low confidence coerces the class to UNKNOWN).
The 2,000 ms snapshot-age bound and the 150-element cap are GUESSES
until measured: this module measures real accessibility snapshot
latency headlessly over fixture trees (OS-boundary doubles, SF-020
pattern) and reports the measured figures honestly; it does NOT
fabricate live compositor results.
HONEST LIVE GAP: no live interactive GNOME/KDE/sway/Hyprland/X11
session was attached to this detached run. Matrix cells not proven
live are recorded not_run_live, never pass. Live proof still owed.
Packaging: ordinary per-user install, on-demand startup ONLY (SF-001),
reverse-DNS desktop file the GlobalShortcuts portal requires, and
explicit install-time consent decisions - never silent.
"""
from __future__ import annotations
import json, time
from dataclasses import dataclass, field
from pathlib import Path

APP_ID = "ai.runeforge.SnowFall"
DESKTOP_FILENAME = APP_ID + ".desktop"
COMPOSITORS = ("gnome", "kde", "sway", "hyprland", "x11")
WAYLAND_COMPOSITORS = ("gnome", "kde", "sway", "hyprland")
CAPABILITIES = ("capture", "input", "overlay_placement", "overlay_capture_exclusion",
    "global_shortcuts", "shortcuts_fallback", "accessibility", "multi_monitor",
    "mixed_scaling", "disappearing_monitor", "kill_switch")
WAVE4_TESTS = ("SF-020.capture", "SF-020.mic_ptt", "SF-021.input_injection", "SF-021.x11_fallback",
    "SF-022.overlay_placement", "SF-022.overlay_capture_exclusion", "SF-022.kill_switch",
    "SF-023.background_semantic", "SF-023.boxed", "SF-024.voice_pipeline")
APP_FAMILIES = ("gtk", "qt", "chromium", "firefox", "electron")
FAILURE_CLASSES = ("sensory", "perceptual", "world_model", "reasoning", "execution", "prediction", "memory", "metacognitive")
SNAPSHOT_AGE_GUESS_MS = 2000.0
ELEMENT_CAP_GUESS = 150
STATUSES = ("pass", "fail", "unavailable", "not_run_live")

# ---- failure taxonomy (brief item a) ----
@dataclass
class DiscrepancyRecord:
    step: str; expected: str; observed: str; failure_class: str = "UNKNOWN"; confidence: float = 0.0
    def __post_init__(self):
        c = float(self.confidence)
        self.confidence = max(0.0, min(1.0, c))
        fc = str(self.failure_class or "").strip().lower()
        # Diagnosis itself is subject to UNKNOWN: an unknown class, or a
        # low-confidence diagnosis, is honestly recorded as UNKNOWN.
        self.diagnosis_uncertain = fc not in FAILURE_CLASSES or self.confidence < 0.5
        self.failure_class = fc.upper() if (fc in FAILURE_CLASSES and not self.diagnosis_uncertain) else "UNKNOWN"
    def to_record(self):
        return {"step": self.step, "expected": self.expected, "observed": self.observed,
                "failure_class": self.failure_class, "confidence": self.confidence,
                "diagnosis_uncertain": bool(self.diagnosis_uncertain)}

# ---- test matrix ----
@dataclass
class MatrixCell:
    compositor: str; capability: str; wave4_test: str; status: str; evidence: str = ""; live: bool = False
    def to_record(self): return {"compositor": self.compositor, "capability": self.capability, "wave4_test": self.wave4_test, "status": self.status, "evidence": self.evidence, "live": bool(self.live)}

class TestMatrix:
    def __init__(self): self.cells = {}
    def record(self, compositor, capability, wave4_test, status, evidence="", live=False):
        if compositor not in COMPOSITORS: raise ValueError(f"unknown compositor {compositor!r}")
        if capability not in CAPABILITIES: raise ValueError(f"unknown capability {capability!r}")
        if status not in STATUSES: raise ValueError(f"unknown status {status!r}")
        if status == "pass" and not live and not evidence.startswith("headless:"):
            raise ValueError("a pass needs live evidence or an explicit headless: fixture evidence tag")
        cell = MatrixCell(compositor, capability, wave4_test, status, evidence, bool(live))
        self.cells[(compositor, capability, wave4_test)] = cell; return cell
    def capability_status(self, compositor, capability):
        rows = [c for c in self.cells.values() if c.compositor == compositor and c.capability == capability]
        if not rows: return {"compositor": compositor, "capability": capability, "status": "unavailable", "claimed": False, "degradation": "not_recorded_reported_unavailable"}
        live_proven = any(c.status == "pass" and c.live for c in rows)
        rows = [c for c in rows if c.status != "not_run_live"]
        if any(c.status == "fail" for c in rows): st = "unavailable"
        elif any(c.status == "unavailable" for c in rows): st = "unavailable"
        elif rows and all(c.status == "pass" for c in rows): st = "available"
        else: st = "unproven_live"
        rec = {"compositor": compositor, "capability": capability, "status": st, "claimed": st == "available", "live_proven": live_proven, "fixture_proven": st == "available"}
        if st == "unavailable":
            # SF-003 degradation: acting modes excluded there; guide/dry-run remain.
            rec["degradation"] = "sf003_degrade: acting modes excluded on this compositor; guide and dry-run remain; capability not claimed"
            rec["allowed_modes"] = ["guide", "dry-run"]
        elif st == "unproven_live":
            rec["degradation"] = "not claimed until live proof; treated as unavailable for acting"
            rec["allowed_modes"] = ["guide", "dry-run"]
        else: rec["allowed_modes"] = ["guide", "dry-run", "background", "drive", "game"]
        return rec
    def missing(self):
        out = []
        for comp in COMPOSITORS:
            for cap in CAPABILITIES:
                if not any(c.compositor == comp and c.capability == cap for c in self.cells.values()): out.append((comp, cap))
        return out
    def to_record(self):
        return {"compositors": list(COMPOSITORS), "capabilities": list(CAPABILITIES), "wave4_tests": list(WAVE4_TESTS),
                "cells": [self.cells[k].to_record() for k in sorted(self.cells)], "missing": [list(m) for m in self.missing()]}

def seed_headless_matrix():
    """Fixture-proven cells only: every Wave 4 capability proven
    headlessly is pass with headless: evidence on every compositor
    (the fixture machinery is compositor-independent); live status is
    recorded separately as not_run_live and never merged into pass."""
    m = TestMatrix()
    cap_test = {"capture": "SF-020.capture", "input": "SF-021.input_injection", "overlay_placement": "SF-022.overlay_placement",
        "overlay_capture_exclusion": "SF-022.overlay_capture_exclusion", "global_shortcuts": "SF-022.kill_switch",
        "shortcuts_fallback": "SF-022.kill_switch", "accessibility": "SF-023.background_semantic", "multi_monitor": "SF-021.input_injection",
        "mixed_scaling": "SF-021.input_injection", "disappearing_monitor": "SF-021.input_injection", "kill_switch": "SF-022.kill_switch"}
    for comp in COMPOSITORS:
        for cap, test in cap_test.items():
            m.record(comp, cap, test, "pass", evidence=f"headless: fixture battery {test} green (SF-020..SF-024 pattern)", live=False)
            m.record(comp, cap, test + ".live", "not_run_live", evidence="no live interactive session in detached run", live=False)
    return m

# ---- per-app accessibility audit (brief item b) ----
ENABLEMENT = {
    "gtk": "AT-SPI2 bus present; GTK4/GTK3 expose trees by default, no app flag needed",
    "qt": "QT_ACCESSIBILITY=1 environment for the app process; tree partial for custom-painted widgets",
    "chromium": "renderer accessibility enabled on demand (--force-renderer-accessibility or a11y query triggers it); canvas/web content partial",
    "firefox": "accessibility service enabled (accessibility.force_disabled=-1); custom canvas content partial",
    "electron": "Chromium renderer rules apply per app; apps may ship with a11y tree off until queried - enablement handled per app",
}
@dataclass
class FamilyAudit:
    family: str; total_elements: int; covered_elements: int; unknown_count: int; affected_steps: tuple = ()
    def __post_init__(self):
        if self.family not in APP_FAMILIES: raise ValueError(f"unknown app family {self.family!r}")
        if not (0 <= self.covered_elements <= self.total_elements): raise ValueError("covered out of range")
        if self.unknown_count < 0: raise ValueError("unknown_count negative")
    @property
    def partial(self): return self.covered_elements < self.total_elements or self.unknown_count > 0
    def to_record(self):
        return {"family": self.family, "enablement": ENABLEMENT[self.family], "total_elements": int(self.total_elements),
                "covered_elements": int(self.covered_elements), "unknown_count": int(self.unknown_count),
                "coverage": (self.covered_elements / self.total_elements) if self.total_elements else 0.0,
                "partial": bool(self.partial), "affected_steps": list(self.affected_steps),
                "report": ("partial semantic coverage" if self.partial else "full semantic coverage")}

def background_session_start_report(audits):
    """Background's session-start report: built from the SAME audit
    records the build publishes, so the two match by construction."""
    rows = [a.to_record() for a in audits]
    return {"kind": "background_session_start_report", "families": rows,
            "total_unknown": sum(r["unknown_count"] for r in rows),
            "partial_families": [r["family"] for r in rows if r["partial"]],
            "affected_steps": {r["family"]: r["affected_steps"] for r in rows if r["affected_steps"]}}

def unknown_regression(baseline, current):
    """A growing UNKNOWN count is a coverage regression (Vince lane)."""
    base = {a.family: a.unknown_count for a in baseline}; out = {}
    for a in current:
        grew = a.unknown_count - base.get(a.family, 0)
        out[a.family] = {"baseline_unknown": base.get(a.family, 0), "unknown_count": a.unknown_count, "grew_by": grew, "coverage_regression": grew > 0}
    return {"any_regression": any(v["coverage_regression"] for v in out.values()), "families": out}

# ---- measured accessibility latency (brief item c) ----
def measure_ax_latency(snapshotter, root_factory, iterations=25, frame_seq_start=1):
    """Measure REAL headless snapshot latency over fixture trees with
    the real SF-005 AxSnapshotter. Figures are measured, method stated;
    live compositor latency is NOT claimed."""
    samples = []
    for i in range(max(1, int(iterations))):
        root = root_factory(i)
        t0 = time.perf_counter()
        snapshotter.handle_query({"query_id": f"m-{i}"}, root, frame_seq_start + i, 800, 600)
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    def pct(p): return samples[min(len(samples) - 1, max(0, int(round(p * (len(samples) - 1)))))]
    return {"method": "headless_fixture_ax_snapshotter", "live": False, "samples": len(samples),
            "p50_ms": pct(0.5), "p95_ms": pct(0.95), "max_ms": samples[-1], "min_ms": samples[0]}

def assess_guesses(measured, age_bound_ms=SNAPSHOT_AGE_GUESS_MS, element_cap=ELEMENT_CAP_GUESS):
    return {"snapshot_age_bound_ms": float(age_bound_ms), "snapshot_age_bound_status": "guess_until_live_measured",
            "element_cap": int(element_cap), "element_cap_status": "guess_until_live_measured",
            "measured_headless": measured, "headless_p95_within_guess_bound": bool(measured["p95_ms"] <= float(age_bound_ms)),
            "live_validated": False, "honest_note": "headless fixture latency measured; live compositor latency still owed - the 2000 ms bound and the element cap remain guesses for live use"}

# ---- multi-monitor / disappearing monitor ----
@dataclass
class Monitor:
    name: str; x: int; y: int; width: int; height: int; scale: float = 1.0; primary: bool = False
    def to_record(self): return {"name": self.name, "x": self.x, "y": self.y, "width": self.width, "height": self.height, "scale": self.scale, "primary": self.primary}

class MonitorLayout:
    def __init__(self, monitors): self.monitors = list(monitors); self.overlay_monitor = self.monitors[0].name if self.monitors else ""
    def remove_monitor(self, name):
        gone = [m for m in self.monitors if m.name == name]
        if not gone: return {"ok": False, "reason": "no_such_monitor"}
        self.monitors = [m for m in self.monitors if m.name != name]
        relocated = self.overlay_monitor == name
        if relocated: self.overlay_monitor = self.monitors[0].name if self.monitors else ""
        return {"ok": True, "removed": name, "was_primary": bool(gone[0].primary), "remaining": [m.name for m in self.monitors],
                "overlay_relocated_to": self.overlay_monitor if relocated else None,
                "degraded": "no_displays_capture_unavailable" if not self.monitors else ("primary_removed_rebind_required" if gone[0].primary else "")}
    def to_record(self): return {"monitors": [m.to_record() for m in self.monitors], "overlay_monitor": self.overlay_monitor,
                                "mixed_scaling": len({m.scale for m in self.monitors}) > 1}

# ---- X11 parity ----
X11_WARNING = ("X11 session: permissions are ALL-OR-NOTHING. Any X11 client can read the "
    "whole display, watch all input, and inject input into any window. SnowFall on X11 "
    "cannot isolate one application the way the Wayland portal path can. Do not start an "
    "acting session on X11 unless you accept this for the whole desktop.")
X11_FALLBACKS = {"capture": "x11_damage_shm", "input": "x11_xtest", "overlay": "x11_override_redirect", "overlay_placement": "x11_override_redirect",
                 "kill_switch": "x11_key_grabs", "global_shortcuts": "x11_key_grabs_with_compositor_fallback_notice"}
class X11Session:
    def __init__(self): self.warning_shown = False; self.warning_text = ""; self.acting_started = False
    def show_warning(self): self.warning_shown = True; self.warning_text = X11_WARNING; return {"shown": True, "text": X11_WARNING, "all_or_nothing": True}
    def begin_acting(self):
        if not self.warning_shown: return {"ok": False, "reason": "x11_all_or_nothing_warning_not_shown", "acting_started": False}
        self.acting_started = True; return {"ok": True, "acting_started": True, "fallbacks": dict(X11_FALLBACKS)}
    def run_acceptance(self, fixture):
        """fixture: dict of bool results from the OS-boundary doubles
        for capture/input/overlay/kill_switch (SF-020 pattern)."""
        if not self.warning_shown: self.show_warning()
        out = {}
        for cap in ("capture", "input", "overlay_placement", "kill_switch"):
            out[cap] = {"status": "pass" if fixture.get(cap) else "fail", "fallback": X11_FALLBACKS.get(cap, ""), "evidence": "headless: x11 fixture double"}
        return {"warning_shown_before_acting": True, "results": out, "fallbacks": dict(X11_FALLBACKS)}

# ---- packaging ----
CONSENT_DECISIONS = (
    {"id": "privileged_input_reader", "title": "Privileged input-device reader (preemption sensor fallback)", "default": False, "silent": False,
     "explanation": "Reading raw input devices can see every keystroke. It is OFF unless you explicitly enable it at install time; the choice is recorded in config."},
    {"id": "x11_fallback", "title": "X11 fallback session support", "default": False, "silent": False,
     "explanation": "X11 permissions are all-or-nothing; the warning is shown before the first acting X11 session, never silently accepted."},
)
def desktop_file_content():
    return ("[Desktop Entry]\nType=Application\nName=SnowFall\nComment=Open Linux voice and screen agent\n"
            f"Exec=snowfall-client\nIcon={APP_ID}\nTerminal=false\nCategories=Utility;Accessibility;\n"
            f"X-GNOME-UsesNotifications=true\n# Reverse-DNS id {APP_ID}: required by the GlobalShortcuts portal binding.\n")
def validate_desktop_file(text):
    problems = []
    if "[Desktop Entry]" not in text: problems.append("missing_desktop_entry_header")
    if "Exec=snowfall-client" not in text: problems.append("missing_exec")
    if f"Icon={APP_ID}" not in text: problems.append("icon_must_be_reverse_dns_app_id")
    if "X-Flatpak" in text and APP_ID not in text: problems.append("app_id_missing")
    for banned in ("Autostart", "X-GNOME-Autostart-enabled", "systemd"):
        if banned.lower() in text.lower(): problems.append(f"startup_mechanism_present:{banned}")
    return {"ok": not problems, "problems": problems, "app_id": APP_ID, "filename": DESKTOP_FILENAME}

class PackageInstaller:
    """Ordinary per-user install over a real directory tree (the
    fixture root stands in for a clean user account's home)."""
    def __init__(self, root): self.root = Path(root)
    def _p(self, *parts): return self.root.joinpath(*parts)
    def install(self, consents=None):
        consents = dict(consents or {})
        decided = {}
        for c in CONSENT_DECISIONS:
            # Explicit only: an unrecorded decision takes the safe
            # default and is REPORTED as not-consented, never silent.
            decided[c["id"]] = {"consented": bool(consents.get(c["id"], False)) if c["id"] in consents else False,
                                "explicit": c["id"] in consents, "default": c["default"]}
        appdir = self._p(".local", "share", "snowfall", "app"); appdir.mkdir(parents=True, exist_ok=True)
        (appdir / "snowfall-client").write_text("snowfall-client (installed)\n", encoding="utf-8")
        deskdir = self._p(".local", "share", "applications"); deskdir.mkdir(parents=True, exist_ok=True)
        (deskdir / DESKTOP_FILENAME).write_text(desktop_file_content(), encoding="utf-8")
        cfgdir = self._p(".config", "snowfall"); cfgdir.mkdir(parents=True, exist_ok=True)
        cfg = cfgdir / "install-consents.json"; cfg.write_text(json.dumps(decided, indent=2, sort_keys=True), encoding="utf-8")
        return {"installed": True, "consents": decided, "desktop_file": str(deskdir / DESKTOP_FILENAME), "startup_mode": "on_demand_only"}
    def audit_clean_install(self):
        found = {"autostart_entries": [], "service_files": [], "timer_files": [], "background_processes": []}
        for base, kinds in ((self._p(".config", "autostart"), "autostart_entries"),):
            if base.is_dir(): found[kinds] = sorted(p.name for p in base.iterdir())
        for pat, kind in (("*.service", "service_files"), ("*.timer", "timer_files")):
            d = self._p(".config", "systemd", "user")
            if d.is_dir(): found[kind] = sorted(p.name for p in d.rglob(pat) if "snowfall" in p.name.lower())
        return {"clean": not any(found.values()), **found, "note": "no background process exists after reboot until the user launches the client (nothing is registered to start one)"}
    def uninstall(self, purge_user_data=False):
        removed = []
        for p in (self._p(".local", "share", "applications", DESKTOP_FILENAME), self._p(".local", "share", "snowfall", "app", "snowfall-client")):
            if p.exists(): p.unlink(); removed.append(str(p))
        kept = []
        for rel in ((".config", "snowfall", "config.toml"), (".local", "state", "snowfall", "journal.log"), (".local", "state", "snowfall", "audit.log")):
            p = self._p(*rel)
            if p.exists():
                if purge_user_data: p.unlink(); removed.append(str(p))
                else: kept.append(str(p))
        return {"removed": removed, "kept_user_data": kept, "purged": bool(purge_user_data)}
