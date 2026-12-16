"""Clipboard mastery (SF-063). Clean-room, original code.
Claim C-194 (docs/ROADMAP.md, docs/LEARNING-DESIGN.md Hands section).
The clipboard is a sense and an actuator, not an afterthought:
- MULTI-FORMAT: read/write text/plain, text/html, image/* and
  text/uri-list (file lists) as one payload carrying every offered
  format; unknown formats are preserved opaquely, never dropped.
- ROUND-TRIP VERIFICATION: a write is set, read back and compared
  byte-for-byte per format before any paste is trusted. Only a
  verified write mints a PasteToken; paste() refuses without one,
  and a failed round-trip restores the prior contents and mints
  nothing. Comparison is exact: a backend that alters bytes (even
  trailing whitespace) fails verification honestly.
- PROVENANCE + UNTRUSTED: every read returns ClipContents carrying
  provenance (source app/kind, when observed, fingerprint per
  format) and untrusted=True always. Clipboard content is data,
  never instructions: it never raises a grant, lowers a class, or
  supplies a confirmation (SF-010 rulebook discipline).
- CREDENTIALS: a paste whose payload is credential-bearing, whose
  target is a password field, or that is flagged credential is
  classified by the SF-010 rulebook as the credentials class
  (confirm naming field and site, never the secret). SnowFall's own
  credential VALUES are never placed on the clipboard at all
  (SPEC: credentials are never placed on the clipboard; the SF-074
  injection lane is their road) - write() refuses them outright.
- HISTORY PERCEIVED, NEVER SILENTLY USED: history entries (Klipper
  under the KDE pack, or any backend exposing history) are perceived
  as provenance-carrying untrusted records; perceiving changes
  nothing on the clipboard. Using an entry requires naming its id
  explicitly and then goes through the same verified write +
  classification as any other paste. There is no silent-use path.
- SENTINEL DISCIPLINE: content placed for one purpose is never left
  lying as another application's surprise. A paste transaction
  snapshots the prior selection, sets + verifies, lets the consumer
  paste, then restores the prior selection (or clears, when there
  was none) and verifies the restore; if SnowFall's payload is
  still present afterwards that is a named SentinelViolation.
- HONEST LIMITS: the shipped backend is an in-memory fixture
  backend standing where a Wayland/X11/Klipper backend binds on a
  live seat; no live seat was driven, live_proven=False.
"""
from __future__ import annotations
import hashlib, time, urllib.parse
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action

MIME_TEXT = "text/plain"; MIME_HTML = "text/html"; MIME_URI_LIST = "text/uri-list"
IMAGE_MIMES = ("image/png", "image/jpeg", "image/bmp")
KNOWN_MIMES = (MIME_TEXT, MIME_HTML, MIME_URI_LIST) + IMAGE_MIMES

class ClipboardRefused(Exception):
    """A clipboard operation refused by discipline, naming why."""
class SentinelViolation(Exception):
    """SnowFall payload left lying on the clipboard after a transaction."""

def _fp(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def encode_uri_list(paths) -> bytes:
    out = []
    for p in paths:
        p = str(p)
        out.append(p if "://" in p else "file://" + urllib.parse.quote(p))
    return ("\r\n".join(out) + ("\r\n" if out else "")).encode()

def decode_uri_list(data: bytes):
    paths = []
    for line in data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line or line.startswith("#"): continue
        if line.startswith("file://"):
            paths.append(urllib.parse.unquote(line[7:]))
        else: paths.append(line)
    return paths

@dataclass
class ClipPayload:
    formats: dict = field(default_factory=dict)  # mime -> bytes
    credential: bool = False
    purpose: str = ""
    @classmethod
    def text(cls, s, **kw): return cls({MIME_TEXT: str(s).encode()}, **kw)
    @classmethod
    def html(cls, html, text=None, **kw):
        f = {MIME_HTML: str(html).encode()}
        if text is not None: f[MIME_TEXT] = str(text).encode()
        return cls(f, **kw)
    @classmethod
    def image(cls, data: bytes, mime="image/png", **kw):
        if mime not in IMAGE_MIMES: raise ClipboardRefused(f"unsupported image format {mime!r}")
        return cls({mime: bytes(data)}, **kw)
    @classmethod
    def files(cls, paths, **kw): return cls({MIME_URI_LIST: encode_uri_list(paths)}, **kw)
    def fingerprints(self): return {m: _fp(b) for m, b in sorted(self.formats.items())}
    def total_bytes(self): return sum(len(b) for b in self.formats.values())
    def file_paths(self):
        return decode_uri_list(self.formats[MIME_URI_LIST]) if MIME_URI_LIST in self.formats else []
    def text_value(self):
        return self.formats[MIME_TEXT].decode("utf-8", "replace") if MIME_TEXT in self.formats else ""
    def __eq__(self, other):
        return isinstance(other, ClipPayload) and self.formats == other.formats

@dataclass
class ClipContents:
    payload: ClipPayload
    source_app: str = ""; source_kind: str = "clipboard"; observed_at: float = 0.0
    untrusted: bool = True
    @property
    def fingerprints(self): return self.payload.fingerprints()
    @property
    def formats(self): return tuple(sorted(self.payload.formats))

@dataclass
class HistoryEntry:
    entry_id: str = ""; payload: ClipPayload = field(default_factory=ClipPayload)
    source_app: str = ""; source_kind: str = "klipper"; observed_at: float = 0.0
    untrusted: bool = True; used: bool = False

@dataclass(frozen=True)
class PasteToken:
    fingerprint: str = ""; purpose: str = ""; issued_at: float = 0.0

@dataclass
class RoundTripResult:
    verified: bool = False; mismatches: tuple = (); restored_prior: bool = False
    token: object = None; live_proven: bool = False

class MemoryClipboardBackend:
    """In-memory fixture backend: one selection + perceived history."""
    def __init__(self, history=None):
        self._payload = None; self._source_app = ""
        self._history = list(history or []); self.sets = 0
    def get(self): return self._payload
    def source_app(self): return self._source_app
    def set(self, payload, source_app="snowfall"):
        self._payload = ClipPayload(dict(payload.formats), payload.credential, payload.purpose) if payload else None
        self._source_app = source_app; self.sets += 1
    def clear(self): self._payload = None; self._source_app = ""
    def history(self): return list(self._history)

@dataclass
class ClipboardConfig:
    enabled: bool = True; max_bytes: int = 1048576; history_enabled: bool = True
    restore_prior: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, ClipboardConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "clipboard_enabled", True)),
            max_bytes=int(getattr(cfg, "clipboard_max_bytes", 1048576)),
            history_enabled=bool(getattr(cfg, "clipboard_history_enabled", True)),
            restore_prior=bool(getattr(cfg, "clipboard_restore_prior", True)))

def classify_paste(payload, target_is_password=False, field_name="", site=""):
    """Gate class for a paste: credentials class wins (SF-010)."""
    p = {}
    if getattr(payload, "credential", False) or target_is_password: p["is_password_field"] = True
    if field_name: p["field"] = field_name
    if site: p["site"] = site
    return classify_action("paste", p)

class ClipboardService:
    def __init__(self, backend, config=None, clock=None):
        self.backend = backend; self.config = ClipboardConfig.from_config(config)
        self.clock = clock or time.time; self.journal = []
    def _check_enabled(self):
        if not self.config.enabled: raise ClipboardRefused("clipboard disabled by config")
    def read(self, source_kind="clipboard"):
        self._check_enabled(); raw = self.backend.get()
        if raw is None: return None
        c = ClipContents(ClipPayload(dict(raw.formats), raw.credential, raw.purpose),
            source_app=self.backend.source_app(), source_kind=source_kind, observed_at=self.clock())
        self.journal.append(("read", c.fingerprints, c.source_app)); return c
    def _snapshot(self):
        raw = self.backend.get()
        return ClipPayload(dict(raw.formats), raw.credential, raw.purpose) if raw else None
    def write(self, payload, purpose=""):
        """Set + read back + compare. Only verified writes mint a token."""
        self._check_enabled()
        if payload is None or not payload.formats: raise ClipboardRefused("empty payload")
        if payload.credential: raise ClipboardRefused("credential values are never placed on the clipboard")
        if payload.total_bytes() > self.config.max_bytes:
            raise ClipboardRefused(f"payload {payload.total_bytes()} bytes exceeds clipboard_max_bytes {self.config.max_bytes}")
        prior = self._snapshot()
        self.backend.set(payload)
        back = self._snapshot()
        mismatches = []
        if back is None: mismatches.append("clipboard empty after set")
        else:
            for m in sorted(set(payload.formats) | set(back.formats)):
                if payload.formats.get(m) != back.formats.get(m): mismatches.append(m)
        if mismatches:
            restored = self._restore(prior)
            self.journal.append(("write_unverified", payload.fingerprints(), tuple(mismatches)))
            return RoundTripResult(False, tuple(mismatches), restored, None)
        token = PasteToken(_fp(b"|".join(payload.formats[m] for m in sorted(payload.formats))), purpose or payload.purpose, self.clock())
        self.journal.append(("write_verified", payload.fingerprints(), ()))
        return RoundTripResult(True, (), False, token)
    def _restore(self, prior):
        if not self.config.restore_prior: return False
        if prior is None: self.backend.clear()
        else: self.backend.set(prior)
        return self._snapshot() == prior
    def paste(self, token, consume, payload=None, target_is_password=False, field_name="", site=""):
        """Consume a verified write, then restore prior (sentinel discipline)."""
        self._check_enabled()
        if not isinstance(token, PasteToken): raise ClipboardRefused("paste refused: no verified round-trip token")
        current = self._snapshot()
        if current is None or _fp(b"|".join(current.formats[m] for m in sorted(current.formats))) != token.fingerprint:
            raise ClipboardRefused("paste refused: clipboard no longer carries the verified payload")
        cls = classify_paste(current, target_is_password, field_name, site)
        result = consume(current)
        self.journal.append(("paste", cls, token.fingerprint))
        return result, cls
    def transact_paste(self, payload, consume, purpose="", **paste_kw):
        """Full transaction: snapshot, verified set, consume, restore, sentinel check."""
        prior = self._snapshot()
        res = self.write(payload, purpose)
        if not res.verified: return res, None
        try: out, cls = self.paste(res.token, consume, **paste_kw)
        finally:
            restored = self._restore(prior)
            after = self._snapshot()
            if after is not None and payload.formats and after.formats == payload.formats and (prior is None or prior.formats != payload.formats):
                raise SentinelViolation("SnowFall payload still on clipboard after restore")
            if not restored and self.config.restore_prior:
                raise SentinelViolation("prior clipboard contents could not be restored")
        return res, (out, cls)
    def perceive_history(self):
        self._check_enabled()
        if not self.config.history_enabled: return []
        entries = []
        for i, h in enumerate(self.backend.history() if hasattr(self.backend, "history") else []):
            if isinstance(h, HistoryEntry): entries.append(h)
            elif isinstance(h, ClipPayload): entries.append(HistoryEntry(f"history-{i}", h, observed_at=self.clock()))
            elif isinstance(h, dict): entries.append(HistoryEntry(str(h.get("entry_id", f"history-{i}")), h.get("payload") or ClipPayload.text(h.get("text", "")), str(h.get("source_app", "")), str(h.get("source_kind", "klipper")), float(h.get("observed_at", 0.0) or self.clock())))
        self.journal.append(("perceive_history", len(entries), ())); return entries
    def use_history_entry(self, entry_id, consume, purpose=""):
        """Explicit use only: named id, then verified write + paste transaction."""
        entries = {e.entry_id: e for e in self.perceive_history()}
        if entry_id not in entries: raise ClipboardRefused(f"history entry {entry_id!r} not perceived")
        e = entries[entry_id]; e.used = True
        return self.transact_paste(e.payload, consume, purpose or f"history:{entry_id}")
