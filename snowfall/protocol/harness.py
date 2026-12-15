"""SnowFall contract harness (SF-007).

Runs ONE fixed scenario against whatever client/brain/provider trio it
is handed - fakes now, real components later, with NO scenario change.
The real-client swap is proven only in SF-020; until then it is a
tracked open obligation (PROJECT_MEMORY_MAP), not a claim.

The harness never silently skips an absent side (Wire 14.4 discipline):
a missing client, brain, or provider, or a missing fixture, raises
HarnessError naming the absent side instead of passing vacuously.

Scenario steps, in order: negotiate -> provider plan -> frame ->
snapshot -> command -> confirm (denied: no input) -> interrupt
(double-Escape nack) -> teardown. Each step is recorded in the report;
any step failing raises HarnessError with the step name.
"""
from __future__ import annotations
from snowfall.protocol.ax import AXNode
from snowfall.protocol.commands import command_from_dict

class HarnessError(Exception):
    pass

def fixture_tree() -> AXNode:
    return AXNode(role="window", name="Fixture", children=(
        AXNode(role="button", name="Save", bounds=(1, 1, 4, 2), actions=("press",)),
        AXNode(role="entry", name="Username", bounds=(1, 4, 6, 2), actions=("activate",), editable=True),
    ))

def run_contract_scenario(client=None, brain=None, provider=None, tree=None) -> dict:
    for name, side in (("client", client), ("brain", brain), ("provider", provider)):
        if side is None: raise HarnessError(f"absent side: {name} - harness never silently skips a side")
    if tree is None: tree = fixture_tree()
    steps = []
    def step(name, fn):
        try: out = fn()
        except HarnessError: raise
        except Exception as exc: raise HarnessError(f"step {name} failed: {exc!r}") from exc
        steps.append(name); return out
    # 1 negotiate
    outcome = step("negotiate", lambda: client.negotiate())
    if not getattr(outcome, "ok", False): raise HarnessError(f"step negotiate failed: refused {getattr(outcome, 'error', None)}")
    if getattr(outcome, "state", "") != "READY": raise HarnessError(f"step negotiate failed: state {outcome.state!r} != READY")
    # 2 provider plan (brain asks its provider; canned text must arrive whole)
    text = step("provider", lambda: brain.ask_provider("plan the fixture task"))
    if not text: raise HarnessError("step provider failed: empty plan text")
    # 3 frame
    frame = step("frame", lambda: client.capture_frame(bytes([200] * (8 * 8 * 3)), now=1.0))
    if frame is None: raise HarnessError("step frame failed: no frame delivered")
    # 4 snapshot
    _res, table = step("snapshot", lambda: client.snapshot(tree))
    if not table.elements: raise HarnessError("step snapshot failed: empty element table")
    element_id = table.elements[0]["id"]
    # 5 command (scripted by the fake brain, re-based on this frame)
    def do_commands():
        cmds = brain.next_commands(frame_seq=frame.seq, geometry_version=frame.geometry_version)
        if not cmds: raise HarnessError("brain script produced no commands")
        return client.dispatch(cmds)
    batch = step("command", do_commands)
    if batch.error is not None: raise HarnessError(f"step command failed: batch error {batch.error}")
    if not batch.results or any(r.get("status") != "ok" for r in batch.results):
        raise HarnessError(f"step command failed: results {batch.results}")
    if client.injected: raise HarnessError("step command failed: fake client injected input - fakes must only record")
    recorded_before = len(client.recorded)
    # 6 confirm: a gated command is DENIED - no input may be posted
    gated = command_from_dict({"cmd_id": "confirm-1", "verb": "click", "task_id": "task-1",
                               "frame_seq": frame.seq, "geometry_version": frame.geometry_version,
                               "target": {"x": 2, "y": 2}}, seq=99)
    conf = step("confirm", lambda: client.confirm_and_dispatch(gated, "deny"))
    if conf["outcome"] != "deny" or conf["posted_input"]: raise HarnessError(f"step confirm failed: {conf}")
    if len(client.recorded) != recorded_before: raise HarnessError("step confirm failed: denied confirmation recorded/posted input")
    if conf["nack"]["scope"] != "permission": raise HarnessError("step confirm failed: denial must nack with scope=permission")
    # 7 interrupt: in-flight command + held input, then double-Escape
    def do_interrupt():
        client.begin_in_flight("inflight-1"); client.hold("shift"); client.hold("mouse-left")
        return client.double_escape()
    nack = step("interrupt", do_interrupt)
    if nack.get("type") != "computer.input.nack" or nack.get("scope") != "escape":
        raise HarnessError(f"step interrupt failed: bad nack {nack}")
    if "inflight-1" not in nack.get("cmd_ids", []): raise HarnessError("step interrupt failed: in-flight command not invalidated")
    if set(nack.get("released", [])) != {"shift", "mouse-left"}: raise HarnessError(f"step interrupt failed: held input not released {nack}")
    if client.mode != "dry-run" or client.dispatcher.session_mode != "dry-run":
        raise HarnessError("step interrupt failed: session did not drop to dry-run")
    if client.held: raise HarnessError("step interrupt failed: held input remains after nack")
    # 8 teardown
    td = step("teardown", lambda: client.teardown())
    if not td.get("torn_down") or client.held: raise HarnessError(f"step teardown failed: {td}")
    return {"ok": True, "steps": steps, "plan_text": text, "frame_seq": frame.seq,
            "element": element_id, "results": [r.get("status") for r in batch.results],
            "recorded": recorded_before, "nacks": [n["scope"] for n in client.nacks]}
