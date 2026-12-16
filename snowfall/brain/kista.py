"""Kista integration: the credential store client (SF-074).
Clean-room, original code. Claim C-205 (docs/ROADMAP.md).
- KISTA IS THE SINGLE STORE; SNOWFALL IS ONLY A CLIENT.
  Passwords and needed data live in Kista. SnowFall keeps no
  credential database of its own: this module holds a secret
  only for the span of one gate-approved fill, in a redacting
  wrapper, and wipes it immediately after injection.
- RETRIEVAL IS BY TARGET IDENTITY. A fill names its target
  exactly: the program/browser (app), the site, and the field,
  plus a field-identity predicate the actual field descriptor
  must satisfy (e.g. type=password, autocomplete=current-
  password). A descriptor that fails the predicate, a target
  site that differs from the record's site, or an ambiguous
  identity (more than one record matches) all refuse BEFORE
  any secret is fetched.
- GATE-JUDGED UNDER THE CREDENTIALS CLASS, FIRST. Every fill
  is proposed to Hugr Gate (SF-009) as verb enter_credentials
  with a payload of field + site ONLY - never the secret, which
  has not even been retrieved yet. Deny, escalate and gate-
  unreachable all fail closed with nothing fetched and nothing
  injected. A confirm verdict fetches nothing until the single-
  use approval is spent through confirm_and_fill(). Ruling 1:
  the Gate decides, never any local substitute.
- INJECTED VIA THE INJECTION LANE. The fetched secret goes
  straight to the injection lane (a typer callable, e.g. the
  seat keyboard lane) bound to the verified field. It is never
  placed on the clipboard, never returned to the caller, and
  the fill report carries only identity, status and the
  secret's length.
- THE SECRET NEVER TOUCHES THE RECORDS. Journal entries, gate
  ledgers, perception packets, workflow traces and the Atlas
  see only identity + length. This module's own journal follows
  the same rule, SecretValue redacts itself in repr/str, and
  assert_no_leak() lets callers (and the battery) prove a
  structure is clean. The Atlas credential-key refusal
  (SF-072) is the standing backstop.
- ADDRESS IN CONFIG ONLY. The Kista address and timeout come
  from [kista] config / SNOWFALL_KISTA_* environment; no
  address literal exists in this code. With no address
  configured and no backend supplied, Kista is unreachable by
  definition and every fill fails closed.
- HONEST LIMITS: the HTTP binding and the fixture backend are
  proven headless in this slice; no live Kista service, live
  browser or live seat was driven, live_proven=False in every
  report.
"""
from __future__ import annotations
import json, time, urllib.error, urllib.request
from dataclasses import dataclass, field as dc_field

class KistaRefused(Exception):
    """A Kista operation refused by discipline (fail closed)."""
class KistaUnavailable(Exception):
    """Kista could not be reached or did not answer validly."""

@dataclass
class KistaConfig:
    enabled: bool = True; address: str = ""; timeout_s: float = 5.0
    require_gate: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, KistaConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "kista_enabled", True)),
            address=str(getattr(cfg, "kista_address", "") or ""),
            timeout_s=float(getattr(cfg, "kista_timeout_s", 5.0) or 5.0),
            require_gate=bool(getattr(cfg, "kista_require_gate", True)))

class SecretValue:
    """A secret held briefly, redacted everywhere, wipeable."""
    __slots__ = ("_v",)
    def __init__(self, value): self._v = str(value)
    def __repr__(self): return f"<secret {len(self._v)} chars>"
    __str__ = __repr__
    def __len__(self): return len(self._v)
    def reveal(self): return self._v
    def wipe(self): self._v = ""
    @property
    def wiped(self): return self._v == ""

@dataclass
class TargetIdentity:
    app: str = ""; site: str = ""; field: str = ""
    field_predicate: dict = dc_field(default_factory=dict)
    def validate(self):
        for name in ("app", "site", "field"):
            if not str(getattr(self, name) or "").strip():
                raise KistaRefused(f"target identity needs a {name} - retrieval is by exact identity")
        return self
    def matches_record(self, rec):
        return (str(rec.app).strip().lower() == str(self.app).strip().lower()
            and str(rec.site).strip().lower() == str(self.site).strip().lower()
            and str(rec.field).strip() == str(self.field).strip())
    def predicate_failures(self, descriptor):
        d = descriptor or {}
        return tuple(f"{k}: field has {d.get(k)!r}, predicate requires {v!r}"
            for k, v in (self.field_predicate or {}).items() if str(d.get(k)) != str(v))
    def to_dict(self):
        return {"app": str(self.app), "site": str(self.site), "field": str(self.field),
            "field_predicate": dict(self.field_predicate or {})}

@dataclass
class CredentialMeta:
    """A Kista record's identity - never its secret."""
    record_id: str = ""; app: str = ""; site: str = ""; field: str = ""
    def to_dict(self):
        return {"record_id": str(self.record_id), "app": str(self.app),
            "site": str(self.site), "field": str(self.field)}

class FixtureKistaBackend:
    """In-memory Kista standing where the real service binds.
    Secrets live only inside this backend (the store) and are
    handed out solely through fetch() after a gate allowance."""
    def __init__(self): self._records = {}; self.fetches = []
    def register(self, identity, secret, record_id=""):
        if isinstance(identity, dict): identity = TargetIdentity(**identity)
        identity.validate()
        rid = str(record_id or f"kista:{identity.app}:{identity.site}:{identity.field}")
        self._records[rid] = (CredentialMeta(rid, str(identity.app), str(identity.site), str(identity.field)), SecretValue(secret))
        return rid
    def lookup(self, identity):
        return [m for m, _s in self._records.values() if identity.matches_record(m)]
    def fetch(self, identity):
        hits = [(m, s) for m, s in self._records.values() if identity.matches_record(m)]
        if not hits: raise KistaUnavailable(f"no Kista record for {identity.app}/{identity.site}/{identity.field}")
        if len(hits) > 1: raise KistaRefused(f"ambiguous identity: {len(hits)} Kista records match - retrieval refuses rather than guesses")
        self.fetches.append((str(identity.app), str(identity.site), str(identity.field)))
        return hits[0][0], SecretValue(hits[0][1].reveal())

class KistaClient:
    """Real HTTP binding to a Kista service: POST /retrieve with
    the target identity only; the secret exists solely in the
    response to an already gate-approved fill."""
    def __init__(self, address="", timeout_s=5.0):
        self.address = str(address or "").rstrip("/"); self.timeout_s = float(timeout_s) if timeout_s else 5.0
    @property
    def configured(self): return bool(self.address)
    def _request(self, method, path, body=None):
        if not self.configured: raise KistaUnavailable("no Kista address configured")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.address + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp: raw = resp.read().decode("utf-8")
        except Exception as exc: raise KistaUnavailable(f"kista {method} {path} failed: {type(exc).__name__}") from exc
        try: return json.loads(raw) if raw else {}
        except Exception as exc: raise KistaUnavailable("kista returned malformed response") from exc
    def health(self):
        try:
            out = self._request("GET", "/health")
            return bool(out.get("ok", True)) if isinstance(out, dict) else False
        except KistaUnavailable: return False
    def lookup(self, identity):
        out = self._request("POST", "/lookup", identity.to_dict())
        return [CredentialMeta(str(r.get("record_id", "")), str(r.get("app", "")), str(r.get("site", "")), str(r.get("field", ""))) for r in (out.get("records") or [])]
    def fetch(self, identity):
        out = self._request("POST", "/retrieve", identity.to_dict())
        secret = out.get("secret")
        if not isinstance(secret, str) or not secret: raise KistaUnavailable("kista retrieve carried no secret")
        meta = CredentialMeta(str(out.get("record_id", "")), str(out.get("app", identity.app)), str(out.get("site", identity.site)), str(out.get("field", identity.field)))
        return meta, SecretValue(secret)

class FixtureInjectionLane:
    """The injection lane, fixture form: types into the one
    verified field object. Its log records identity + length
    only; the field itself is the legitimate destination."""
    def __init__(self, field_obj=None): self.field_obj = field_obj if field_obj is not None else {}; self.log = []
    def inject(self, identity, secret):
        text = secret.reveal() if isinstance(secret, SecretValue) else str(secret)
        self.field_obj["value"] = str(self.field_obj.get("value", "")) + text
        self.log.append({"app": str(identity.app), "site": str(identity.site), "field": str(identity.field), "secret_len": len(text)})
        return {"injected": True, "secret_len": len(text), "field": str(identity.field)}

class CallableInjectionLane:
    """Adapter for a real typer callable (the seat keyboard lane):
    the secret passes through this one call and nowhere else."""
    def __init__(self, typer):
        if not callable(typer): raise KistaRefused("the injection lane needs a callable typer")
        self.typer = typer; self.log = []
    def inject(self, identity, secret):
        text = secret.reveal() if isinstance(secret, SecretValue) else str(secret)
        self.typer(text)
        self.log.append({"app": str(identity.app), "site": str(identity.site), "field": str(identity.field), "secret_len": len(text)})
        return {"injected": True, "secret_len": len(text), "field": str(identity.field)}

def assert_no_leak(structure, secret_text):
    """True when the secret text appears nowhere in a structure's
    rendered form (journal / packet / trace / ledger proof)."""
    if not secret_text: return True
    return str(secret_text) not in json.dumps(structure, default=str, sort_keys=True)

@dataclass
class FillReport:
    command_id: str = ""; app: str = ""; site: str = ""; field: str = ""
    status: str = ""; reason: str = ""; record_id: str = ""
    secret_len: int = 0; fetched: bool = False; injected: bool = False
    final_class: str = "credentials"; live_proven: bool = False
    def to_dict(self):
        return {"command_id": self.command_id, "app": self.app, "site": self.site,
            "field": self.field, "status": self.status, "reason": self.reason,
            "record_id": self.record_id, "secret_len": int(self.secret_len),
            "fetched": bool(self.fetched), "injected": bool(self.injected),
            "final_class": self.final_class, "live_proven": False}

class KistaService:
    """Gate-first credential fills from Kista into one field."""
    _counter = 0
    def __init__(self, backend=None, gatekeeper=None, lane=None, config=None, journal=None):
        self.config = KistaConfig.from_config(config)
        self.backend = backend if backend is not None else KistaClient(self.config.address, self.config.timeout_s)
        self.gatekeeper = gatekeeper; self.lane = lane; self.journal = journal
        self.log = []; self._pending = {}
    def _record(self, kind, detail):
        self.log.append({"kind": kind, "detail": detail})
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except TypeError: self.journal.log(kind, detail, "")
            except Exception: pass
    def _next_id(self):
        type(self)._counter += 1
        return f"kista-fill-{type(self)._counter}"
    def _prepare(self, identity, field_descriptor, target_site):
        """All pre-gate discipline. Returns (identity, descriptor).
        Refusals here fetch nothing and propose nothing."""
        if not self.config.enabled: raise KistaRefused("kista integration disabled by config")
        if self.config.require_gate and self.gatekeeper is None:
            raise KistaRefused("no Hugr Gate keeper supplied - credential fills are gate-judged or not at all")
        if self.lane is None: raise KistaRefused("no injection lane supplied - a fetched secret must have exactly one road out")
        if isinstance(identity, dict): identity = TargetIdentity(**identity)
        identity.validate()
        descriptor = dict(field_descriptor or {})
        failures = identity.predicate_failures(descriptor)
        if failures: raise KistaRefused("field-identity predicate failed: " + "; ".join(failures))
        actual_site = str(target_site or descriptor.get("site") or identity.site)
        if actual_site.strip().lower() != str(identity.site).strip().lower():
            raise KistaRefused(f"target site {actual_site!r} differs from the record site {identity.site!r} - refused before any fetch")
        return identity, descriptor, actual_site
    def _proposal(self, command_id, identity, actual_site, source):
        from snowfall.brain.gate import Proposal
        return Proposal(command_id=command_id, verb="enter_credentials", source=str(source or "planner"),
            target={"app": str(identity.app), "field": str(identity.field)},
            payload={"field": str(identity.field), "site": str(identity.site), "named_site": str(identity.site), "target_site": str(actual_site)},
            class_hint="credentials", target_window_identified=True)
    def _fetch_and_inject(self, identity):
        """The executor: runs ONLY inside a gate allowance. The
        secret is fetched, injected, wiped - in that order - and
        only identity + length leave this frame."""
        meta, secret = self.backend.fetch(identity)
        try:
            out = self.lane.inject(identity, secret)
            return {"record_id": meta.record_id, "secret_len": len(secret), "injected": bool((out or {}).get("injected", True))}
        finally: secret.wipe()
    def fill(self, identity, field_descriptor=None, target_site="", source="planner", command_id=""):
        identity, _descriptor, actual_site = self._prepare(identity, field_descriptor, target_site)
        cid = str(command_id or self._next_id())
        proposal = self._proposal(cid, identity, actual_site, source)
        holder = {}
        def executor(_p):
            holder["out"] = self._fetch_and_inject(identity); return holder["out"]
        try: res = self.gatekeeper.execute_with_gate(proposal, executor, mode="drive")
        except Exception as exc:
            self._record("kista_fill_failed", f"{cid} {identity.app}/{identity.site}/{identity.field} gate path failed: {type(exc).__name__}")
            return FillReport(cid, str(identity.app), str(identity.site), str(identity.field), "failed", f"gate path failed: {type(exc).__name__}")
        out = holder.get("out") or {}
        status = str(res.get("status", ""))
        if status == "confirm_pending":
            self._pending[cid] = proposal
            self._record("kista_fill_confirm_pending", f"{cid} {identity.app}/{identity.site}/{identity.field} awaiting confirmation; nothing fetched")
            return FillReport(cid, str(identity.app), str(identity.site), str(identity.field), "confirm_pending", str(res.get("summary", "confirmation required")), final_class="credentials")
        if res.get("executed"):
            self._record("kista_fill_injected", f"{cid} {identity.app}/{identity.site}/{identity.field} injected secret_len={out.get('secret_len', 0)}")
            return FillReport(cid, str(identity.app), str(identity.site), str(identity.field), "injected", "", str(out.get("record_id", "")), int(out.get("secret_len", 0)), True, True)
        reason = str(res.get("reason") or status or "not executed")
        self._record("kista_fill_refused", f"{cid} {identity.app}/{identity.site}/{identity.field} {status}: {reason}; nothing fetched")
        return FillReport(cid, str(identity.app), str(identity.site), str(identity.field), status or "denied", reason)
    def confirm_and_fill(self, command_id):
        proposal = self._pending.get(str(command_id))
        if proposal is None: raise KistaRefused(f"no pending Kista fill for {command_id!r}")
        identity = TargetIdentity(app=proposal.target["app"], site=str(proposal.payload.get("site", "")), field=str(proposal.payload.get("field", "")))
        holder = {}
        def executor(_p):
            holder["out"] = self._fetch_and_inject(identity); return holder["out"]
        res = self.gatekeeper.confirm_and_execute(proposal, executor, mode="drive")
        out = holder.get("out") or {}
        if res.get("executed"):
            self._pending.pop(str(command_id), None)
            self._record("kista_fill_injected", f"{command_id} {identity.app}/{identity.site}/{identity.field} confirmed and injected secret_len={out.get('secret_len', 0)}")
            return FillReport(str(command_id), identity.app, identity.site, identity.field, "injected", "", str(out.get("record_id", "")), int(out.get("secret_len", 0)), True, True)
        self._record("kista_fill_refused", f"{command_id} confirmation path: {res.get('status')}: {res.get('reason')}; nothing fetched")
        return FillReport(str(command_id), identity.app, identity.site, identity.field, str(res.get("status", "denied")), str(res.get("reason", "")))
    def describe(self, identity):
        """Identity-only lookup: which records exist for a target.
        Never fetches a secret; safe for perception/planning."""
        if isinstance(identity, dict): identity = TargetIdentity(**identity)
        identity.validate()
        return [m.to_dict() for m in self.backend.lookup(identity)]
    def state(self):
        return {"enabled": bool(self.config.enabled), "require_gate": bool(self.config.require_gate),
            "backend": type(self.backend).__name__, "pending": len(self._pending),
            "log": len(self.log), "live_proven": False}
