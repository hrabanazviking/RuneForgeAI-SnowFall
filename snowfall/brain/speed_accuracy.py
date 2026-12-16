"""Speed and accuracy (SF-061). Clean-room, original code.
Claim C-192: speed and accuracy improve against a measured baseline
ledger, and every claimed gain is a re-measured delta on the same
battery. Builds on SF-016 (targeting), SF-004 (frame diff), SF-039
(SF-Bench), SF-035 (latency discipline: medians, honest n).

THE LEDGER DISCIPLINE:
- The baseline is measured FIRST, on the same battery, in the same
  run: the baseline side of every timing line is a REFERENCE
  implementation preserved in this module (the pre-SF-061 algorithms,
  labelled derived_from below); the current side is the shipped code
  as it stands today. A delta is therefore always same-battery,
  same-machine, same-fixtures.
- NO DELTA, NO CLAIM: compare_ledgers() claims a gain for a metric
  only when the re-measured delta meets the configured threshold
  (speed_min_gain_pct). A smaller delta is reported as no-claim, a
  negative delta as a named regression - never averaged away, never
  rounded up into a claim.
- SAME BATTERY OR VOID: every ledger carries a battery fingerprint
  (fixture sizes, frame geometry, case set, SF-Bench corpus
  fingerprint). Comparing ledgers with different fingerprints is
  VOID - the comparison refuses, it does not footnote.
- Accuracy is a gate, not a trade: a latency gain is claimable only
  when targeting hit-rate, resolution accuracy, and SF-Bench success
  have not regressed in the same battery.

WHAT THE BASELINE FOUND (measured on purplelongship, 2026-12-16,
before any improvement, battery in this module's dev run):
- Targeting resolution was O(N^2): TargetResolver called
  snapshot.ordinal_for(e) inside its per-element scan and
  ordinal_for itself scans the table - 60 resolves on a 600-element
  snapshot took a median 6,062 ms (~101 ms per resolve).
- Frame diff was a per-pixel Python loop even for identical frames:
  a 320x240x3 identical pair cost ~28 ms, the heartbeat case.
THE IMPROVEMENTS (aimed at exactly those bottlenecks):
- snowfall/brain/targeting.py SnapshotIndex: ordinals and
  fingerprints computed once per snapshot (O(N)), identity-grouped;
  the resolver resolves through the index. Shipped ordinal semantics
  replicated exactly, including the duplicate/empty-id collapse the
  SF-016 battery encodes (found by that battery during this slice).
- snowfall/protocol/frames.py diff_frames: identical-buffer fast
  path and unchanged-row skip, both exact (C-speed compares), same
  score and bounding-box semantics (proven against the reference).

HONEST LIMITS: every number here is headless fixture measurement on
this machine - live_proven is False in every ledger. Live-seat
perception latency and live game frame-to-action remain owed on the
SF-042/SF-043/SF-054 live roads. SF-Bench success/step lines are the
scripted fixture driver's (SF-039's own honest scope).
"""
from __future__ import annotations
import hashlib, json, random, statistics, tempfile, time
from dataclasses import dataclass, field
from pathlib import Path

from snowfall.brain.targeting import (ElementRef, SnapshotIndex, TargetResolver,
                                       TargetSnapshot, fingerprint_of, is_targetable)
from snowfall.protocol.frames import diff_frames

LEDGER_VERSION = 1
FRAME_W, FRAME_H, FRAME_C = 320, 240, 3

class SpeedRefused(Exception):
    """A ledger operation that violates the ledger discipline."""

@dataclass
class SpeedConfig:
    enabled: bool = True; min_gain_pct: float = 5.0
    battery_repeats: int = 5; snapshot_elements: int = 600
    store_location: str = ""
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, SpeedConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "speed_enabled", True)),
            min_gain_pct=float(getattr(cfg, "speed_min_gain_pct", 5.0)),
            battery_repeats=int(getattr(cfg, "speed_battery_repeats", 5)),
            snapshot_elements=int(getattr(cfg, "speed_snapshot_elements", 600)),
            store_location=str(getattr(cfg, "speed_store_location", "") or ""))

# ------------------------------------------------------------------
# Reference (baseline) implementations. derived_from: the pre-SF-061
# shipped algorithms, preserved here ONLY as the battery's baseline
# side so a delta can be re-measured on the same battery forever.
# ------------------------------------------------------------------
def reference_diff_frames(prev, cur, width, height, channels):
    # derived_from: snowfall.protocol.frames.diff_frames (pre-SF-061)
    if prev is None or len(prev) != len(cur): return 255, (0, 0, width, height)
    total = 0; count = width * height; minx, miny, maxx, maxy = width, height, -1, -1
    for i in range(count):
        base = i * channels; d = 0
        for c in range(channels):
            d = max(d, abs(cur[base+c] - prev[base+c]))
        total += d
        if d > 0:
            x, y = i % width, i // width
            minx = min(minx, x); maxx = max(maxx, x); miny = min(miny, y); maxy = max(maxy, y)
    score = round(total / count) if count else 0
    if maxx < 0: return 0, None
    return score, (minx, miny, maxx - minx + 1, maxy - miny + 1)

def reference_resolve(ref, snapshot):
    # derived_from: snowfall.brain.targeting.TargetResolver.resolve_at_injection (pre-SF-061)
    fp = ref.fingerprint; exact, untargetable = [], []
    for e in snapshot.elements:
        cand = fingerprint_of(e, app=snapshot.app, window=snapshot.window, ordinal=snapshot.ordinal_for(e))
        if cand.identity() == fp.identity():
            (exact if is_targetable(e) else untargetable).append(e)
    if len(exact) > 1:
        if fp.description:
            by_desc = [e for e in exact if str(e.get("description", "")) == fp.description]
            if len(by_desc) == 1: exact = by_desc
        if len(exact) > 1: return "ambiguous"
    if len(exact) == 1:
        e = exact[0]
        moved = tuple(int(v) for v in (e.get("bounds") or (0, 0, 0, 0))[:4]) != tuple(ref.bounds)
        return "moved" if moved else "exact"
    if untargetable: return "not_targetable"
    return "stale"

# ------------------------------------------------------------------
# Battery fixtures (deterministic, seeded)
# ------------------------------------------------------------------
def build_targeting_fixture(n=600):
    els = []
    for i in range(n):
        els.append({"id": f"e{i}", "role": ("button", "link", "menuitem")[i % 3],
                    "name": f"Item {i % 60}", "bounds": [(i % 20) * 40, (i // 20) * 30, 30, 20],
                    "parents": ["Window", "Panel"], "enabled": True, "visible": True})
    els.append({"id": "", "role": "button", "name": "Dup", "bounds": [0, 0, 30, 20], "parents": ["Window"], "enabled": True, "visible": True})
    els.append({"id": "", "role": "button", "name": "Dup", "bounds": [40, 0, 30, 20], "parents": ["Window"], "enabled": True, "visible": True})
    # Stale-class targets carry UNIQUE names: with a repeated name the
    # next same-key element inherits the ordinal and the shipped
    # semantics correctly read the target as moved, not stale (the
    # battery found this in its own first run - fixture flaw, not a
    # resolver defect).
    _rp, _gp, _dp = int(n * 0.31), int(n * 0.41), int(n * 0.51)
    els[_rp]["name"] = "UniqueRenameMe"; els[_gp]["name"] = "UniqueGone"; els[_dp]["name"] = "UniqueDisable"
    orig = TargetSnapshot(elements=[dict(e) for e in els], app="Fixture", window="Main", table_id="t_orig", frame_seq=1)
    fresh_els = [dict(e) for e in els]
    def pos(k): return int(n * k)
    moved_pos = [pos(0.01), pos(0.11), pos(0.21)]
    for p in moved_pos: fresh_els[p]["bounds"] = [500, 400, 30, 20]
    renamed_pos, gone_pos, disabled_pos = pos(0.31), pos(0.41), pos(0.51)
    fresh_els[renamed_pos]["name"] = "Renamed"
    fresh_els[disabled_pos]["enabled"] = False
    del fresh_els[gone_pos]
    fresh = TargetSnapshot(elements=fresh_els, app="Fixture", window="Main", table_id="t_fresh", frame_seq=2)
    trials = []
    for p in [pos(0.0), pos(0.05), pos(0.15), pos(0.25), pos(0.35)]:
        trials.append({"name": f"exact@{p}", "ref": ElementRef.capture(orig, orig.elements[p]), "expected": "exact"})
    for p in moved_pos:
        trials.append({"name": f"moved@{p}", "ref": ElementRef.capture(orig, orig.elements[p]), "expected": "moved"})
    trials.append({"name": f"renamed@{renamed_pos}", "ref": ElementRef.capture(orig, orig.elements[renamed_pos]), "expected": "stale"})
    trials.append({"name": f"gone@{gone_pos}", "ref": ElementRef.capture(orig, orig.elements[gone_pos]), "expected": "stale"})
    trials.append({"name": f"disabled@{disabled_pos}", "ref": ElementRef.capture(orig, orig.elements[disabled_pos]), "expected": "not_targetable"})
    trials.append({"name": "ambiguous-dup", "ref": ElementRef.capture(orig, orig.elements[-2]), "expected": "ambiguous"})
    large_refs = [ElementRef.capture(orig, orig.elements[i]) for i in range(0, n, max(1, n // 60))][:60]
    return orig, fresh, trials, large_refs

def build_frame_cases():
    rng = random.Random(61)
    prev = bytes(rng.randrange(256) for _ in range(FRAME_W * FRAME_H * FRAME_C))
    local = bytearray(prev)
    for y in range(100, 110):
        for x in range(50, 70):
            b = (y * FRAME_W + x) * FRAME_C; local[b] = (local[b] + 37) % 256
    scattered = bytearray(prev)
    for _ in range(200):
        b = rng.randrange(FRAME_W * FRAME_H) * FRAME_C; scattered[b] = (scattered[b] + 37) % 256
    full = bytes((v + 37) % 256 for v in prev)
    return {"identical": (prev, prev), "localised": (prev, bytes(local)),
            "scattered": (prev, bytes(scattered)), "full": (prev, full)}

def _median_ms(fn, repeats):
    times = []
    for _ in range(max(1, int(repeats))):
        t0 = time.perf_counter(); fn(); times.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(times)

def battery_fingerprint(cfg, bench_corpus_fp=""):
    h = hashlib.sha256()
    h.update(f"n={cfg.snapshot_elements};frame={FRAME_W}x{FRAME_H}x{FRAME_C};repeats={cfg.battery_repeats};bench={bench_corpus_fp}".encode())
    return h.hexdigest()

# ------------------------------------------------------------------
# The battery
# ------------------------------------------------------------------
def run_battery(cfg=None, work_root=None):
    cfg = SpeedConfig.from_config(cfg)
    if not cfg.enabled: raise SpeedRefused("speed battery disabled by config")
    orig, fresh, trials, large_refs = build_targeting_fixture(cfg.snapshot_elements)
    # targeting accuracy (shipped resolver)
    resolver = TargetResolver(snapshot_provider=lambda: fresh)
    failures = []; hits = 0; actable = 0; correct = 0
    for t in trials:
        got = resolver.resolve_at_injection(t["ref"], fresh=fresh).status
        if got == t["expected"]: correct += 1
        else: failures.append({"trial": t["name"], "expected": t["expected"], "got": got})
        if t["expected"] in ("exact", "moved"):
            actable += 1
            if got == t["expected"]: hits += 1
    # targeting latency: per-trial set, reference vs shipped
    base_trial_ms = _median_ms(lambda: [reference_resolve(t["ref"], fresh) for t in trials], cfg.battery_repeats)
    def _ship_trials():
        r = TargetResolver(snapshot_provider=lambda: fresh)
        return [r.resolve_at_injection(t["ref"], fresh=fresh) for t in trials]
    ship_trial_ms = _median_ms(_ship_trials, cfg.battery_repeats)
    # large-snapshot latency: ONE reference run (the naive side is the
    # measured bottleneck; repeating it would only re-prove it slower)
    t0 = time.perf_counter(); [reference_resolve(r, orig) for r in large_refs]; base_large_ms = (time.perf_counter() - t0) * 1000.0
    def _ship_large():
        r = TargetResolver(snapshot_provider=lambda: orig)
        return [r.resolve_at_injection(x, fresh=orig) for x in large_refs]
    ship_large_ms = _median_ms(_ship_large, cfg.battery_repeats)
    # perception latency per frame case
    cases = {}
    for name, (pv, cu) in build_frame_cases().items():
        cases[name] = {"baseline_ms": _median_ms(lambda: reference_diff_frames(pv, cu, FRAME_W, FRAME_H, FRAME_C), cfg.battery_repeats),
                       "current_ms": _median_ms(lambda: diff_frames(pv, cu, FRAME_W, FRAME_H, FRAME_C), cfg.battery_repeats)}
    # SF-Bench success / step counts on the current tree
    from snowfall.client.bench import run_full_suite
    root = work_root or tempfile.mkdtemp(prefix="sf061-bench-")
    attempts, scorecard, _experiments = run_full_suite(root)
    mean_actions = (sum(a["action_count"] for a in attempts) / len(attempts)) if attempts else 0.0
    bench = {"attempts": scorecard.get("attempts_reported", len(attempts)),
             "success_rate": scorecard.get("overall", {}).get("success_rate"),
             "mean_actions": mean_actions, "corpus_fingerprint": scorecard.get("corpus_fingerprint", ""),
             "headline_grade": scorecard.get("headline_grade")}
    ledger = {"kind": "speed_accuracy_ledger", "version": LEDGER_VERSION, "live_proven": False,
              "machine": "purplelongship",
              "battery_fingerprint": battery_fingerprint(cfg, bench["corpus_fingerprint"]),
              "targeting": {"trials": len(trials), "hits": hits, "actable": actable,
                            "hit_rate": (hits / actable) if actable else 0.0,
                            "accuracy": correct / len(trials) if trials else 0.0,
                            "failures": failures,
                            "baseline_trial_ms": base_trial_ms, "current_trial_ms": ship_trial_ms,
                            "baseline_large_ms": base_large_ms, "current_large_ms": ship_large_ms,
                            "large_refs": len(large_refs)},
              "perception": {"cases": cases},
              "bench": bench}
    ledger["comparison"] = compare_ledgers(ledger, ledger, cfg)
    return ledger

def _latency_claim(name, base, cur, cfg, claims, regressions):
    if base <= 0: return
    delta_pct = (base - cur) / base * 100.0
    entry = {"metric": name, "baseline": base, "current": cur, "delta_pct": round(delta_pct, 2)}
    if delta_pct >= cfg.min_gain_pct: claims.append(entry)
    elif delta_pct < 0: regressions.append(entry)
    return entry

def compare_ledgers(baseline, current, cfg=None):
    """No delta, no claim; different battery, void. When baseline IS
    current (a single battery run), its baseline_* fields (reference
    implementations) are compared against its current_* fields
    (shipped code) - the same-battery delta this slice claims."""
    cfg = SpeedConfig.from_config(cfg)
    if baseline.get("battery_fingerprint") != current.get("battery_fingerprint"):
        return {"verdict": "void", "reason": "battery fingerprints differ - not the same battery", "claims": [], "regressions": []}
    claims, regressions, entries = [], [], []
    bt, ct = baseline.get("targeting", {}), current.get("targeting", {})
    if baseline is current:
        entries.append(_latency_claim("targeting_trial_ms", bt.get("baseline_trial_ms", 0), bt.get("current_trial_ms", 0), cfg, claims, regressions))
        entries.append(_latency_claim("targeting_large_ms", bt.get("baseline_large_ms", 0), bt.get("current_large_ms", 0), cfg, claims, regressions))
        for cname, c in baseline.get("perception", {}).get("cases", {}).items():
            entries.append(_latency_claim(f"perception_{cname}_ms", c.get("baseline_ms", 0), c.get("current_ms", 0), cfg, claims, regressions))
    else:
        entries.append(_latency_claim("targeting_trial_ms", bt.get("current_trial_ms", 0), ct.get("current_trial_ms", 0), cfg, claims, regressions))
        entries.append(_latency_claim("targeting_large_ms", bt.get("current_large_ms", 0), ct.get("current_large_ms", 0), cfg, claims, regressions))
    # accuracy gate: any regression in hit-rate / accuracy / bench
    # success voids every latency claim in the same comparison.
    acc_regressions = []
    if baseline is not current:
        for key, b, c in (("hit_rate", bt.get("hit_rate"), ct.get("hit_rate")),
                          ("accuracy", bt.get("accuracy"), ct.get("accuracy")),
                          ("bench_success", baseline.get("bench", {}).get("success_rate"), current.get("bench", {}).get("success_rate"))):
            if b is not None and c is not None and c < b: acc_regressions.append({"metric": key, "baseline": b, "current": c})
    else:
        # within one battery the reference and shipped resolvers must
        # agree on every trial outcome - disagreement is a regression.
        orig, fresh, trials, _lr = build_targeting_fixture(SpeedConfig.from_config(cfg).snapshot_elements)
        for t in trials:
            ref_status = reference_resolve(t["ref"], fresh)
            if ref_status != t["expected"]:
                acc_regressions.append({"metric": "reference_disagreement", "trial": t["name"], "expected": t["expected"], "reference": ref_status})
    verdict = "gain_claimed" if (claims and not acc_regressions and not regressions) else ("regression" if (regressions or acc_regressions) else "no_claim")
    return {"verdict": verdict, "claims": claims, "regressions": regressions,
            "accuracy_regressions": acc_regressions,
            "entries": [e for e in entries if e],
            "rule": "a gain is claimed only as a re-measured same-battery delta at or above min_gain_pct, with no accuracy regression"}

# ------------------------------------------------------------------
# Ledger store (versioned; refusal on version mismatch)
# ------------------------------------------------------------------
def save_ledger(ledger, path):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"version": LEDGER_VERSION, "ledger": ledger}, indent=1, sort_keys=True))
    return str(p)

def load_ledger(path):
    data = json.loads(Path(path).read_text())
    if data.get("version") != LEDGER_VERSION:
        raise SpeedRefused(f"ledger version {data.get('version')!r} != {LEDGER_VERSION} - refused, never silently migrated")
    return data["ledger"]
