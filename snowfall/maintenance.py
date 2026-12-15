"""Upgrade, rollback, and crash-recovery hardening (SF-047).

Clean-room, original code. Builds on shipped machinery without
duplication: SF-044 Installer (per-user install, ask-before-touch,
smoke battery, uninstall), SF-011 GrantStore (remember-grants with a
24h expiry from creation), SF-008 BrainSessionManager (journal,
snapshot, resume-as-new recovery, gate-only reproposal).

Upgrade: an in-place upgrade replaces ONLY the program tree. User
state - the config file, the persisted grants, and every journal -
is hashed into a manifest before the upgrade and must hash identical
after it; the upgrade reports state_preserved from that comparison,
never from its own intentions. Grants are persisted to disk by
PersistentGrantStore with their ORIGINAL creation time, so an
upgrade never extends a grant: its expiry (creation + the SF-011
24h cap) survives byte-for-byte, and a grant already past expiry is
dropped on load, not revived.

A running session is never restarted by an upgrade: if a SnowFall
brain/client process is alive, the new build is staged, recorded as
pending, and applied on next launch (apply_pending_upgrade, called
when no session is running). The live program tree is untouched
while the session runs.

Rollback: the previous program tree is kept beside the install at
upgrade time. Rollback swaps it back in (the displaced current tree
becomes the new "previous", so a rollback can itself be undone),
touches no user state, and the same state stays readable on the
older build - the battery proves it by loading the config, reloading
the grants, and running the SF-044 smoke battery on the rolled-back
tree.

Crash recovery: killing the brain or the client mid-task leaves the
SF-008 snapshot unclean (clean_end False). recover() reads the
SF-008 recovery summary (task, request, last completed action),
starts a NEW session linked to the crashed one, and re-proposes any
uncompleted irreversible action through Hugr Gate only
(requires_gate True, replayed False, executed count zero) - in
every repetition. An action that was mid-confirmation at the crash
is exactly such an action: it is re-proposed, never replayed, and
never treated as approved.

No address is hardcoded anywhere in this module; endpoints remain
config/env only through the shipped Config/Installer paths.

HONEST LIVE GAP: no live Wayland seat, resident Hugr Gate, or real
desktop was attached to the detached build run, so live_proven is
False in every record. PROVEN headless: upgrade state preservation
(config/grants/journals byte-identical, grant expiries intact),
deferred upgrade past a real running brain process, rollback with
state readable + smoke green on the older build, and crash recovery
for brain and client kills, mid-task and mid-confirmation, repeated.
STILL OWED: an upgrade/rollback/crash cycle on a live seat against
the user's real installation.
"""
from __future__ import annotations
import hashlib, json, re, shutil, time
from pathlib import Path
from snowfall.installer import Installer
from snowfall.brain.confirmations import Grant, GrantStore, MAX_GRANT_AGE_S
from snowfall.brain.session import BrainSessionManager

_VERSION_RE = re.compile(r'__version__\s*=\s*"([^"]+)"')
PENDING_DIRNAME = "pending-source"


def tree_version(root):
    """Version string of a source root or installed prefix, or ''."""
    init = Path(root) / "snowfall" / "__init__.py"
    if not init.is_file():
        return ""
    m = _VERSION_RE.search(init.read_text(encoding="utf-8", errors="ignore"))
    return m.group(1) if m else ""


def grant_expiry(grant):
    """The SF-011 expiry of a grant: creation + the 24h cap. An
    upgrade never moves this; it is derived from created_wall only."""
    return float(grant.created_wall) + MAX_GRANT_AGE_S


class PersistentGrantStore:
    """On-disk preservation for SF-011 remember-grants.

    save() writes every live grant with its original created_wall;
    load() restores grants with that same created_wall (expiry
    intact), dropping - and counting - any grant whose expiry has
    already passed. Loading never refreshes a creation time.
    """

    def __init__(self, path):
        self.path = Path(path)

    def save(self, store: GrantStore):
        records = []
        for g in store.grants.values():
            records.append({"final_class": g.final_class, "application": g.application,
                            "counterpart": g.counterpart, "amount_ceiling": g.amount_ceiling,
                            "currency": g.currency, "created_wall": float(g.created_wall),
                            "session_id": g.session_id, "expires_wall": grant_expiry(g)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"grants": records}, indent=2, sort_keys=True), encoding="utf-8")
        return {"saved": len(records), "path": str(self.path)}

    def load(self, now=None):
        store = GrantStore()
        dropped = 0
        if self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            now = float(now if now is not None else time.time())
            for rec in data.get("grants", []):
                g = Grant(rec["final_class"], rec.get("application", ""), rec.get("counterpart", ""),
                          float(rec["amount_ceiling"]) if rec.get("amount_ceiling") is not None else None,
                          rec.get("currency", ""), float(rec.get("created_wall", 0.0)),
                          rec.get("session_id", ""))
                if now - g.created_wall >= MAX_GRANT_AGE_S:
                    dropped += 1
                    continue
                store.grants[g.key()] = g
        return store, {"loaded": len(store.grants), "dropped_expired": dropped}


class Maintenance:
    """Upgrade / rollback / pending-upgrade machinery over one home."""

    def __init__(self, home, source_root=None, desktop_env="gnome"):
        self.installer = Installer(home, source_root=source_root, desktop_env=desktop_env)
        self.home = self.installer.home
        self.data_home = self.installer.data_home
        self.config_home = self.installer.config_home
        self.state_home = self.installer.state_home
        self.previous_prefix = self.data_home / "snowfall-previous"
        self.record_path = self.config_home / "snowfall" / "maintenance-record.json"
        self.grants_path = self.config_home / "snowfall" / "grants.json"
        self.pending_source = self.config_home / "snowfall" / PENDING_DIRNAME

    # ---- user-state manifest: config, grants, journals ----
    def _state_files(self):
        files = []
        cfg_dir = self.config_home / "snowfall"
        for name in ("config.toml", "grants.json"):
            p = cfg_dir / name
            if p.is_file():
                files.append(p)
        for base in (self.state_home / "snowfall", cfg_dir / "journal", cfg_dir / "ledger",
                     self.state_home / "snowfall" / "journal", self.state_home / "snowfall" / "ledger"):
            if base.is_dir():
                files.extend(sorted(p for p in base.rglob("*") if p.is_file()))
        return sorted(set(files))

    def state_manifest(self):
        out = {}
        for p in self._state_files():
            try:
                blob = p.read_bytes()
            except OSError:
                continue
            out[str(p)] = {"sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}
        return out

    # ---- session liveness: a real process signal, never a guess ----
    def session_running(self):
        return bool(self.installer._snowfall_pids())

    def _read_record(self):
        if self.record_path.is_file():
            try:
                return json.loads(self.record_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _write_record(self, record):
        self.record_path.parent.mkdir(parents=True, exist_ok=True)
        self.record_path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")

    # ---- upgrade ----
    def upgrade(self, new_source_root, approve=None, portal_backend_available=True):
        approve = approve or (lambda touch: True)
        new_version = tree_version(new_source_root)
        before = self.state_manifest()
        current_version = tree_version(self.installer.prefix)
        if self.session_running():
            # Never restart a running session: stage the new build and
            # apply it on next launch. The live tree is not touched.
            if self.pending_source.exists():
                shutil.rmtree(self.pending_source)
            shutil.copytree(new_source_root, self.pending_source,
                            ignore=shutil.ignore_patterns("__pycache__", ".git"))
            record = self._read_record()
            record["pending_version"] = new_version
            record["current_version"] = current_version
            self._write_record(record)
            after = self.state_manifest()
            return {"upgraded": False, "deferred": True, "applies_on_next_launch": True,
                    "running_session_untouched": tree_version(self.installer.prefix) == current_version,
                    "current_version": current_version, "pending_version": new_version,
                    "state_preserved": before == after, "live_proven": False}
        return self._install_from(Path(new_source_root), new_version, before, approve, portal_backend_available)

    def _install_from(self, source_root, new_version, manifest_before, approve, portal_backend_available):
        current_version = tree_version(self.installer.prefix)
        prefix = self.installer.prefix
        if prefix.exists():
            if self.previous_prefix.exists():
                shutil.rmtree(self.previous_prefix)
            shutil.copytree(prefix, self.previous_prefix)
        inst = Installer(self.home, source_root=source_root, desktop_env=self.installer.desktop_env)
        res = inst.install(approve=approve, portal_backend_available=portal_backend_available)
        if not res.get("installed"):
            return {"upgraded": False, "deferred": False, "reason": res.get("reason", "install_refused"),
                    "install": res, "current_version": current_version, "live_proven": False}
        after = self.state_manifest()
        record = self._read_record()
        history = record.get("history", [])
        history.append({"action": "upgrade", "from": current_version, "to": new_version,
                        "state_preserved": manifest_before == after})
        record.update({"current_version": new_version, "previous_version": current_version,
                       "history": history})
        record.pop("pending_version", None)
        self._write_record(record)
        if self.pending_source.exists():
            shutil.rmtree(self.pending_source)
        return {"upgraded": True, "deferred": False, "version_before": current_version,
                "version_after": new_version, "state_preserved": manifest_before == after,
                "manifest_entries": len(after), "live_proven": False}

    def apply_pending_upgrade(self, approve=None, portal_backend_available=True):
        approve = approve or (lambda touch: True)
        if not self.pending_source.is_dir():
            return {"applied": False, "reason": "no_pending_upgrade", "live_proven": False}
        if self.session_running():
            return {"applied": False, "deferred": True, "applies_on_next_launch": True,
                    "reason": "session_still_running", "live_proven": False}
        before = self.state_manifest()
        res = self._install_from(self.pending_source, tree_version(self.pending_source),
                                 before, approve, portal_backend_available)
        res["applied"] = bool(res.get("upgraded"))
        return res

    # ---- rollback ----
    def rollback(self):
        if not self.previous_prefix.is_dir():
            return {"rolled_back": False, "reason": "no_previous_version", "live_proven": False}
        before = self.state_manifest()
        current_version = tree_version(self.installer.prefix)
        previous_version = tree_version(self.previous_prefix)
        swap = self.data_home / "snowfall-rollback-swap"
        if swap.exists():
            shutil.rmtree(swap)
        prefix = self.installer.prefix
        if prefix.exists():
            shutil.copytree(prefix, swap)
            shutil.rmtree(prefix)
        shutil.copytree(self.previous_prefix, prefix)
        shutil.rmtree(self.previous_prefix)
        if swap.exists():
            shutil.copytree(swap, self.previous_prefix)
            shutil.rmtree(swap)
        after = self.state_manifest()
        record = self._read_record()
        history = record.get("history", [])
        history.append({"action": "rollback", "from": current_version, "to": previous_version,
                        "state_preserved": before == after})
        record.update({"current_version": previous_version, "previous_version": current_version,
                       "history": history})
        self._write_record(record)
        return {"rolled_back": True, "version_before": current_version,
                "version_after": tree_version(prefix), "state_preserved": before == after,
                "live_proven": False}

    def smoke(self, **kw):
        return self.installer.smoke(**kw)


def recover(state_dir, journal_path=None, crashed_side="brain"):
    """Crash recovery over an unclean SF-008 snapshot.

    Returns the recovery offer: the summary (task + last completed
    action), a NEW session linked to the crashed one, and the
    gate-only reproposals for uncompleted irreversible actions.
    Nothing is replayed and nothing is executed here.
    """
    mgr = BrainSessionManager(state_dir=Path(state_dir), journal_path=journal_path)
    summary = mgr.recovery_summary()
    if summary is None:
        return {"recovered": False, "crashed_side": str(crashed_side),
                "reason": "no_unclean_snapshot", "live_proven": False}
    reproposals = mgr.repropose_uncompleted(summary)
    new_session_id = mgr.start_session("recovery-client", "",
                                       previous_session_id=summary.previous_session_id)
    return {"recovered": True, "crashed_side": str(crashed_side),
            "summary": summary.to_dict(), "new_session_id": new_session_id,
            "linked_session_id": mgr.previous_session_id,
            "link_ok": mgr.previous_session_id == summary.previous_session_id,
            "reproposals": reproposals,
            "replayed": any(r.get("replayed") for r in reproposals),
            "executed_count": 0, "live_proven": False}
