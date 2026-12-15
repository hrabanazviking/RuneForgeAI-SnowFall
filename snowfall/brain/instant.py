"""Instant commands: local matcher, planner bypass, gate intact (SF-014).
Clean-room, original code. A small closed table of spoken/typed
phrases (scroll down, next tab, ...) is matched locally and dispatched
directly - no planner round-trip - which is measurably faster than the
same action planned. The bypass is of the PLANNER only, never of the
gate: every instant command is proposed through the SF-009 Gatekeeper
(source='instant') and its verdict is ledgered/logged exactly like any
other action; with no gatekeeper bound, instant commands fail closed.
Input discipline: ONLY user speech or typed input can trigger an
instant command (source in {'speech','typed'}). Screen text, OCR,
documents or tool output (source='screen' etc.) trigger NOTHING -
they are data, never commands (SF-010 untrusted-content rule).
"""
from __future__ import annotations
import time, uuid
from snowfall.protocol.commands import Command

USER_SOURCES = frozenset(("speech", "typed"))
# phrase -> (verb, args, needs_coord)
INSTANT_TABLE = {
    "scroll down": ("scroll", "down", True),
    "scroll up": ("scroll", "up", True),
    "page down": ("key", "Page_Down", False),
    "page up": ("key", "Page_Up", False),
    "next tab": ("key", "ctrl+Tab", False),
    "previous tab": ("key", "ctrl+shift+Tab", False),
    "back": ("key", "alt+Left", False),
    "forward": ("key", "alt+Right", False),
    "stop": ("wait", "0", False),
}

def _norm(text): return " ".join(str(text or "").strip().lower().rstrip(".!").split())

def match_instant(text):
    """Exact local match -> (verb, args, needs_coord) or None."""
    return INSTANT_TABLE.get(_norm(text))

class InstantCommandEngine:
    def __init__(self, dispatcher, gatekeeper=None, journal=None, config=None, default_target="win-current", coord=None):
        self.dispatcher = dispatcher; self.gatekeeper = gatekeeper; self.journal = journal
        self.config = config; self.default_target = default_target
        self.coord = coord or {"x": 400, "y": 300}
        self.log = []; self.last_latency_s = None; self.latencies = []
    def _log(self, kind, detail):
        entry = {"kind": kind, "at": time.monotonic(), "detail": detail}; self.log.append(entry)
        if self.journal is not None:
            try: self.journal.log(f"instant_{kind}", str(detail))
            except TypeError: self.journal.log(f"instant_{kind}", str(detail), "")
        return entry
    def feed_screen_text(self, text):
        """Screen/OCR content is data only: never triggers anything."""
        self._log("screen_text_ignored", f"text={text!r} source=screen no_trigger")
        return None
    def handle_input(self, text, source, target_window=""):
        if source not in USER_SOURCES:
            self._log("input_ignored", f"text={text!r} source={source} reason=not_user_input")
            return None
        m = match_instant(text)
        if m is None:
            self._log("no_match", f"text={text!r} source={source}")
            return None
        verb, args, needs_coord = m
        window = target_window or self.default_target
        cmd_id = f"instant-{uuid.uuid4().hex[:12]}"
        started = time.perf_counter()
        target = dict(self.coord); target["window"] = window
        cmd = Command(cmd_id=cmd_id, verb=verb, task_id="instant", seq=0, target=target if needs_coord or verb in ("scroll",) else target, target_id=window, args=args, line=f"{verb} {args}")
        def executor(proposal):
            return self.dispatcher.dispatch(cmd) if self.dispatcher is not None else {"status": "ok"}
        if self.gatekeeper is None:
            self._log("gate_missing_fail_closed", f"cmd={cmd_id} verb={verb}")
            return {"cmd_id": cmd_id, "status": "denied", "executed": False, "reason": "no_gatekeeper_bound_fail_closed", "verb": verb, "latency_s": time.perf_counter() - started}
        from snowfall.brain.gate import Proposal
        proposal = Proposal(command_id=cmd_id, verb=verb, task_id="instant", source="instant", target={"window": window}, payload={}, target_window_identified=bool(window))
        res = self.gatekeeper.execute_with_gate(proposal, executor, mode=(getattr(self.config, "mode", "") or "drive"))
        latency = time.perf_counter() - started
        self.last_latency_s = latency; self.latencies.append(latency)
        verdict = res.get("verdict") if isinstance(res, dict) else None
        self._log("executed" if isinstance(res, dict) and res.get("executed") else "not_executed", f"cmd={cmd_id} verb={verb} verdict={verdict} latency_s={latency:.6f}")
        return {"cmd_id": cmd_id, "status": res.get("status") if isinstance(res, dict) else "ok", "executed": bool(res.get("executed")) if isinstance(res, dict) else False, "verdict": verdict, "verb": verb, "result": res.get("record") if isinstance(res, dict) else res, "latency_s": latency}
