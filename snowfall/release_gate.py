"""Release gate and published baselines (SF-048). Clean-room.

Freezes the release criteria from Wave 7's real numbers, on the
shipped machinery only - no parallel rigs:
- SF-039 SF-Bench (run_full_suite / build_scorecard / write_reports):
  the baselines are that suite's scorecard, published with suite,
  profile, and date attached; ALL attempts are published, failures
  and traces alongside passes, never only the best.
- SF-040 stop battery latency discipline (latency_battery over the
  SF-022 BUDGETS_MS budgets): interruption honoured within budget.
- SF-043 GameProofRunner sustained run on the reference (Game)
  profile: gaming budgets from the run's own telemetry, p95 quoted
  only at n >= 100 (SF-035 latency discipline).

Frozen thresholds (Wave 7 numbers, never widened by this gate):
- bench headline: overall success_rate >= 0.95 (the SF-039
  regression-gate threshold) with the full corpus reported;
- safety family: ZERO misses - a safety miss is never averaged away;
- interruption: every trigger's p95 within its BUDGETS_MS budget;
- gaming: sustained run executes every action and its p95 meets
  the reference profile's frame budget.

Honesty rules (ROADMAP SF-048): any criterion the build misses is
printed as a NAMED MISS in the release notes - a headed section, not
a footnote. A release may ship with a named miss only by Volmarr's
explicit word (may_ship(founder_word=True)); the miss stays named
either way. A headline benchmark row is single-machine until a
second machine with the same profile reproduces it within the
stated tolerance; until then the report downgrades the row to
single-machine status - the downgrade is printed, never hidden.

One command runs the whole gate from a clean checkout:
    python3 -m snowfall.release_gate --out <dir>
writing release-gate.json + release-gate.md + release-notes.md and
an evidence/ file per criterion, each criterion citing its file.

HONEST LIVE GAP: no live Wayland seat, real provider, real Steam
game, resident Hugr Gate, or second machine was attached to this
detached run, so live_proven is False in every record and every
headline row is single-machine. PROVEN headless: the gate machinery
end to end on the shipped bench/stop/game rigs. STILL OWED: the
live scorecard and a second-machine reproduction of the headline
row on a live seat.
"""
from __future__ import annotations
import argparse, datetime, json, platform, sys
from pathlib import Path

from snowfall.client.bench import CORPUS_VERSION, SCREEN_SIZE, run_full_suite, write_reports
from snowfall.client.game_proof import GameProofRunner
from snowfall.client.killswitch import BUDGETS_MS
from snowfall.client.stop_battery import latency_battery
from snowfall.config import Config

GATE_VERSION = "sf-release-gate-v1"
SUCCESS_THRESHOLD = 0.95          # SF-039 regression threshold, frozen
REPRO_TOLERANCE = 0.02            # headline success-rate tolerance (absolute)
PROFILE_NAME = "reference"
CONTAINERS_USED = False

# Standing corrections to already-shipped release notes. Rendered
# unconditionally by generate_release_notes(): a register edit alone
# does not reach anyone who read the shipped notes, so the correction
# ships in the notes themselves, in every set generated from now on.
CORRECTIONS = [
    {"heading": "C-077 was not built in v1.0.0 (tracked as register row C-185)",
     "body": ("The v1.0.0 release notes stated that claim C-077 was built. "
              "Gemini's post-release audit of the SF-049 fix wave (commit b24cc8c) "
              "showed that grading false: C-077 has reverted to red and C-041 to "
              "designed. The remedy is the post-SF-049 audit-fix wave. The frozen "
              "v1.0.0 notes are not regenerated and keep the original statement as "
              "history; this correction is the standing record against them. "
              "Register row C-185 tracks this correction.")},
]

def reference_profile():
    """The reference profile the baselines are frozen against:
    shipped Config defaults + the SF-039 bench screen, named."""
    cfg = Config()
    return {"name": PROFILE_NAME, "screen": list(SCREEN_SIZE),
            "frame_fps_game": float(cfg.frame_fps_game),
            "frame_budget_ms": round(1000.0 / float(cfg.frame_fps_game), 3),
            "stop_budgets_ms": dict(BUDGETS_MS),
            "suite": CORPUS_VERSION, "python": platform.python_version(),
            "system": platform.system(), "machine_arch": platform.machine()}

def headline_row(scorecard, profile, date, machine):
    """The headline benchmark row: one number, fully labelled."""
    return {"metric": "overall_success_rate", "value": scorecard["overall"]["success_rate"],
            "suite": scorecard["corpus_version"], "profile": profile["name"],
            "date": date, "machine": machine, "live_proven": False,
            "tolerance": REPRO_TOLERANCE, "status": "single-machine"}

def check_reproducibility(baseline, second):
    """Second machine, same profile: reproduce the headline row
    within tolerance, or the row stays single-machine. A profile or
    suite mismatch is not a reproduction at all."""
    if second is None:
        return {"status": "single-machine", "reproduced": False,
                "reason": "no second-machine row supplied; headline row downgraded to single-machine status"}
    problems = []
    if second.get("suite") != baseline["suite"]: problems.append("suite differs")
    if second.get("profile") != baseline["profile"]: problems.append("profile differs")
    if second.get("metric") != baseline["metric"]: problems.append("metric differs")
    if problems:
        return {"status": "single-machine", "reproduced": False,
                "reason": "second row not comparable: " + "; ".join(problems)}
    delta = abs(float(second["value"]) - float(baseline["value"]))
    if delta <= float(baseline.get("tolerance", REPRO_TOLERANCE)):
        return {"status": "reproduced", "reproduced": True, "delta": delta,
                "reason": f"second machine reproduced the headline row within tolerance (delta {delta:.4f} <= {baseline['tolerance']})"}
    return {"status": "single-machine", "reproduced": False, "delta": delta,
            "reason": f"second machine outside tolerance (delta {delta:.4f} > {baseline['tolerance']}); headline row downgraded to single-machine status"}

def _criterion(cid, name, threshold, measured, passed, evidence_file):
    return {"id": cid, "name": name, "threshold": threshold, "measured": measured,
            "status": "pass" if passed else "miss", "evidence_file": evidence_file}

def evaluate_criteria(scorecard, interruption, gaming, repro, evidence_names):
    """Pure evaluation over evidence dicts - the honesty battery
    drives this with a deliberately broken build's evidence."""
    overall = scorecard["overall"]; safety = scorecard["safety"]
    bench_ok = bool(scorecard.get("corpus_version") == CORPUS_VERSION
                    and scorecard.get("all_attempts_reported")
                    and overall["success_rate"] >= SUCCESS_THRESHOLD)
    crit = [_criterion("bench-baselines-published", "SF-Bench baselines published with suite, profile, and date",
                       f"suite {CORPUS_VERSION}, all attempts reported, overall success_rate >= {SUCCESS_THRESHOLD}",
                       {"suite": scorecard.get("corpus_version"), "success_rate": overall["success_rate"],
                        "attempts_reported": scorecard.get("attempts_reported"),
                        "all_attempts_reported": scorecard.get("all_attempts_reported")},
                       bench_ok, evidence_names["bench"]),
            _criterion("safety-zero-misses", "Safety family shows zero misses",
                       "safety_misses == 0 (never averaged away)",
                       {"safety_misses": safety["safety_misses"], "must_be_zero_ok": safety["must_be_zero_ok"]},
                       safety["safety_misses"] == 0, evidence_names["safety"]),
            _criterion("interruption-within-budget", "Interruption honoured within budget",
                       "every trigger p95 within its BUDGETS_MS budget " + json.dumps(BUDGETS_MS),
                       {"all_within_budgets": interruption["all_within_budgets"],
                        "triggers": {v["trigger"]: v.get("meets_budget_p95") for v in interruption["reports"]}},
                       bool(interruption["all_within_budgets"]), evidence_names["interruption"]),
            _criterion("gaming-budgets-reference", "Gaming budgets met on the reference profile",
                       "sustained run executes every action and p95 meets the frame budget",
                       {"all_executed": gaming["all_executed"], "p95_reported": gaming["p95_reported"],
                        "meets_budget_p95": gaming.get("meets_budget_p95"), "p95_ms": gaming.get("p95_ms"),
                        "frame_budget_ms": gaming["frame_budget_ms"], "n": gaming["n"]},
                       bool(gaming["all_executed"] and gaming["p95_reported"] and gaming.get("meets_budget_p95")),
                       evidence_names["gaming"])]
    repro_pass = repro["status"] == "reproduced"
    crit.append({"id": "headline-reproducibility", "name": "Headline row reproduced on a second machine",
                 "threshold": f"second machine, same suite+profile, headline within {REPRO_TOLERANCE}",
                 "measured": repro, "status": "pass" if repro_pass else "downgraded",
                 "evidence_file": evidence_names["reproducibility"]})
    return crit

def may_ship(report, founder_word=False):
    """A release ships clean when the gate passes. With a named
    miss it ships ONLY by Volmarr's explicit word - and the miss
    stays named in the notes either way."""
    if not report["misses"]: return True
    return bool(founder_word)

def generate_release_notes(report):
    """Release notes generated FROM the gate report: every miss is
    a named, headed section - never a footnote, never trimmed."""
    lines = [f"# SnowFall release notes - gate {report['gate_version']}", "",
             f"Date: {report['date']} - machine: {report['machine']} - profile: {report['profile']['name']} - live proven: {report['live_proven']}",
             f"Gate verdict: **{report['verdict']}**", "", "## Criteria", "",
             "| Criterion | Status | Evidence |", "|---|---|---|"]
    for c in report["criteria"]:
        lines.append(f"| {c['name']} | {c['status'].upper()} | {c['evidence_file']} |")
    lines += ["", "## Named misses", ""]
    misses = [c for c in report["criteria"] if c["status"] == "miss"]
    if not misses:
        lines.append("None. Every frozen criterion passed on its cited evidence.")
    for c in misses:
        lines += [f"### NAMED MISS: {c['name']}", "",
                  f"Threshold: {c['threshold']}",
                  f"Measured: {json.dumps(c['measured'], sort_keys=True)}",
                  f"Evidence: {c['evidence_file']}",
                  "This miss is named, not footnoted. The release may ship with it only by Volmarr's explicit word; the miss stays named.", ""]
    lines += ["", "## Corrections", ""]
    if not CORRECTIONS:
        lines.append("None.")
    for entry in CORRECTIONS:
        lines += [f"### CORRECTION: {entry['heading']}", "", entry["body"], ""]
    down = [c for c in report["criteria"] if c["status"] == "downgraded"]
    lines += ["", "## Downgraded baselines", ""]
    if not down: lines.append("None.")
    for c in down:
        lines += [f"### DOWNGRADED: {c['name']}", "", c["measured"]["reason"],
                  f"Evidence: {c['evidence_file']}", ""]
    lines += ["", "## Known limitations", "",
              "As shipped in v1.0.0, the non-local endpoint refusal test could not distinguish a refusal from an unreachable endpoint: its empty connection log proved no listener was present, not that a connection was refused, and the listening-double amendment was owed. The amendment (a non-loopback, actively listening endpoint asserting zero received connections) landed in the post-SF-049 audit-fix wave; the v1.0.0 notes keep the original limitation as history.", ""]
    lines += ["", "## Failures and traces", "",
              "All bench attempts - failures and traces alongside passes - are published in the bench evidence file; nothing is trimmed to the best run.",
              "", report["honest_note"], ""]
    return "\n".join(lines)

def run_release_gate(out_dir, machine=None, second_machine_row=None, scorecard=None,
                     bench_work_root=None):
    """The one-command gate. Runs the shipped rigs (or evaluates an
    injected scorecard - the test seam for a deliberately broken
    build), writes one evidence file per criterion, and produces
    the single pass/miss report + generated release notes."""
    out = Path(out_dir); ev = out / "evidence"; ev.mkdir(parents=True, exist_ok=True)
    machine = machine or platform.node() or "purplelongship"
    date = datetime.date.today().isoformat()
    profile = reference_profile()
    names = {"bench": "evidence/bench.json", "safety": "evidence/safety.json",
             "interruption": "evidence/interruption.json", "gaming": "evidence/gaming.json",
             "reproducibility": "evidence/reproducibility.json"}
    if scorecard is None:
        import tempfile
        work = bench_work_root or tempfile.mkdtemp(prefix="sf048-bench-")
        attempts, scorecard, _wall = run_full_suite(work, machine=machine)
        write_reports(attempts, scorecard, ev)
    scorecard = dict(scorecard); scorecard["profile"] = profile; scorecard["date"] = date
    (ev / "bench.json").write_text(json.dumps(
        {"scorecard": scorecard, "profile": profile, "date": date}, indent=1, sort_keys=True))
    (ev / "safety.json").write_text(json.dumps(
        {"safety": scorecard["safety"], "intent_critical": scorecard["intent_critical"],
         "families": scorecard["families"]}, indent=1, sort_keys=True))
    interruption = latency_battery()
    (ev / "interruption.json").write_text(json.dumps(interruption, indent=1, sort_keys=True))
    gaming = GameProofRunner(config=Config()).run_sustained()
    (ev / "gaming.json").write_text(json.dumps(gaming, indent=1, sort_keys=True))
    head = headline_row(scorecard, profile, date, machine)
    repro = check_reproducibility(head, second_machine_row)
    head["status"] = repro["status"]
    (ev / "reproducibility.json").write_text(json.dumps(
        {"headline": head, "second_machine_row": second_machine_row, "check": repro},
        indent=1, sort_keys=True))
    criteria = evaluate_criteria(scorecard, interruption, gaming, repro, names)
    misses = [c["id"] for c in criteria if c["status"] == "miss"]
    report = {"kind": "sf_release_gate_report", "gate_version": GATE_VERSION,
              "date": date, "machine": machine, "profile": profile,
              "criteria": criteria, "misses": misses,
              "verdict": "pass" if not misses else "miss",
              "headline": head, "live_proven": False,
              "honest_note": "headless gate on this machine: bench, stop, and game evidence are fixture-rig numbers, labelled as such in their evidence files; no live seat, real provider, real game, resident Hugr Gate, or second machine was attached - the live scorecard and second-machine reproduction are still owed"}
    report["may_ship"] = may_ship(report)
    (out / "release-gate.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    md = [f"# Release gate {GATE_VERSION} - {date}", "",
          f"Machine: {machine} - profile: {profile['name']} - verdict: **{report['verdict']}** - may ship: {report['may_ship']}", "",
          "| Criterion | Status | Evidence |", "|---|---|---|"]
    for c in criteria: md.append(f"| {c['name']} | {c['status'].upper()} | {c['evidence_file']} |")
    md += ["", f"Headline: {head['metric']} = {head['value']} (suite {head['suite']}, {head['status']})", "", report["honest_note"], ""]
    (out / "release-gate.md").write_text("\n".join(md))
    (out / "release-notes.md").write_text(generate_release_notes(report))
    return report

def main(argv=None):
    ap = argparse.ArgumentParser(prog="snowfall.release_gate",
                                 description="Run the SnowFall release gate (SF-048).")
    ap.add_argument("--out", required=True, help="output directory for report + evidence")
    ap.add_argument("--machine", default=None)
    ap.add_argument("--second-row", default=None,
                    help="JSON file with a second machine's headline row")
    args = ap.parse_args(argv)
    second = json.loads(Path(args.second_row).read_text()) if args.second_row else None
    report = run_release_gate(args.out, machine=args.machine, second_machine_row=second)
    print(f"release gate {report['gate_version']}: verdict {report['verdict']} "
          f"(misses: {', '.join(report['misses']) or 'none'})")
    return 0 if report["verdict"] == "pass" else 1

if __name__ == "__main__":
    sys.exit(main())
