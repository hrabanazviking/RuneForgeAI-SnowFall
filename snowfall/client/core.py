"""Real SnowFall client core (SF-020).

RealClient implements the SF-007 harness interface against the REAL
components - SF-003 negotiation, SF-004 frame pipeline fed by the
portal screencast session, SF-005 snapshots, SF-006 dispatcher - so
the SF-007 contract scenario runs against it unchanged (the SF-007
open obligation). It is not a fake: commands are dispatched through
the real dispatcher and recorded by the SF-017 ClientSession, which
constructs an actuator ONLY as the session's capability token allows
(dry-run/guide construct none; background/drive construct their
scoped actuator). The client holds no provider keys - its config
surface carries endpoints and the install token only, never provider
credentials (config inspection test).

ClientCore supervises the processes: the on-demand brain via SF-001's
BrainHandle (spawn or adopt; quit stops only a spawned brain), the
overlay as a plain child process it spawned, capture, microphone and
the tray/session indicator. quit() runs capture -> indicator ->
overlay -> brain, in that order, and reports each step.
"""
from __future__ import annotations
import os, subprocess, sys
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import FramePipeline, RawCapture
from snowfall.protocol.ax import AxSnapshotter, SnapshotRegistry
from snowfall.protocol.commands import CommandDispatcher, BatchOutcome, INPUT_VERBS as CMD_INPUT_VERBS
from snowfall.protocol.negotiation import SessionNegotiation
from snowfall.brain.modes import ClientSession as TokenSession, issue_token
from snowfall.client.launcher import BrainHandle
from snowfall.client.capture import ScreencastSession
from snowfall.client.hotkeys import HotkeyRegistry, DEFAULT_PTT
from snowfall.client.audio import PushToTalk

REAL_CLIENT_NAME = "snowfall-client"
DEFAULT_DISPLAY = {"id": "main", "width_pt": 800.0, "height_pt": 600.0, "scale": 1.0, "origin": [0.0, 0.0], "is_main": True}
ALL_PERMISSIONS = {"capture": True, "input": True, "mic": True, "ax": True}
FULL_PROBE = {"capture_path": True, "input_path": True, "mic": True, "ax": True, "text": True}  # SF-003 probe keys: measured paths, grants checked separately

class TrayIndicator:
    """Tray + capture indicator state (the GUI surface binds to this
    record; headless, the record IS the indicator state and tests read
    it - lit while capturing, extinguished on quit, never faked)."""
    def __init__(self):
        self.visible = False; self.capturing = False; self.mic_live = False
        self.label = ""; self.mode = ""
    def show_session(self, mode, label="SnowFall"):
        self.visible = True; self.mode = mode; self.label = f"{label}: {mode}"
    def set_capturing(self, on: bool):
        self.capturing = bool(on); self.visible = True
    def set_mic(self, on: bool): self.mic_live = bool(on)
    def extinguish(self):
        self.capturing = False; self.mic_live = False; self.visible = False; self.label = ""
    def to_record(self):
        return {"visible": self.visible, "capturing": self.capturing, "mic_live": self.mic_live, "label": self.label, "mode": self.mode}

class OverlayHandle:
    """The overlay is a separate plain child process the client spawns
    and supervises; quit stops only an overlay it spawned."""
    def __init__(self, command=None):
        self.command = list(command) if command else [sys.executable, "-m", "snowfall.overlay"]
        self.process = None; self.spawned = False
    def start(self):
        if self.process is not None: return self
        self.process = subprocess.Popen(self.command + ["--hold"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.spawned = True; return self
    def stop(self):
        stopped = False
        if self.spawned and self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=5)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait(timeout=5)
            stopped = True
        self.process = None; self.spawned = False; return stopped

class RealClient:
    """Harness-interface real client (see module docstring)."""
    def __init__(self, config=None, journal=None, mode: str = "drive", seat: str = "seat-0",
                 portal_transport=None, token=None, target: str = ""):
        self.target = target
        self.config = config; self.journal = journal or Journal()
        self.mode = mode; self.seat = seat
        self.recorded = []; self.injected = []; self.held = []; self.in_flight = []
        self.invalidated = []; self.nacks = []
        self.pipeline = FramePipeline(config, self.journal)
        self.snapshotter = AxSnapshotter(config, self.journal)
        self.registry = SnapshotRegistry(self.journal)
        self.token = token or issue_token("pending", mode, target)
        self.actuator_constructions = []
        self.token_session = TokenSession(self.token, instrumentation=self.actuator_constructions)
        self.dispatcher = CommandDispatcher(config, self.journal, snapshots=self.registry,
                                            recorder=self._record, session_mode=mode)
        self.negotiation = None; self.outcome = None; self.session_id = ""
        self.current_frame = None; self.current_table = None; self.torn_down = False
        self.screencast = ScreencastSession(portal_transport, self.pipeline, self.journal) if portal_transport is not None else None
        self.capture_status = None
        self.indicator = TrayIndicator()
    # -- negotiation (real SF-003) --
    def hello_body(self) -> dict:
        token = getattr(self.config, "install_token", "") if self.config else ""
        return {"client": {"name": REAL_CLIENT_NAME}, "protocol_version": 1,
                "modes": ["dry-run", "guide", "background", "drive", "game"],
                "mode": self.mode, "capabilities": ["capture", "input", "ax", "mic", "text"],
                "displays": [dict(DEFAULT_DISPLAY)], "seat": self.seat,
                "input_backend": "wayland-portal", "token": token}
    def negotiate(self, probe=None, permissions=None):
        self.negotiation = SessionNegotiation(self.config, journal=self.journal)
        self.outcome = self.negotiation.negotiate("session.create", self.hello_body(),
                                                  probe_data=probe if probe is not None else dict(FULL_PROBE),
                                                  permissions=permissions if permissions is not None else dict(ALL_PERMISSIONS))
        if self.outcome.ok:
            self.session_id = self.outcome.session_id
            self.token = issue_token(self.session_id, self.outcome.effective_mode or self.mode, self.target)
            self.token_session.set_token(self.token)
            self.mode = self.outcome.effective_mode or self.mode
            self.dispatcher.session_mode = self.mode
            self.indicator.show_session(self.mode)
        return self.outcome
    # -- capture: portal session + SF-004 pipeline --
    def start_capture(self, displays=None) -> dict:
        if self.screencast is None: raise RuntimeError("no portal transport bound")
        self.capture_status = self.screencast.start(displays=displays)
        if self.capture_status["status"] == "live":
            self.indicator.set_capturing(True)
        return self.capture_status
    def capture_pw_frame(self, pw_frame, now: float, reason: str = "change"):
        frame = self.screencast.submit_pw_frame(pw_frame, now, reason=reason)
        if frame is not None:
            self.current_frame = frame
            self.dispatcher.note_frame(frame.seq, geometry_version=frame.geometry_version, target_id="app:fixture")
        return frame
    def capture_pw_frame_pump(self, now: float):
        """Pull one framed buffer from the live PipeWire stream source
        (the entry a live stream consumer loop calls)."""
        if self.screencast is None: return None
        frame = self.screencast.pump_once(now)
        if frame is not None:
            self.current_frame = frame
            self.dispatcher.note_frame(frame.seq, geometry_version=frame.geometry_version, target_id="app:fixture")
        return frame
    def capture_frame(self, pixels: bytes, width: int = 8, height: int = 8, channels: int = 3, now: float = 1.0, reason: str = "request"):
        cap = RawCapture(pixels=pixels, width=width, height=height, channels=channels, ts_s=now)
        res = self.pipeline.submit(cap, now, reason=reason)
        if not res.get("sent"): return None
        frame = self.pipeline.deliver(now)
        self.current_frame = frame
        if frame is not None:
            self.dispatcher.note_frame(frame.seq, geometry_version=frame.geometry_version, target_id="app:fixture")
        return frame
    def stop_capture(self) -> dict:
        out = self.screencast.stop() if self.screencast is not None else {"stopped": True, "was_live": False}
        self.indicator.set_capturing(False)
        return out
    # -- snapshots (real SF-005) --
    def snapshot(self, root, query_id: str = "q1"):
        if self.current_frame is None: raise RuntimeError("snapshot requested before any frame")
        f = self.current_frame
        result, table = self.snapshotter.handle_query({"query_id": query_id}, root, frame_seq=f.seq,
                                                      frame_width=f.width, frame_height=f.height,
                                                      scale=f.scale, geometry_version=f.geometry_version)
        self.registry.register(table); self.current_table = table
        return result, table
    # -- commands (real SF-006 dispatcher; execution via SF-017 token session) --
    def _record(self, record: dict):
        rec = dict(record); self.recorded.append(rec)
        held = rec.get("held")
        if held: self.hold(str(held))
        return rec
    def hold(self, name: str):
        if name not in self.held: self.held.append(name)
    def release_all(self):
        released = list(self.held); self.held.clear(); return released
    def begin_in_flight(self, cmd_id: str):
        if cmd_id not in self.in_flight: self.in_flight.append(cmd_id)
    def dispatch(self, commands):
        cmds = list(commands)
        # SF-017 enforcement on the dispatch path (review-caught gap):
        # input verbs are refused BEFORE the dispatcher when the token
        # is revoked or the token's target check fails (background
        # binding). Dry-run/guide semantics stay the dispatcher's own
        # (it records without input), so no-input modes are not
        # double-gated here - construction gating covers them.
        refusals = []
        for c in cmds:
            if c.verb not in CMD_INPUT_VERBS: continue
            if self.token.revoked:
                refusals.append((c, "token_revoked")); continue
            if self.token.mode == "background":
                tgt = c.target.get("app", "") if isinstance(c.target, dict) else ""
                ok, reason = self.token.check_target(tgt)
                if not ok: refusals.append((c, reason))
        if refusals:
            results = []
            for c, reason in refusals:
                attempted = c.target.get("app", "") if isinstance(c.target, dict) else ""
                self.token_session.dispatch_input(c.verb, attempted, reason)
                results.append({"cmd_id": c.cmd_id, "status": "rejected", "error_code": reason, "via": "none", "attempted_target": attempted, "bound_target": self.token.target})
                self.journal.log("token_refusal", f"cmd_id={c.cmd_id} reason={reason} attempted_target={attempted} bound_target={self.token.target}", self.mode)
            return BatchOutcome(results=results, error=None)
        for c in cmds: self.begin_in_flight(c.cmd_id)
        outcome = self.dispatcher.dispatch_batch(cmds)
        done_ids = {r.get("cmd_id") for r in outcome.results}
        self.in_flight = [c for c in self.in_flight if c not in done_ids]
        for c in cmds:
            t = c.target if isinstance(c.target, dict) else {}
            if t.get("hold") and c.cmd_id in {r.get("cmd_id") for r in outcome.results if r.get("status") == "ok"}:
                self.hold(str(t["hold"]))
        return outcome
    def confirm_and_dispatch(self, cmd, decision: str) -> dict:
        if decision not in ("allow", "deny"): raise ValueError(f"bad confirmation decision {decision!r}")
        self.begin_in_flight(cmd.cmd_id)
        if decision == "deny":
            self.in_flight.remove(cmd.cmd_id); self.invalidated.append(cmd.cmd_id)
            nack = {"type": "computer.input.nack", "scope": "permission", "cmd_ids": [cmd.cmd_id], "released": self.release_all()}
            self.nacks.append(nack)
            self.journal.log("confirmation_denied", f"cmd_id={cmd.cmd_id} no-input", self.mode)
            return {"outcome": "deny", "posted_input": False, "nack": nack, "result": None}
        outcome = self.dispatch([cmd])
        res = outcome.results[0] if outcome.results else None
        return {"outcome": "allow", "posted_input": bool(res and res.get("status") == "ok" and self.mode != "dry-run"), "nack": None, "result": res}
    def double_escape(self) -> dict:
        invalidated = list(self.in_flight); self.in_flight.clear(); self.invalidated.extend(invalidated)
        nack = {"type": "computer.input.nack", "scope": "escape", "cmd_ids": invalidated, "released": self.release_all()}
        self.nacks.append(nack)
        self.mode = "dry-run"; self.dispatcher.session_mode = "dry-run"
        self.journal.log("double_escape", f"invalidated={invalidated} mode=dry-run", self.mode)
        return nack
    def teardown(self) -> dict:
        self.stop_capture()
        released = self.release_all()
        invalidated = list(self.in_flight); self.in_flight.clear(); self.invalidated.extend(invalidated)
        self.torn_down = True; self.indicator.extinguish()
        self.journal.log("teardown", f"released={released}", self.mode)
        return {"released": released, "invalidated": invalidated, "torn_down": True}

class ClientCore:
    """Supervision: brain (SF-001), overlay, capture, PTT, indicator."""
    def __init__(self, config=None, portal_transport=None, mic_source=None, transcriber=None, overlay_command=None):
        self.config = config; self.journal = Journal()
        mode = getattr(config, "mode", "dry-run") if config else "dry-run"
        self.client = RealClient(config, self.journal, mode=mode, portal_transport=portal_transport)
        self.brain = BrainHandle(config) if config is not None else None
        self.overlay = OverlayHandle(overlay_command)
        self.indicator = self.client.indicator
        self.hotkeys = HotkeyRegistry(self.journal)
        binding = getattr(config, "client_ptt_binding", "") if config else ""
        self.hotkeys.bind("push_to_talk", binding or DEFAULT_PTT)
        self.ptt = None
        if mic_source is not None:
            chunk_ms = int(getattr(config, "client_mic_chunk_ms", 200) or 200) if config else 200
            self.ptt = PushToTalk(mic_source, transcriber=transcriber, chunk_ms=chunk_ms, journal=self.journal)
            # SF-026: the mic indicator is lit exactly while the mic is
            # live - on at press, off at release - not from the first
            # partial callback (the SF-020 wiring lit it late).
            def _ptt_press(_ptt=self.ptt, _ind=self.indicator):
                ok = _ptt.press()
                if ok: _ind.set_mic(True)
                return ok
            def _ptt_release(_ptt=self.ptt, _ind=self.indicator):
                out = _ptt.release(); _ind.set_mic(False); return out
            self._ptt_press = _ptt_press; self._ptt_release = _ptt_release
            self.hotkeys.on_ptt_press = _ptt_press; self.hotkeys.on_ptt_release = _ptt_release
        self.hotkeys.on_double_escape = lambda: self.client.double_escape()
        self.portal_transport = portal_transport
        self.hotkey_registration = {}
        self.quit_report = None
    def register_hotkeys(self) -> dict:
        """Register global shortcuts through the portal when one is
        bound; the result is reported, never assumed (SPEC 3.6)."""
        if self.portal_transport is None:
            self.hotkey_registration = {a: False for a in self.hotkeys.bindings}; return self.hotkey_registration
        try:
            self.hotkey_registration = self.hotkeys.register_with_portal(self.portal_transport)
        except Exception as exc:
            self.journal.log("hotkeys_unregistered", f"{exc!r}", "client")
            self.hotkey_registration = {a: False for a in self.hotkeys.bindings}
        return self.hotkey_registration
    def start(self, spawn_brain: bool = True) -> dict:
        brain_state = "not-configured"
        if self.brain is not None and spawn_brain:
            self.brain.ensure(); brain_state = "spawned" if self.brain.spawned else "adopted"
        self.overlay.start()
        self.register_hotkeys()
        self.indicator.show_session(self.client.mode)
        return {"brain": brain_state, "overlay_spawned": self.overlay.spawned, "hotkeys": dict(self.hotkey_registration), "indicator": self.indicator.to_record()}
    def quit(self) -> dict:
        steps = {}
        steps["capture"] = self.client.stop_capture()
        if self.ptt is not None and self.ptt.held: self.ptt.release()
        steps["teardown"] = self.client.teardown()
        self.indicator.extinguish()
        steps["overlay_stopped"] = self.overlay.stop()
        brain_was_spawned = bool(self.brain and self.brain.spawned)
        if self.brain is not None: self.brain.close()
        steps["brain_stopped_spawned_only"] = brain_was_spawned
        steps["indicator"] = self.indicator.to_record()
        self.quit_report = steps
        return steps
