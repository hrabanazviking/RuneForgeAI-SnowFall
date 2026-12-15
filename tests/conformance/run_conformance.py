#!/usr/bin/env python3
"""SnowFall protocol v1 conformance runner (SF-049 corpus banking).

Grades the SHIPPED modules under snowfall/ - never a reference copy
(C-078). Vectors are frozen JSON under v1/<lane>/NNN.json; an expectation
that disagrees with the canonical table in transitions.json fails here,
and changing a vector is a protocol version bump (see README.md).

Usage: python3 tests/conformance/run_conformance.py [--cross-check]
--cross-check additionally runs check_table.py and check_default.py.
Exit code 0 only when every vector passes.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from snowfall.protocol.core import (SessionPeer, State, StateMachine, build_transitions,
                                    validate_envelope)
from snowfall.protocol.requirements import decide, validate_predicate_requirements


def raw(type_, seq, ts, session="sess_conf", version=1, body=None):
    return {"version": version, "type": type_, "session_id": session, "seq": seq,
            "ts_mono_ms": ts, "corr": None, "body": body or {}}


def peer_at(state_name, order="takeover_first"):
    from snowfall.config import Config
    p = SessionPeer("brain", config=Config(pause_order=order))
    if state_name == "DISCONNECTED":
        return p
    p.receive(raw("session.create", 0, 1000))
    if state_name == "READY":
        return p
    if state_name == "LIVE":
        p.machine.transition(State.LIVE, "vector setup")
        return p
    raise ValueError(state_name)


def run_vector(v):
    lane, op = v["lane"], v.get("op", "")
    if lane == "lifecycle":
        if op == "transition":
            m = StateMachine(pause_order=v.get("order", "takeover_first"))
            path = {"DISCONNECTED": [], "PROBING": ["PROBING"],
                    "READY": ["PROBING", "PERMISSION_CHECK", "READY"],
                    "LIVE": ["PROBING", "PERMISSION_CHECK", "READY", "LIVE"],
                    "PAUSED_USER": ["PROBING", "PERMISSION_CHECK", "READY", "PAUSED_USER"],
                    "PAUSED_FAULT": ["PROBING", "PERMISSION_CHECK", "READY", "PAUSED_FAULT"],
                    "PAUSED_TAKEOVER": ["PROBING", "PERMISSION_CHECK", "READY", "PAUSED_TAKEOVER"],
                    "PAUSED_SAFETY": ["PROBING", "PERMISSION_CHECK", "READY", "PAUSED_SAFETY"],
                    "STOPPED": ["PROBING", "PERMISSION_CHECK", "READY", "STOPPED"],
                    "FAILED": ["PROBING", "FAILED"],
                    "TEARDOWN": ["PROBING", "TEARDOWN"]}
            for step in path[v["from"]]:
                assert m.transition(State[step], "vector setup"), f"setup {step}"
            return m.transition(State[v["to"]], "vector") == v["expect"]
        if op == "no_state":
            return v["name"] not in State.__members__
        if op == "journal_order":
            m = StateMachine(pause_order=v["order"])
            return any(e["kind"] == "session_start" and f"pause_order={v['order']}" in e["detail"]
                       for e in m.journal.entries)
        if op == "raises":
            try:
                build_transitions(v["order"]); return False
            except ValueError:
                return True
    if lane == "envelope":
        env, err = validate_envelope(v["raw"])
        if v["expect"] == "ok":
            return env is not None and err is None
        return err is not None and err.code == v["expect"]
    if lane == "negotiation":
        p = SessionPeer("brain")
        out = p.receive(raw(v["type"], 0, 1000, version=v.get("version", 1)))
        first = out[0]
        if v["expect"] == "created":
            return first.type == "session.created" and p.machine.state is State.READY \
                and first.body.get("pause_order") == "takeover_first"
        return first.type == "error" and first.body["code"] == v["expect"]
    if lane == "heartbeat":
        from snowfall.config import Config
        cfg = Config(heartbeat_interval_s=0.05, heartbeat_missed_limit=3,
                     pause_order=v.get("order", "takeover_first"))
        p = SessionPeer("client", config=cfg)
        p.receive(raw("session.create", 0, 1000))
        start = State[v["from"]]
        if start is not State.READY:
            assert p.machine.transition(start, "vector setup")
        p.heartbeat.start(1000.0)
        alive = p.check_heartbeat(1001.0)
        return (not alive) and p.machine.state is State[v["expect_state"]]
    if lane == "commands":
        p = peer_at(v["from"])
        out = p.receive(raw(v["type"], 5, 5000, body={"cmd_id": "vc1"}))
        if v["expect"] == "ok":
            return out and out[0].type == "result" and out[0].body["ok"] is True
        if v["expect"] == "not_ready":
            return out and out[0].body.get("code") == "not_ready" and p.received_commands == []
        if v["expect"] == "ready_after_live_stop":
            return p.machine.state is State.READY
        raise ValueError(v["expect"])
    if lane == "requirements":
        if v.get("op") == "parse":
            try:
                validate_predicate_requirements(v["table"]); return False
            except ValueError:
                return True
        d = decide(v["class"], v.get("results", {}), v.get("table"))
        if v["expect"] == "refused":
            return d["refused"] and d["first_offender"] == v["offender"]
        return d["allowed_to_gate"] and not d["refused"]
    raise ValueError(f"unknown lane/op: {lane}/{op}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    vectors = sorted((Path(__file__).parent / "v1").rglob("*.json"))
    failures = []
    for path in vectors:
        v = json.loads(path.read_text(encoding="utf-8"))
        try:
            ok = run_vector(v)
        except Exception as exc:
            ok, v["_error"] = False, repr(exc)
        if not ok:
            failures.append((path.name, v.get("id", "?"), v.get("_error", "")))
    print(f"conformance: {len(vectors) - len(failures)}/{len(vectors)} vectors pass "
          f"({len(vectors)} total, lanes: lifecycle/envelope/negotiation/heartbeat/commands/requirements)")
    for name, vid, err in failures:
        print(f"  FAIL {name} ({vid}) {err}")
    rc = 1 if failures else 0
    if "--cross-check" in argv:
        import subprocess
        for script in ("check_table.py", "check_default.py"):
            r = subprocess.run([sys.executable, str(Path(__file__).parent / script)],
                               capture_output=True, text=True)
            print(r.stdout.strip())
            if r.returncode != 0:
                print(r.stderr.strip()); rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
