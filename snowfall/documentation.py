"""SF-046 documentation machinery: the shipped documentation set is
verified against the shipped build itself, never against memory.
- generated_blocks() derives every reference block in the docs from
  live build facts: CLI commands (parsed from cli.py), Config fields
  and SNOWFALL_* env names, mode names, the SF-010 rulebook policy
  table, the SF-006 verb set, the SF-018 cleanup order, the SF-025
  failure taxonomy, and latency budgets from Config defaults.
- verify_documents() is the accuracy sweep: every generated block in
docs/INSTALL.md, MODES.md, RULEBOOK.md, PROTOCOL.md, BENCHMARKS.md
and TROUBLESHOOTING.md must equal a fresh generation, every
SNOWFALL_* token and every `snowfall <cmd>` invocation named in any
document must exist in the build, and the rulebook parity check
diffs the documented defaults against DEFAULT_POLICIES as loaded.
- stranger_walkthrough() is the scripted stranger test: a clean
  home, the SF-044 installer, first-run onboarding, and the SF-007
  harness fixture task, driven only by steps the documents name;
  every stall is returned as a documentation defect. Headless and
  scripted - live_proven is False; a human stranger on a live seat
  is still owed.
"""
from __future__ import annotations
import ast, dataclasses, os, re
from pathlib import Path

DOC_FILES = ("INSTALL.md", "MODES.md", "RULEBOOK.md", "PROTOCOL.md", "BENCHMARKS.md", "TROUBLESHOOTING.md")

def _repo_root():
    return Path(__file__).resolve().parent.parent

def cli_commands():
    src = (_repo_root() / "snowfall" / "cli.py").read_text()
    cmds = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_parser" and node.args and isinstance(node.args[0], ast.Constant):
            cmds.append(str(node.args[0].value))
    return tuple(cmds)

def config_fields():
    from snowfall.config import Config
    return tuple(f.name for f in dataclasses.fields(Config))

def env_names():
    from snowfall.config import _ENV_MAP
    return tuple(sorted(_ENV_MAP))

def mode_names():
    from snowfall.brain.modes import MODES
    return tuple(MODES)

def verb_names():
    from snowfall.protocol.commands import VERBS
    return tuple(VERBS)

def cleanup_order():
    from snowfall.brain.interrupt import CLEANUP_ORDER
    return tuple(CLEANUP_ORDER)

def failure_classes():
    from snowfall.client.matrix import FAILURE_CLASSES
    return tuple(FAILURE_CLASSES)

def rulebook_rows():
    from snowfall.brain.rulebook import CLASSES, DEFAULT_POLICIES
    rows = []
    for cls in CLASSES:
        p = DEFAULT_POLICIES[cls]
        rows.append((cls, p.verdict, p.countdown_s, ", ".join(p.shows) if p.shows else "-", "yes" if p.log_only else "no"))
    return tuple(rows)

def generated_blocks():
    from snowfall.config import Config
    cfg = Config()
    blocks = {}
    blocks["cli-commands"] = "\n".join(f"- `snowfall {c}`" for c in cli_commands())
    blocks["config-keys"] = "\n".join(f"- `{k}`" for k in config_fields())
    blocks["env-names"] = "\n".join(f"- `{k}`" for k in env_names())
    blocks["mode-names"] = "\n".join(f"- `{m}`" for m in mode_names())
    blocks["verb-set"] = "\n".join(f"- `{v}`" for v in verb_names())
    blocks["cleanup-order"] = "\n".join(f"{i+1}. `{s}`" for i, s in enumerate(cleanup_order()))
    blocks["failure-classes"] = "\n".join(f"- `{c}`" for c in failure_classes())
    blocks["rulebook-table"] = "\n".join(
        f"| {cls} | {verdict} | {count:g} | {show} | {logonly} |" for cls, verdict, count, show, logonly in rulebook_rows())
    blocks["latency-budgets"] = "\n".join([
        f"- provider planner budget: {cfg.provider_budget_planner_ms} ms",
        f"- provider decider budget: {cfg.provider_budget_decider_ms} ms",
        f"- provider realtime budget: {cfg.provider_budget_realtime_ms} ms",
        f"- provider transcriber budget: {cfg.provider_budget_transcriber_ms} ms",
        f"- game frame rate (Game profile): {cfg.frame_fps_game:g} fps",
        f"- game-proof stop budget: {cfg.game_proof_stop_budget_ms:g} ms",
        f"- onboarding stop budget: {cfg.onboarding_stop_budget_ms:g} ms",
        f"- voice interruption budget: {cfg.voice_interruption_budget_ms:g} ms",
        f"- heartbeat interval: {cfg.heartbeat_interval_s:g} s, missed limit {cfg.heartbeat_missed_limit}",
    ])
    return blocks

_BLOCK_RE = re.compile(r"<!-- GENERATED:(?P<name>[a-z-]+) -->\n(?P<body>.*?)\n<!-- /GENERATED -->", re.S)

def verify_documents(docs_dir=None):
    docs = Path(docs_dir) if docs_dir else _repo_root() / "docs"
    defects = []
    blocks = generated_blocks()
    for name in DOC_FILES:
        path = docs / name
        if not path.exists():
            defects.append(f"{name}: missing"); continue
        text = path.read_text()
        for m in _BLOCK_RE.finditer(text):
            want = blocks.get(m.group("name"))
            if want is None: defects.append(f"{name}: unknown generated block {m.group('name')}")
            elif m.group("body") != want: defects.append(f"{name}: stale generated block {m.group('name')}")
        for tok in sorted(set(re.findall(r"SNOWFALL_[A-Z0-9_]+", text))):
            if tok not in env_names() and tok != "SNOWFALL_": defects.append(f"{name}: unknown env name {tok}")
        for cmd in sorted(set(re.findall(r"`snowfall ([a-z]+)`", text))):
            if cmd not in cli_commands(): defects.append(f"{name}: unknown command snowfall {cmd}")
        for mode in sorted(set(re.findall(r"mode `([a-z-]+)`", text))):
            if mode not in mode_names(): defects.append(f"{name}: unknown mode {mode}")
    return defects

def rulebook_parity(docs_dir=None):
    docs = Path(docs_dir) if docs_dir else _repo_root() / "docs"
    text = (docs / "RULEBOOK.md").read_text()
    m = _BLOCK_RE.search(text) if "GENERATED:rulebook-table" in text else None
    table = None
    for mm in _BLOCK_RE.finditer(text):
        if mm.group("name") == "rulebook-table": table = mm.group("body")
    if table is None: return ["RULEBOOK.md: no rulebook-table block"]
    want = generated_blocks()["rulebook-table"]
    return [] if table == want else ["RULEBOOK.md: documented gate defaults differ from DEFAULT_POLICIES as loaded"]

def stranger_walkthrough(home):
    """Scripted stranger test. Steps are exactly the ones INSTALL.md
    names, in order: install (approve each declared touch), doctor,
    first run (config created, mode dry-run), onboarding wizard
    grants, then the guided fixture task = the SF-007 harness
    contract scenario. Returns (stalls, record); every stall is a
    documentation defect. live_proven stays False: the stranger is
    scripted and headless, not a human at a live seat."""
    stalls = []; record = {"live_proven": False, "steps": []}
    def step(name, fn):
        try:
            out = fn(); record["steps"].append(name); return out
        except Exception as e:
            stalls.append(f"{name}: {type(e).__name__}: {e}"); return None
    from pathlib import Path as _P
    home = _P(home)
    from snowfall.installer import Installer
    inst = Installer(home, desktop_env="gnome")
    res = step("install", lambda: inst.install(approve=lambda t: True, portal_backend_available=True))
    if res and not res.get("installed"): stalls.append(f"install: not installed: {res}")
    doc = step("doctor", lambda: inst.doctor(portal_backend_available=True))
    if doc is not None and not doc.get("ok", True) and doc.get("hard_stop"): stalls.append(f"doctor: hard stop: {doc}")
    from snowfall.config import Config, ensure_first_run_config
    import os as _os
    old = _os.environ.get("HOME"); _os.environ["HOME"] = str(home)
    try:
        step("first-run config", lambda: ensure_first_run_config())
        from snowfall.config import load_config
        cfg = step("first run starts in dry-run", lambda: load_config())
        if cfg is not None and cfg.mode != "dry-run": stalls.append(f"first run mode is {cfg.mode}, documents promise dry-run")
    finally:
        if old is None: _os.environ.pop("HOME", None)
        else: _os.environ["HOME"] = old
    from snowfall.client.onboarding import PermissionWizard
    wiz = PermissionWizard(session_type="wayland")
    step("onboarding grants", lambda: wiz.grant_all())
    from snowfall.protocol.fakes import FakeBrain, FakeClient, FakeProvider
    from snowfall.protocol.harness import fixture_tree, run_contract_scenario
    script = [[{"cmd_id": "s1-click", "verb": "click", "task_id": "task-1", "target": {"x": 2, "y": 2}}, {"cmd_id": "s1-say", "verb": "say", "task_id": "task-1", "args": "working"}, {"cmd_id": "s1-done", "verb": "done", "task_id": "task-1"}]]
    provider = FakeProvider(); brain = FakeBrain(script=script, provider=provider); client = FakeClient(Config())
    rep = step("guided fixture task", lambda: run_contract_scenario(client, brain, provider, tree=fixture_tree()))
    if rep is not None: record["fixture_report"] = rep
    record["stalls"] = stalls
    return stalls, record
