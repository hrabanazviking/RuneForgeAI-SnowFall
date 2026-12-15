"""Shared confirmation component, countdown, grants, audit log (SF-011).
Clean-room, original code. ONE component shared by tray, overlay and
voice: names the action in plain language, offers Cancel and
Do-it-now. Countdown applies to SEND only (SF-010 rulebook: default
8s, configurable bounded 5-15s) and proceeds unless cancelled;
delete/purchase/credentials prompts time out to refusal after a
bounded wait (default 60s) - silence means no. If the component
cannot be shown, the verdict is deny. Remember-grants keyed to
(class, application, counterpart=recipient/payee/folder), expire at
earliest of session end, 24h, or revocation, never exist for
credentials or hard refusals, purchases capped at a stated ceiling;
one action revokes all grants. Audit: every decision at send level
and above written locally with timestamp, class, secret-free preview
and outcome. Vince audit lane folded in: two-phase intent/outcome
records, digest-chained, secret previews as '<secret N chars>'.
"""
from __future__ import annotations
import hashlib, json, time
from dataclasses import dataclass, field
from pathlib import Path
from snowfall.brain.gate import payload_preview

AUDIT_CLASSES = frozenset(("send", "delete", "purchase", "credentials"))
GRANTABLE = frozenset(("send", "delete", "purchase"))
MAX_GRANT_AGE_S = 24 * 3600.0

class SurfaceUnavailable(Exception): pass

def plain_language(verb, payload, final_class):
    p = payload or {}; v = str(verb or final_class or "act")
    if final_class == "credentials":
        return f"Enter credentials into the {p.get('field','password')} field on {p.get('site','the site')}"
    if final_class == "purchase":
        return f"Pay {p.get('amount','')} {p.get('currency','')} to {p.get('payee','the payee')}"
    if final_class == "delete":
        return f"Delete {p.get('target') or p.get('folder') or 'the item'}"
    if final_class == "send":
        return f"Send to {p.get('recipient','the recipient')}: {v}"
    return f"{v} ({final_class})"

def counterpart_of(payload):
    p = payload or {}
    for k in ("recipient", "payee", "folder"):
        if p.get(k): return str(p[k])
    return ""

@dataclass
class ConfirmationRequest:
    command_id: str; verb: str; final_class: str; summary: str
    payload: dict = field(default_factory=dict); application: str = ""
    hard_refusal: bool = False
    @property
    def counterpart(self): return counterpart_of(self.payload)

@dataclass
class ConfirmationResult:
    outcome: str; approved: bool; request: ConfirmationRequest; via_grant: bool = False

class ConfirmationSurface:
    name = "surface"
    def is_available(self): return True
    def show(self, request): raise NotImplementedError
    def poll(self, handle): return "pending"
    def is_visible(self, handle): return True
    def close(self, handle): pass

class RecordingSurface(ConfirmationSurface):
    def __init__(self, name="tray", action="none", available=True, hide_after_polls=None):
        self.name = name; self.action = action; self.available = available
        self.hide_after_polls = hide_after_polls; self.shown = []; self._polls = 0; self.killed = False
    def is_available(self): return self.available and not self.killed
    def show(self, request):
        if not self.is_available(): raise SurfaceUnavailable(self.name)
        self.shown.append(request); self._polls = 0; return request.command_id
    def poll(self, handle):
        self._polls += 1
        if self.hide_after_polls is not None and self._polls > self.hide_after_polls: self.killed = True
        if self.action == "cancel": return "cancel"
        if self.action == "do_now": return "do_now"
        return "pending"
    def is_visible(self, handle): return self.is_available()

class AuditLog:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.records = []; self._digest = "GENESIS"
        if self.path: self.path.parent.mkdir(parents=True, exist_ok=True)
    def _write(self, rec):
        rec = dict(rec); rec["prev_digest"] = self._digest
        blob = json.dumps(rec, sort_keys=True, default=str)
        rec["digest"] = hashlib.sha256((self._digest + blob).encode()).hexdigest()
        self._digest = rec["digest"]; self.records.append(rec)
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
        return rec
    def _base(self, request):
        return {"ts": time.time(), "ts_mono": time.monotonic(), "command_id": request.command_id,
                "final_class": request.final_class, "verb": request.verb, "summary": request.summary,
                "preview": payload_preview(request.payload)}
    def intent(self, request):
        rec = self._base(request); rec.update({"phase": "intent", "kind": "prompt_intent", "outcome": "pending"})
        return self._write(rec)
    def outcome(self, request, outcome, detail=""):
        rec = self._base(request); rec.update({"phase": "outcome", "kind": "decision", "outcome": outcome, "detail": detail})
        return self._write(rec)
    def read_text(self):
        if self.path and self.path.is_file(): return self.path.read_text(encoding="utf-8")
        return "\n".join(json.dumps(r, sort_keys=True, default=str) for r in self.records)
    def verify_chain(self):
        prev = "GENESIS"
        for rec in self.records:
            if rec.get("prev_digest") != prev: return False
            body = {k: v for k, v in rec.items() if k != "digest"}
            blob = json.dumps(body, sort_keys=True, default=str)
            if hashlib.sha256((prev + blob).encode()).hexdigest() != rec.get("digest"): return False
            prev = rec["digest"]
        return True

@dataclass
class Grant:
    final_class: str; application: str; counterpart: str
    amount_ceiling: float = None; currency: str = ""
    created_wall: float = 0.0; session_id: str = ""
    def key(self): return (self.final_class, self.application, self.counterpart)

class GrantStore:
    def __init__(self):
        self.grants = {}; self.session_id = ""; self.session_open = False
    def begin_session(self, session_id=""):
        if self.session_open and session_id != self.session_id: self.grants.clear()
        self.session_id = session_id; self.session_open = True
    def end_session(self):
        self.session_open = False; self.grants.clear()
    def create(self, final_class, application, counterpart, amount_ceiling=None, currency="", hard_refusal=False):
        if final_class not in GRANTABLE or hard_refusal or not counterpart: return None
        g = Grant(final_class, str(application or ""), str(counterpart),
                   float(amount_ceiling) if amount_ceiling is not None else None,
                   str(currency or ""), time.time(), self.session_id)
        self.grants[g.key()] = g; return g
    def find(self, final_class, application, counterpart, amount=None, currency=""):
        if final_class not in GRANTABLE: return None
        g = self.grants.get((final_class, str(application or ""), str(counterpart or "")))
        if g is None: return None
        if time.time() - g.created_wall >= MAX_GRANT_AGE_S:
            self.grants.pop(g.key(), None); return None
        if final_class == "purchase":
            if g.amount_ceiling is None or amount is None or float(amount) > g.amount_ceiling: return None
            if g.currency and currency and g.currency != currency: return None
        return g
    def revoke_all(self):
        n = len(self.grants); self.grants.clear(); return n

class ConfirmationManager:
    def __init__(self, surface=None, audit=None, grants=None, countdown_s=8.0, prompt_timeout_s=60.0, poll_interval_s=0.01):
        self.surface = surface; self.audit = audit if audit is not None else AuditLog()
        self.grants = grants if grants is not None else GrantStore()
        self.countdown_s = float(countdown_s); self.prompt_timeout_s = float(prompt_timeout_s)
        self.poll_interval_s = float(poll_interval_s)
    @classmethod
    def from_config(cls, config, surface=None, audit=None, grants=None):
        cd = min(15.0, max(5.0, float(getattr(config, "rulebook_send_countdown_s", 8.0) or 8.0)))
        pt = float(getattr(config, "confirm_prompt_timeout_s", 60.0) or 60.0)
        return cls(surface=surface, audit=audit, grants=grants, countdown_s=cd, prompt_timeout_s=pt)
    def _finish(self, request, outcome, approved, via_grant=False, detail=""):
        self.audit.outcome(request, outcome, detail)
        return ConfirmationResult(outcome, approved, request, via_grant)
    def confirm(self, request, remember=False, amount_ceiling=None):
        if request.final_class in AUDIT_CLASSES: self.audit.intent(request)
        if request.hard_refusal:
            return self._finish(request, "denied_hard_refusal", False, detail="hard refusals cannot be confirmed or granted")
        amt = request.payload.get("amount") if request.final_class == "purchase" else None
        g = self.grants.find(request.final_class, request.application, request.counterpart, amount=amt, currency=str(request.payload.get("currency", "")))
        if g is not None:
            return self._finish(request, "approved_grant", True, via_grant=True, detail="remember-grant matched class+application+counterpart")
        if self.surface is None or not self.surface.is_available():
            return self._finish(request, "denied_surface", False, detail="confirmation component cannot be shown; verdict is deny")
        try: handle = self.surface.show(request)
        except Exception:
            return self._finish(request, "denied_surface", False, detail="confirmation component failed to show; verdict is deny")
        is_send = request.final_class == "send"
        deadline = time.monotonic() + (self.countdown_s if is_send else self.prompt_timeout_s)
        outcome = None
        try:
            while True:
                if not self.surface.is_visible(handle) or not self.surface.is_available():
                    outcome = "denied_surface"; break
                act = self.surface.poll(handle)
                if act == "cancel": outcome = "cancelled"; break
                if act == "do_now": outcome = "approved_immediate"; break
                if time.monotonic() >= deadline:
                    outcome = "approved_countdown" if is_send else "expired_refusal"; break
                time.sleep(self.poll_interval_s)
        finally:
            try: self.surface.close(handle)
            except Exception: pass
        approved = outcome in ("approved_countdown", "approved_immediate")
        if approved and remember:
            self.grants.create(request.final_class, request.application, request.counterpart, amount_ceiling=amount_ceiling, currency=str(request.payload.get("currency", "")))
        return self._finish(request, outcome, approved)

def request_for(command_id, verb, payload, application="", hard_refusal=False, final_class=None):
    from snowfall.brain.rulebook import classify_action
    cls = final_class or classify_action(verb, payload)
    return ConfirmationRequest(command_id, verb, cls, plain_language(verb, payload, cls), dict(payload or {}), application, hard_refusal)
