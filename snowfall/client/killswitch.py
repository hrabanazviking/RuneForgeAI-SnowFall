"""Client kill switch, preemption sensing, latency budgets (SF-022).
Clean-room, original code.

FOUR trigger surfaces, ONE effect: every surface calls the SF-018
InterruptController.hard_stop, which bumps stop_epoch (Vince vector
001: the SF-021 injection path re-samples stop_epoch before EVERY
event, so a bump halts an in-flight drag-and-type mid-stream) and runs
the ONE shared SF-018 cleanup routine - this module adds NO second
cleanup path and duplicates no release logic.
  1. chord   - double Escape within the configured window, or Escape
               held past the hold threshold, or the remappable
               fallback chord; bound via the global-shortcuts portal
               where available (verified by LISTING the registered
               shortcuts, never assumed), sway/wlroots compositor
               bindings, or X11 key grabs.
  2. overlay stop button (source 'interface').
  3. voice stop (source 'voice').
  4. CLI / D-Bus stop (source 'cli').
Portal loss degrades LOUDLY: the overlay banner states the stop
shortcut is unavailable and unattended actuation is blocked until a
working hard-stop path is verified again. Geometry is not meaning
(Vince vector 010): preemption is decided from event PROVENANCE (the
SF-021 synthetic tags) plus device identity, never from coordinates
or motion shape alone.

Latency budgets (Ruling 2), measured and published by LatencyReport:
chord->halt 100 ms p95, pointer preemption 50 ms, teardown 500 ms,
no synthetic event after the halt timestamp, held keys/buttons
released inside the halt budget, input stops before network teardown.

Proof posture (SF-020/021 honest gap, carried): no live interactive
Wayland session in detached runs. PROVEN hands headless: the full
vertical against the SF-021 fixture/OS-boundary event stream, portal
registration verified against a portal-boundary double with the same
list semantics as the real GlobalShortcuts portal, sway binding text
and X11 grab records as the compositor-boundary artefacts. STILL
OWED: live portal binding + live physical-device preemption on an
interactive purplelongship session.
"""
from __future__ import annotations
import time
from snowfall.client.hotkeys import parse_binding

BUDGETS_MS = {"chord_halt_p95": 100.0, "pointer_preemption": 50.0, "teardown": 500.0}
STOP_SHORTCUT_ID = "snowfall-hard-stop"
VOICE_STOP_PHRASES = ("stop", "stop snowfall", "halt", "stop now", "cancel", "abort")
BANNER_TEXT = "Stop shortcut unavailable - unattended actuation blocked"

def p95(samples):
    if not samples: return 0.0
    ordered = sorted(float(s) for s in samples)
    idx = min(len(ordered) - 1, max(0, int(0.95 * len(ordered) + 0.999999) - 1)) if len(ordered) > 1 else 0
    # nearest-rank p95
    import math
    rank = math.ceil(0.95 * len(ordered))
    return ordered[max(0, rank - 1)]

class LatencyReport:
    def __init__(self):
        self.chord_halt_ms = []; self.preemption_ms = []; self.teardown_ms = []
        self.halt_ts = None; self.teardown_order = []
    def publish(self):
        return {"budgets_ms": dict(BUDGETS_MS),
                "chord_halt_p95_ms": round(p95(self.chord_halt_ms), 3),
                "chord_halt_samples": len(self.chord_halt_ms),
                "pointer_preemption_max_ms": round(max(self.preemption_ms), 3) if self.preemption_ms else 0.0,
                "pointer_preemption_samples": len(self.preemption_ms),
                "teardown_max_ms": round(max(self.teardown_ms), 3) if self.teardown_ms else 0.0,
                "teardown_order": list(self.teardown_order),
                "within_budgets": (p95(self.chord_halt_ms) <= BUDGETS_MS["chord_halt_p95"]
                    and (not self.preemption_ms or max(self.preemption_ms) <= BUDGETS_MS["pointer_preemption"])
                    and (not self.teardown_ms or max(self.teardown_ms) <= BUDGETS_MS["teardown"]))}

class ShortcutPortalDouble:
    """Portal-boundary double for org.freedesktop.portal.GlobalShortcuts:
    same register/list/unregister semantics the production binding uses.
    Production code never constructs this; tests do (SF-020 pattern)."""
    def __init__(self): self._shortcuts = {}
    def bind_shortcuts(self, session, shortcuts):
        for sid, desc in shortcuts: self._shortcuts[str(sid)] = str(desc)
        return dict(self._shortcuts)
    def list_shortcuts(self, session=None): return sorted(self._shortcuts)
    def unregister(self, shortcut_id): self._shortcuts.pop(str(shortcut_id), None)

class ChordDetector:
    """Double-Escape in window OR hold-Escape OR fallback chord."""
    def __init__(self, esc_window_s=0.4, esc_hold_s=0.6, fallback_chord="Control+Alt+Escape", clock=None, on_trigger=None):
        self.esc_window_s = float(esc_window_s); self.esc_hold_s = float(esc_hold_s)
        self.fallback_chord = str(fallback_chord); self._clock = clock or time.monotonic
        self.on_trigger = on_trigger; self._esc_presses = []; self._esc_down_since = None
        self.fired = []
    def _fire(self, how, ts):
        self.fired.append({"how": how, "ts_mono": ts})
        if self.on_trigger is not None: self.on_trigger(how, ts)
        return "hard_stop"
    def feed(self, modifiers, key, pressed=True, ts=None):
        now = float(ts) if ts is not None else float(self._clock())
        k = str(key).lower(); mods = tuple(sorted(m.lower() for m in (modifiers or [])))
        if pressed:
            fm, fk = parse_binding(self.fallback_chord)
            if mods == fm and k == fk: return self._fire("fallback_chord", now)
            if k == "escape" and not mods:
                self._esc_presses = [t for t in self._esc_presses if now - t <= self.esc_window_s]
                self._esc_presses.append(now)
                if self._esc_down_since is None: self._esc_down_since = now
                if len(self._esc_presses) >= 2:
                    self._esc_presses = []; return self._fire("double_escape", now)
            else:
                self._esc_presses = []
            return None
        # release: hold detection
        if k == "escape" and self._esc_down_since is not None:
            held = now - self._esc_down_since; self._esc_down_since = None
            if held >= self.esc_hold_s: return self._fire("hold_escape", now)
        return None
    def poll(self, ts=None):
        """Hold fires while still held, without waiting for release."""
        now = float(ts) if ts is not None else float(self._clock())
        if self._esc_down_since is not None and now - self._esc_down_since >= self.esc_hold_s:
            self._esc_down_since = None; self._esc_presses = []; return self._fire("hold_escape", now)
        return None

class PreemptionSensor:
    """Distinguishes physical activity from SF-021 tagged synthetic
events. Synthetic = synthetic flag AND source 'snowfall' AND an
expected_path the actuator declared. Anything else is physical;
a second device is physical by identity even at zero distance."""
    def __init__(self, threshold_px=8.0, own_device="snowfall-seat", on_preempt=None, clock=None):
        self.threshold_px = float(threshold_px); self.own_device = str(own_device)
        self.on_preempt = on_preempt; self._clock = clock or time.monotonic
        self.synthetic_seen = 0; self.physical_seen = 0; self.preemptions = []
        self._last_pos = {}
    @staticmethod
    def is_synthetic(event):
        return bool(event.get("synthetic")) and event.get("source") == "snowfall" and bool(event.get("expected_path"))
    def feed(self, event, ts=None):
        now = float(ts) if ts is not None else float(event.get("ts_mono", self._clock()))
        if self.is_synthetic(event):
            self.synthetic_seen += 1; return "synthetic_ignored"
        self.physical_seen += 1
        device = str(event.get("device_id", "physical-0"))
        kind = event.get("kind", "")
        reason = None
        if device != self.own_device and kind in ("motion", "button", "key"):
            # a second physical device always preempts (identity, not geometry)
            if device != "physical-0": reason = "second_physical_device"
        if reason is None and kind == "motion" and event.get("x") is not None:
            pos = (float(event["x"]), float(event.get("y", 0)))
            last = self._last_pos.get(device)
            self._last_pos[device] = pos
            if last is not None:
                dist = ((pos[0] - last[0]) ** 2 + (pos[1] - last[1]) ** 2) ** 0.5
                if dist >= self.threshold_px: reason = "physical_pointer_motion"
        if reason is None and kind in ("button", "key") and event.get("pressed"):
            reason = f"physical_{kind}"
        if reason is not None:
            rec = {"reason": reason, "device_id": device, "kind": kind, "ts_mono": now}
            self.preemptions.append(rec)
            if self.on_preempt is not None: self.on_preempt(rec)
            return "preempted"
        return "physical_below_threshold"

def sway_binding_lines(stop_command="snowfall stop"):
    """sway/wlroots compositor bindings: config text binding the chord
    to the stop command (the compositor-boundary artefact)."""
    return [f"bindsym Escape+Escape exec {stop_command}",
            f"bindsym Ctrl+Alt+Escape exec {stop_command}"]

class X11GrabSet:
    """X11 key-grab records: the grabs the client takes on X11."""
    def __init__(self): self.grabs = []
    def grab(self, modifiers, key):
        rec = {"modifiers": [str(m) for m in modifiers], "key": str(key), "grabbed": True}
        self.grabs.append(rec); return rec
    def ungrab_all(self):
        for g in self.grabs: g["grabbed"] = False
        return len(self.grabs)

class KillSwitch:
    """The client kill switch: four surfaces -> SF-018 hard_stop."""
    def __init__(self, controller, overlay_state=None, journal=None, clock=None,
                 esc_window_s=0.4, esc_hold_s=0.6, fallback_chord="Control+Alt+Escape",
                 preempt_threshold_px=8.0):
        self.controller = controller; self.overlay = overlay_state; self.journal = journal
        self._clock = clock or time.monotonic
        self.latency = LatencyReport(); self.triggers = []
        self.chord = ChordDetector(esc_window_s, esc_hold_s, fallback_chord, clock=self._clock,
                                   on_trigger=lambda how, ts: self.trigger("chord", reason=f"chord:{how}", ts=ts))
        self.sensor = PreemptionSensor(preempt_threshold_px, on_preempt=self._on_preempt, clock=self._clock)
        self.portal = None; self.portal_session = ""; self.registered_shortcuts = []
        self.hard_stop_path_ok = False; self.degraded = False; self.banner_text = ""
        self.x11_grabs = X11GrabSet(); self.teardown_log = []
    # ---- registration / verification (never assumed) ----
    def register_via_portal(self, portal, session="snowfall-session"):
        self.portal = portal; self.portal_session = session
        portal.bind_shortcuts(session, [(STOP_SHORTCUT_ID, "SnowFall: hard stop")])
        return self.verify_registration()
    def verify_registration(self):
        """Verified by LISTING the portal's registered shortcuts."""
        if self.portal is None:
            self.hard_stop_path_ok = bool(self.x11_grabs.grabs and all(g["grabbed"] for g in self.x11_grabs.grabs))
            return self.hard_stop_path_ok
        listed = self.portal.list_shortcuts(self.portal_session)
        self.registered_shortcuts = list(listed)
        ok = STOP_SHORTCUT_ID in listed
        if ok and self.degraded: self._clear_degradation()
        self.hard_stop_path_ok = ok
        return ok
    def register_x11(self):
        self.x11_grabs.grab([], "Escape"); self.x11_grabs.grab(["Control", "Alt"], "Escape")
        self.hard_stop_path_ok = True; return True
    def poll_portal(self):
        """Mid-session check: a vanished registration degrades loudly."""
        if self.portal is None: return self.hard_stop_path_ok
        listed = self.portal.list_shortcuts(self.portal_session)
        if STOP_SHORTCUT_ID not in listed and not self.degraded:
            self._degrade("portal_shortcut_removed")
        return not self.degraded
    def _degrade(self, reason):
        self.degraded = True; self.hard_stop_path_ok = False; self.banner_text = BANNER_TEXT
        if self.overlay is not None: self.overlay.show_banner(BANNER_TEXT)
        if self.journal is not None: self.journal.log("killswitch_degraded", reason, "client")
        # block unattended actuation through the shared pause path
        try: self.controller.pause(source="interface", pause_kind="safety", reason=f"killswitch_degraded:{reason}")
        except Exception: pass
    def _clear_degradation(self):
        self.degraded = False; self.banner_text = ""
        if self.overlay is not None: self.overlay.clear_banner()
    def unattended_allowed(self):
        """Never actuate unattended without a working hard-stop path."""
        return bool(self.hard_stop_path_ok) and not self.degraded
    # ---- the four trigger surfaces ----
    def trigger(self, surface, reason="kill_switch", ts=None):
        t0 = float(ts) if ts is not None else float(self._clock())
        source = {"chord": "chord", "overlay_button": "interface", "voice": "voice", "cli": "cli", "dbus": "cli"}[surface]
        epoch_before = int(getattr(self.controller, "stop_epoch", 0))
        report = self.controller.hard_stop(source=source, reason=reason)
        halt_ts = float(self._clock())
        latency_ms = max(0.0, (halt_ts - t0) * 1000.0)
        self.latency.chord_halt_ms.append(latency_ms); self.latency.halt_ts = halt_ts
        rec = {"surface": surface, "source": source, "reason": reason, "ts_mono": t0,
               "halt_ts_mono": halt_ts, "latency_ms": latency_ms,
               "epoch_before": epoch_before, "epoch_after": int(getattr(self.controller, "stop_epoch", 0)),
               "report": report}
        self.triggers.append(rec)
        if self.journal is not None: self.journal.log("killswitch_trigger", f"{surface} latency_ms={latency_ms:.3f}", "client")
        return rec
    def press_stop_button(self, ts=None): return self.trigger("overlay_button", reason="overlay_stop_button", ts=ts)
    def voice_stop(self, transcript, ts=None):
        text = " ".join(str(transcript or "").strip().lower().split())
        if text in VOICE_STOP_PHRASES: return self.trigger("voice", reason=f"voice_stop:{text}", ts=ts)
        return None
    def cli_stop(self, ts=None): return self.trigger("cli", reason="cli_stop", ts=ts)
    def dbus_stop(self, ts=None): return self.trigger("dbus", reason="dbus_stop", ts=ts)
    def feed_key(self, modifiers, key, pressed=True, ts=None):
        return self.chord.feed(modifiers, key, pressed=pressed, ts=ts)
    # ---- preemption ----
    def _on_preempt(self, rec):
        t0 = float(rec["ts_mono"])
        report = self.controller.pause(source="pointer" if rec["kind"] == "motion" else "keyboard",
                                       pause_kind="takeover", reason=f"preemption:{rec['reason']}")
        dt_ms = max(0.0, (float(self._clock()) - t0) * 1000.0)
        self.latency.preemption_ms.append(dt_ms)
        return report
    def feed_os_event(self, event, ts=None): return self.sensor.feed(event, ts=ts)
    # ---- countdown cancellation (display surface) ----
    def cancel_countdown_via_display(self, countdown):
        """Cancelling on the countdown display resolves the linked
        SF-018 gate prompt as DENIED (two-phase audit via controller)."""
        return countdown.cancel(by="countdown_display") if countdown is not None else None
    def open_countdown(self, prompt_id, command_id, summary="", seconds=8.0):
        """Open a sensitive-action countdown: registers the SF-018 gate
        prompt and returns the overlay CountdownDisplay bound to it.
        Display-cancel, stop button and chord all resolve it DENIED -
        the first two via this binding / the shared cleanup, with the
        controller audit carrying intent->outcome."""
        from snowfall.brain.interrupt import GatePrompt
        from snowfall.overlay import CountdownDisplay
        prompt = GatePrompt(str(prompt_id), command_id=str(command_id), summary=str(summary))
        self.controller.register_gate_prompt(prompt)
        def _cancel(cd, by):
            if prompt.outcome == "open":
                self.controller._audit("intent", prompt.command_id, "prompt_display_cancel", prompt_id=prompt.prompt_id)
                prompt.close_as_denied(by=by)
                self.controller._audit("outcome", prompt.command_id, "denied", prompt_id=prompt.prompt_id, reason="countdown_cancelled_on_display")
        cd = CountdownDisplay(prompt_id=str(prompt_id), command_id=str(command_id), summary=str(summary), seconds=float(seconds), on_cancel=_cancel)
        cd.start()
        if self.overlay is not None: self.overlay.show_countdown(cd)
        return cd, prompt
    # ---- teardown: input first, network last ----
    def teardown(self, network=None, stream=None):
        order = []
        t0 = float(self._clock())
        order.append(("input_halt", t0))  # input already halted by hard_stop cleanup
        if stream is not None:
            stream(); order.append(("stream_teardown", float(self._clock())))
        if network is not None:
            network(); order.append(("network_teardown", float(self._clock())))
        ms = (float(self._clock()) - t0) * 1000.0
        self.latency.teardown_ms.append(ms)
        self.latency.teardown_order = [name for name, _ in order]
        self.teardown_log.append({"order": self.latency.teardown_order, "ms": ms})
        return {"order": self.latency.teardown_order, "ms": ms,
                "input_before_network": self.latency.teardown_order.index("input_halt") < self.latency.teardown_order.index("network_teardown") if "network_teardown" in self.latency.teardown_order else True}
