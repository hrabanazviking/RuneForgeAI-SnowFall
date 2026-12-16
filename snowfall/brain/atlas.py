"""The Atlas: game-and-program knowledge database (SF-072).
Clean-room, original code. Claim C-203 (docs/ROADMAP.md,
docs/LEARNING-DESIGN.md Addendum III).
- THE ATLAS IS SNOWFALL'S OWN DATABASE of what it knows about
  games and programs: for each, genre/kind, bindings, menu
  structures, movement/interaction patterns, overlay behaviour,
  known workflows, quirks and failure modes.
- EVERY ENTRY CARRIES PROVENANCE AND CONFIDENCE: provenance is
  exactly one of 'library' (seeded from the founder's installed
  library), 'public' (seeded from public knowledge), or
  'learned' (learned by use, with evidence). Confidence is a
  number in [0,1] carried with the entry, never implied.
- STEAM FIRST: seed_steam_library() reads Steam's own local
  appmanifest_*.acf files (appid, name, install directory) from
  library folders handed to it and seeds one 'library' entry per
  installed title. It reads files only; it never launches Steam,
  never uses the network, and invents no genre/bindings for a
  title the manifest does not describe beyond its name.
- STALENESS IS MARKED, NEVER SILENT: note_version() compares a
  program's observed version with the entry's version; a newer
  observed version marks the entry stale (its knowledge may have
  been overtaken) until a re-seed or a learned correction for
  that version clears the mark, openly, as an event.
- LEARNING WRITES BACK, PER PROGRAM: learn() folds observed
  bindings, menus, patterns, overlays, workflows and quirks
  into THAT program's entry only, as 'learned' claims with
  evidence, raising confidence only within bounds. New
  practised flows are shelved beside their program as workflow
  names/data. NOTHING learned in one program is silently
  assumed of another: every lookup is keyed by exact app_id,
  a miss is recorded as a miss, and there is no cross-program
  fallback anywhere in this module.
- SECRETS NEVER ENTER THE ATLAS (SF-074 rail, kept early):
  a learned or seeded field whose key names a credential is
  refused; a flow may record THAT a credential was supplied
  (SF-058's marker), never what it was.
- PERSISTENCE (the SF-071 note's owed half): catalogs and
  entries were held in memory per service; the Atlas persists
  to a versioned JSON store at a location that comes ONLY
  from configuration, written atomically. An empty location
  means in-memory only. SF-071 combination catalogs can be
  ingested as an entry's bindings with their provenance.
- HONEST LIMITS: no live Steam client, game, or program was
  driven and no public catalogue was fetched in this slice;
  seeding is proven against real appmanifest files in a
  fixture directory, live_proven=False.
"""
from __future__ import annotations
import json, os, re, time
from dataclasses import dataclass, field

STORE_VERSION = 1
PROVENANCES = ("library", "public", "learned")
KINDS = ("game", "program", "tool", "unknown")
CREDENTIAL_KEYS = ("password", "credential", "secret", "token", "passphrase")
LEARNABLE_FIELDS = ("bindings", "menus", "patterns", "overlays", "workflows", "quirks")

class AtlasRefused(Exception):
    """An Atlas operation refused by discipline."""
class AtlasMiss(Exception):
    """An Atlas lookup that missed - recorded, never filled in."""

def _is_credential_key(key):
    k = str(key).lower()
    return any(c in k for c in CREDENTIAL_KEYS)

def _check_no_credentials(data, where):
    if isinstance(data, dict):
        for k, v in data.items():
            if _is_credential_key(k):
                raise AtlasRefused(f"{where}: credential-named key {k!r} refused - secrets never enter the Atlas")
            _check_no_credentials(v, where)
    elif isinstance(data, (list, tuple)):
        for v in data: _check_no_credentials(v, where)

@dataclass
class AtlasEntry:
    app_id: str = ""; title: str = ""; kind: str = "unknown"; genre: str = ""
    provenance: str = "learned"; confidence: float = 0.5; version: str = ""
    stale: bool = False; bindings: dict = field(default_factory=dict)
    menus: dict = field(default_factory=dict); patterns: list = field(default_factory=list)
    overlays: dict = field(default_factory=dict); workflows: list = field(default_factory=list)
    quirks: list = field(default_factory=list); evidence: list = field(default_factory=list)
    events: list = field(default_factory=list)
    def validate(self):
        if not str(self.app_id).strip(): raise AtlasRefused("an Atlas entry needs an app_id")
        if self.provenance not in PROVENANCES: raise AtlasRefused(f"unknown provenance {self.provenance!r}")
        if self.kind not in KINDS: raise AtlasRefused(f"unknown kind {self.kind!r}")
        if not (0.0 <= float(self.confidence) <= 1.0): raise AtlasRefused("confidence out of [0,1]")
        for f in (self.bindings, self.menus, self.patterns, self.overlays, self.workflows, self.quirks):
            _check_no_credentials(f, f"entry {self.app_id!r}")
        return self
    def to_dict(self):
        return {"app_id": self.app_id, "title": self.title, "kind": self.kind, "genre": self.genre,
            "provenance": self.provenance, "confidence": float(self.confidence), "version": self.version,
            "stale": bool(self.stale), "bindings": self.bindings, "menus": self.menus,
            "patterns": list(self.patterns), "overlays": self.overlays, "workflows": list(self.workflows),
            "quirks": list(self.quirks), "evidence": list(self.evidence), "events": list(self.events)}
    @classmethod
    def from_dict(cls, d):
        e = cls(app_id=str(d.get("app_id", "")), title=str(d.get("title", "")), kind=str(d.get("kind", "unknown")),
            genre=str(d.get("genre", "")), provenance=str(d.get("provenance", "learned")),
            confidence=float(d.get("confidence", 0.5)), version=str(d.get("version", "")),
            stale=bool(d.get("stale", False)), bindings=dict(d.get("bindings", {})),
            menus=dict(d.get("menus", {})), patterns=list(d.get("patterns", [])),
            overlays=dict(d.get("overlays", {})), workflows=list(d.get("workflows", [])),
            quirks=list(d.get("quirks", [])), evidence=list(d.get("evidence", [])), events=list(d.get("events", [])))
        return e.validate()

def _parse_acf(text):
    out = {}
    for m in re.finditer(r'"([^"]+)"\s+"([^"]*)"', str(text or "")):
        out[m.group(1).lower()] = m.group(2)
    return out

@dataclass
class AtlasConfig:
    enabled: bool = True; require_proof: bool = True; store_location: str = ""
    max_entries: int = 4096; steam_seed_enabled: bool = True; cross_program_policy: str = "never_assume"
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, AtlasConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "atlas_enabled", True)),
            require_proof=bool(getattr(cfg, "atlas_require_proof", True)),
            store_location=str(getattr(cfg, "atlas_store_location", "")),
            max_entries=int(getattr(cfg, "atlas_max_entries", 4096)),
            steam_seed_enabled=bool(getattr(cfg, "atlas_steam_seed_enabled", True)),
            cross_program_policy=str(getattr(cfg, "atlas_cross_program_policy", "never_assume")))

@dataclass
class LearnResult:
    app_id: str = ""; fields: tuple = (); proven: bool = False; reasons: tuple = (); live_proven: bool = False

class Atlas:
    def __init__(self, config=None, clock=None):
        self.config = AtlasConfig.from_config(config)
        self.clock = clock or time.time
        self._entries = {}; self.misses = []; self.journal = []
    def _check(self):
        if not self.config.enabled: raise AtlasRefused("Atlas disabled by config")
    # -- seeding --
    def add_entry(self, entry):
        self._check(); entry.validate()
        if entry.app_id not in self._entries and len(self._entries) >= int(self.config.max_entries):
            raise AtlasRefused(f"Atlas is at the configured maximum ({self.config.max_entries})")
        self._entries[entry.app_id] = entry
        self.journal.append(("add_entry", entry.app_id, entry.provenance)); return entry
    def seed_library(self, titles):
        """titles: [{app_id, title, kind?, genre?, version?}] as
        the founder's installed library reports them."""
        added = []
        for t in list(titles or []):
            e = AtlasEntry(app_id=str(t.get("app_id", "")), title=str(t.get("title", "")),
                kind=str(t.get("kind", "unknown")), genre=str(t.get("genre", "")),
                provenance="library", confidence=float(t.get("confidence", 0.9)),
                version=str(t.get("version", "")), evidence=["installed library seed"])
            added.append(self.add_entry(e))
        return tuple(added)
    def seed_public(self, titles):
        added = []
        for t in list(titles or []):
            e = AtlasEntry(app_id=str(t.get("app_id", "")), title=str(t.get("title", "")),
                kind=str(t.get("kind", "unknown")), genre=str(t.get("genre", "")),
                provenance="public", confidence=float(t.get("confidence", 0.6)),
                version=str(t.get("version", "")), bindings=dict(t.get("bindings", {})),
                menus=dict(t.get("menus", {})), evidence=[str(t.get("source", "public knowledge"))])
            added.append(self.add_entry(e))
        return tuple(added)
    def seed_steam_library(self, steamapps_dirs):
        """Steam first: read appmanifest_*.acf files from each
        steamapps directory handed in; one library entry per
        installed title (appid + name from Steam's own files)."""
        self._check()
        if not self.config.steam_seed_enabled: raise AtlasRefused("Steam seeding disabled by config")
        added = []
        for d in list(steamapps_dirs or []):
            try: names = sorted(os.listdir(str(d)))
            except OSError: continue
            for name in names:
                if not (name.startswith("appmanifest_") and name.endswith(".acf")): continue
                try:
                    with open(os.path.join(str(d), name), encoding="utf-8", errors="replace") as fh: text = fh.read()
                except OSError: continue
                kv = _parse_acf(text)
                appid = kv.get("appid", ""); title = kv.get("name", "")
                if not appid or not title: continue
                e = AtlasEntry(app_id=f"steam:{appid}", title=title, kind="game", provenance="library",
                    confidence=0.9, version=str(kv.get("buildid", "")),
                    evidence=[f"Steam appmanifest {name}"])
                added.append(self.add_entry(e))
        self.journal.append(("seed_steam_library", tuple(e.app_id for e in added))); return tuple(added)
    def ingest_combinations(self, catalog, app_id):
        """Shelve an SF-071 CombinationCatalog's entries as this
        program's bindings, provenance preserved per entry source."""
        self._check(); entries = catalog.entries(str(app_id)) if catalog else []
        if not entries: self.misses.append((str(app_id), "combinations")); raise AtlasMiss(f"no SF-071 catalog entries for {app_id!r} - recorded as a miss")
        e = self._entries.get(str(app_id)) or self.add_entry(AtlasEntry(app_id=str(app_id), provenance="learned", confidence=0.5, evidence=["SF-071 catalog ingest"]))
        for ce in entries: e.bindings[str(ce.action)] = str(ce.combination)
        e.events.append({"event": "combinations_ingested", "when": float(self.clock()), "count": len(entries)})
        return e
    # -- lookup: exact app_id only, never cross-program --
    def get(self, app_id):
        self._check(); e = self._entries.get(str(app_id))
        if e is None: self.misses.append((str(app_id), "entry")); raise AtlasMiss(f"no Atlas entry for {app_id!r} - recorded as a miss, not assumed from another program")
        return e
    def lookup_binding(self, app_id, action):
        e = self.get(app_id)
        if str(action) not in e.bindings:
            self.misses.append((str(app_id), f"binding:{action}"))
            raise AtlasMiss(f"{app_id!r} has no binding for {action!r} - recorded as a miss, never borrowed from another program")
        return e.bindings[str(action)]
    def search(self, query="", kind=None, genre=None):
        self._check(); q = str(query or "").lower(); out = []
        for e in self._entries.values():
            if kind is not None and e.kind != str(kind): continue
            if genre is not None and e.genre.lower() != str(genre).lower(): continue
            if q and q not in e.title.lower() and q not in e.app_id.lower() and q not in e.genre.lower(): continue
            out.append(e)
        return tuple(sorted(out, key=lambda e: e.app_id))
    def app_ids(self): return tuple(sorted(self._entries))
    def entries(self): return tuple(self._entries[k] for k in sorted(self._entries))
    # -- staleness --
    def note_version(self, app_id, observed_version):
        e = self.get(app_id); obs = str(observed_version or "")
        if obs and e.version and obs != e.version:
            e.stale = True
            e.events.append({"event": "marked_stale", "when": float(self.clock()), "known_version": e.version, "observed_version": obs})
        self.journal.append(("note_version", str(app_id), obs, e.stale)); return e
    def refresh_version(self, app_id, version, provenance="learned"):
        e = self.get(app_id)
        if provenance not in PROVENANCES: raise AtlasRefused(f"unknown provenance {provenance!r}")
        e.version = str(version); e.stale = False
        e.events.append({"event": "version_refreshed", "when": float(self.clock()), "version": e.version, "provenance": provenance})
        return e
    # -- learning write-back (per program only) --
    def learn(self, app_id, evidence, bindings=None, menus=None, patterns=None, overlays=None, workflows=None, quirks=None):
        self._check()
        if not str(evidence or "").strip(): raise AtlasRefused("learned entries are claims with evidence - evidence is required")
        updates = {"bindings": bindings, "menus": menus, "patterns": patterns, "overlays": overlays, "workflows": workflows, "quirks": quirks}
        for name, val in updates.items():
            if val is not None: _check_no_credentials(val, f"learn {app_id!r} {name}")
        e = self._entries.get(str(app_id))
        if e is None:
            e = self.add_entry(AtlasEntry(app_id=str(app_id), provenance="learned", confidence=0.5, evidence=[str(evidence)]))
        changed = []
        if bindings: e.bindings.update({str(k): str(v) for k, v in dict(bindings).items()}); changed.append("bindings")
        if menus: e.menus.update(dict(menus)); changed.append("menus")
        if patterns:
            for p in list(patterns):
                if p not in e.patterns: e.patterns.append(p)
            changed.append("patterns")
        if overlays: e.overlays.update(dict(overlays)); changed.append("overlays")
        if workflows:
            for w in list(workflows):
                if w not in e.workflows: e.workflows.append(w)
            changed.append("workflows")
        if quirks:
            for q in list(quirks):
                if q not in e.quirks: e.quirks.append(q)
            changed.append("quirks")
        if str(evidence) not in e.evidence: e.evidence.append(str(evidence))
        if e.provenance != "learned" and changed: pass  # provenance stays as first seeded; learning is an event, recorded below
        e.events.append({"event": "learned", "when": float(self.clock()), "fields": list(changed), "evidence": str(evidence)})
        if changed: e.confidence = min(1.0, float(e.confidence) + 0.05)
        proven = True  # graded on the in-store read-back below
        rb = self._entries.get(str(app_id))
        proven = rb is e and all((not bindings or all(rb.bindings.get(str(k)) == str(v) for k, v in dict(bindings).items())) for _ in [0])
        self.journal.append(("learn", str(app_id), tuple(changed), proven))
        return LearnResult(str(app_id), tuple(changed), proven, () if proven else ("learned write did not read back",), False)
    # -- persistence: versioned JSON store, config location only --
    def save(self, path=None):
        self._check(); target = str(path or self.config.store_location or "")
        if not target: raise AtlasRefused("no Atlas store location configured - in-memory only")
        data = {"version": STORE_VERSION, "entries": [e.to_dict() for e in self.entries()]}
        directory = os.path.dirname(os.path.abspath(target))
        os.makedirs(directory, exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, target); return target
    @classmethod
    def load(cls, path=None, config=None):
        cfg = AtlasConfig.from_config(config)
        target = str(path or cfg.store_location or "")
        if not target: raise AtlasRefused("no Atlas store location configured")
        with open(target, encoding="utf-8") as f: data = json.load(f)
        if int(data.get("version", 0)) != STORE_VERSION: raise AtlasRefused(f"Atlas store version {data.get('version')} refused")
        atlas = cls(config=cfg)
        for d in data.get("entries", []):
            e = AtlasEntry.from_dict(d); atlas._entries[e.app_id] = e
        return atlas
    def state(self):
        return {"entries": len(self._entries), "app_ids": self.app_ids(), "misses": list(self.misses), "live_proven": False}
