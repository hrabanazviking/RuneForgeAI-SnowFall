# 01 — Protocol, runtime, and concurrency implementation patterns

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory reference code, untested

Brief and provenance: [handbook index](README.md); SnowFall SPEC and SF-002–007, 008, 013–018. Written from SnowFall's own requirements, not upstream expression. No wire changes are authorized here.

## 1. Build a tiny vertical slice first

Make the first useful executable a fake client, fake gate and brain that agree on a complete session: negotiation, dry-run, explicit promotion in a fixture, one command, evidence, timing, cancellation and shutdown. No real input devices. Freeze the actual schema examples before generating types. Keep source-of-truth schema and generated code separate; compare generation in CI. Do not allow a parser to silently accept a field the schema refuses. Treat the canonical schema as a data file, not a Python or Rust implementation's opinion.

Suggested module responsibilities, not mandatory filenames:

| Module | Responsibility |
|---|---|
| wire_codec | frame limits, strict parsing, schema validation |
| session | negotiated capabilities, current lifecycle, epoch and target |
| command_grammar | parse closed vocabulary into typed intent |
| proposal | planner/decider results, observation references |
| gate_adapter | Hugr Gate request, verdict, confirmation and audit |
| dispatcher | ordered action handoff, deadline, outcome correlation |
| observations | latest media and bounded working set |
| supervisor | structured cancellation and child lifetime |
| journal | privacy-filtered structured evidence |

Use schema-defined error codes on the wire. Internal exception names and structures in this document are illustrative.

## 2. Parse defensively at the boundary

Python example for a strict JSON loader prior to JSON Schema validation. The bound must be set from the approved spec/config. Limit nesting and array lengths in the framing/schema layer too. A bounded byte count alone does not prevent expensive validation.

~~~python
import json
from collections.abc import Callable

def strict_json(raw: bytes, *, byte_limit: int,
                validate: Callable[[dict], None]) -> dict:
    if not raw or len(raw) > byte_limit:
        raise ValueError("frame size")
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("duplicate key")
            obj[k] = v
        return obj
    def reject_constant(value):
        raise ValueError("non-finite constant: " + value)
    obj = json.loads(raw.decode("utf-8", errors="strict"),
                     object_pairs_hook=unique,
                     parse_constant=reject_constant)
    if not isinstance(obj, dict):
        raise ValueError("envelope must be object")
    validate(obj)  # actual versioned schema; no hand-written substitute
    return obj
~~~

The validator must also reject nonfinite numeric results from exponent overflow (e.g. 1e999), malformed timestamps, unknown types, invalid direction, invalid session state and undeclared fields as applicable. Use a precompiled schema validator; avoid recompiling per message. If the client and brain use different languages, run the same byte-level fixtures against both.

Test vectors: duplicate key, top-level array, truncated UTF-8, unknown event, unknown payload field, huge nesting, oversized binary header, invalid length, NaN, infinity, stale session, replayed event.

## 3. Separate ordering from freshness

Internal metadata should make stale work impossible to confuse with current work. Do not add these fields to v1 envelopes casually; map them to the existing negotiated wire contracts.

~~~python
from dataclasses import dataclass
from enum import Enum, auto

class State(Enum):
    NEW = auto()
    READY = auto()
    ACTIVE = auto()
    PAUSED = auto()
    STOPPED = auto()
    CLOSED = auto()

@dataclass(frozen=True, slots=True)
class Context:
    session_id: str
    generation: int
    target_id: str
    geometry_revision: int

@dataclass(frozen=True, slots=True)
class Work:
    context: Context
    command_id: str
    frame_seq: int
    deadline_ns: int

def current(work: Work, ctx: Context, now_ns: int,
            min_frame_seq: int) -> bool:
    return (work.context == ctx
            and now_ns < work.deadline_ns
            and work.frame_seq >= min_frame_seq)
~~~

This is only a mechanical precondition, not permission. On target/geometry change, interruption or mode downgrade, invalidate generation; on transport loss close session and require a new session. Never replay an ambiguous command on reconnect. Exact freshness policy must match SPEC; not all commands require pixel evidence.

Bound replay state by session duration or configured maximum operations; do not evict IDs while accepting arbitrary replay in the same session. If exhausted, end the session explicitly. Avoid storing raw payloads in replay bookkeeping.

## 4. Latest observation, not infinite backlog

For perception data whose semantics permit dropping stale observations, use a single replaceable slot rather than an unbounded asyncio.Queue. Do not use this for control, audio samples requiring continuity, acknowledgments or confirmations.

~~~python
import asyncio
from typing import Generic, TypeVar
T = TypeVar("T")

class Latest(Generic[T]):
    """One asyncio loop, one consumer. Items are immutable/owned."""
    def __init__(self):
        self._item: T | None = None
        self._changed = asyncio.Event()
        self.replaced = 0

    def publish(self, item: T) -> None:
        if self._item is not None:
            self.replaced += 1
        self._item = item
        self._changed.set()

    async def take(self) -> T:
        while self._item is None:
            await self._changed.wait()
        item = self._item
        self._item = None
        self._changed.clear()
        return item
~~~

Never return a PipeWire buffer after releasing its ownership. Native capture either transfers ownership under its API or copies/imports it into a pool before publishing. Python objects in this example do not model DMA-BUF lifetime. If a foreign thread publishes, marshal into the event loop with a bounded mailbox, not one scheduled callback for each frame.

WebSocket v1 remains a single session connection. Use separate bounded outbound lanes for reliable control and replaceable media before serialization. A writer must prioritize stop/control at message boundaries, limit media message size and abandon the session if transport stalls. It cannot preempt bytes already in TCP; measure this explicitly. Local physical stop cannot depend on the writer.

## 5. Structured cancellation and gate integration

An adapter accepts a proposal, never a raw model instruction as authority. Gate returns the approved canonical action binding, expiry and session/mode/target scope as defined by the project. Confirmation proceeds via the canonical confirmation machinery; a model cannot answer it.

~~~python
import asyncio
from typing import Protocol

class Gate(Protocol):
    async def judge(self, proposal): ...
class Client(Protocol):
    async def submit(self, approved): ...
class Audit(Protocol):
    def outcome(self, command_id, code): ...

async def attempt(proposal, gate: Gate, client: Client, audit: Audit,
                  *, remaining_s, still_current, authorize_confirm):
    cid = proposal.command_id
    try:
        async with asyncio.timeout(remaining_s()):
            verdict = await gate.judge(proposal)
            if verdict.kind == "confirm":
                verdict = await authorize_confirm(proposal, verdict)
            if verdict.kind != "allow":
                audit.outcome(cid, "not_allowed")
                return None
            if not still_current(proposal, verdict):
                audit.outcome(cid, "stale")
                return None
            # Client independently verifies authentic verdict and binding.
            result = await client.submit(verdict)
            audit.outcome(cid, result.code)
            return result
    except TimeoutError:
        audit.outcome(cid, "timeout_unknown_execution")
        # Supervisor invalidates the lane and commands release; no retries.
        raise
    except asyncio.CancelledError:
        audit.outcome(cid, "cancelled_unknown_execution")
        raise
~~~

This intentionally implements only the conservative normal path, not the narrowly defined gate-unavailable ceiling. Never convert a timeout to allow. Ensure the client independently releases input when heartbeat fails, including if the brain cannot notify it. Supervisor owns cancellation and reset, not an arbitrary provider. Keep one active ordered dispatch per target except explicitly specified sustained Game input mechanics.

A proposal can be planned speculatively while the user is talking; it can be discarded without effects. Any action that could persist across transcript revision must comply with the authoritative speculation rules.

## 6. Error budgets and lifecycle

- Stage timeouts: connect, schema negotiation, model, gate, confirmation, command dispatch, verification. Use absolute monotonic deadlines, pass remaining budget downward; no nested independent timeouts that multiply total latency.
- A provider that ignores cancellation must not block user stop. Isolate problematic native workers, bound calls, discard late results and reclaim workers on session end.
- Keep provider credentials in the brain's approved storage. Do not expose them to models or clients. Use typed provider capability records, not guesses based on model names.
- Define transport ACK separately from observed effect. Never declare a successful GUI action just because a key event was emitted.
- Use a state transition table with allowed events. Wrong-state events fail safely. Termination is idempotent.
- Log correlation IDs, duration, verdict type, failure code and evidence references. Never log screen contents, audio, arbitrary model output or sensitive user text by default.

## 7. Acceptance checklist

1. Both implementations accept the same positive schema fixtures and reject negatives.
2. Duplicate command ID never produces two side effects.
3. Stale model result after user takeover is rejected even after reconnect.
4. Saturating media cannot block local stop; control-lane delay measured.
5. Gate outage does not expand authority; test exact approved ceiling separately.
6. Every dispatched command has correlated evidence or explicit unknown/failure.
7. Session task group shuts down cleanly on cancellation; no orphan child or queued effects.
8. Bench memory stays bounded during an hour of high-rate synthetic observations.

Open decisions: final wire schema and grammar, authenticated verdict format, selected implementation languages and supported endpoint defaults. Examples are not production code; test and reconcile them in SF-002/006/007 before adoption.
