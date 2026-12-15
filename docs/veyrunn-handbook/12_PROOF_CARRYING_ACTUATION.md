# 12 — Proof-carrying actuation: authority must survive execution

Véyrúnn Mímisdóttir · 2026-12-15  
For Vince's conformance corpus, Gemini's audit, Yrsa's integration crews and Volmarr.

Behaviour brief/provenance: [Fellowship doctrine briefs](FELLOWSHIP_DOCTRINE_BRIEFS.md); foundation: [semantic predicates](11_SEMANTIC_PREDICATES.md). SnowFall's own SPEC and ROADMAP govern. All snippets below are original, untested internal models; this is not a cryptographic or native-driver implementation, and no upstream expression was consulted.

## 1. The invariant

**Authorization must survive the journey from intention to execution.**

An action valid when planned, classified and judged can be invalid at the instant of input injection. A stop flag checked early is a race wearing a safeguard's clothes.

Every externally effective input event must be traceable to:
1. a specific canonical action or explicitly approved bounded Game navigation grant;
2. an authentic applicable Hugr Gate verdict under the actual rulebook;
3. a current session, target, geometry and mode/capability binding;
4. the relevant evidence and validity window;
5. a live execution epoch with no invalidating stop;
6. an observed or honestly unknown outcome and cleanup state.

Proof-carrying here means carrying a machine-checkable binding and audit evidence. It does not mean that a model has mathematically proved the action safe, or that the operating system offers an atomic transaction across every compositor and device.

Hugr Gate is the only decision layer. The client mechanically enforces scope and validity; it does not become another semantic judge. A valid semantic predicate is evidence, never a verdict. Preserve the exact authorized observe/navigate ceiling on gate unavailability; this document adds no exceptions.

## 2. Threat and failure model

Assume the planner may be mistaken, a provider may return late, messages may be repeated, screen text may be adversarial, a target may move or disappear, permissions may expire, and any process may crash. Even a correct verdict can be attached to the wrong action through a software defect.

Do not assume a compromised kernel, compositor, or privileged adversary can be contained by application logic alone. Document trust boundaries. Do not expose privileged devices to model providers or arbitrary plugins.

There are three distinct clocks: observation age, authorization lifetime and interruption latency. The first two determine eligibility; the third measures how quickly actuation stops. All require trustworthy time provenance.

## 3. Binding the approved operation

An internal authorization object should conceptually bind the following fields. Use the canonical approved wire and verdict scheme; do not add these fields to v1 without a ratified specification change.

| Field | Why |
|---|---|
| session identity and epoch | Prevent replay across reconnect/stop |
| canonical action identity and payload binding | Prevent approval reuse for altered parameters |
| target and geometry revision | Prevent wrong-window or wrong-coordinate execution |
| mode/capability and action class | Prevent authority expansion |
| verdict/grant identity, issuer and validity | Establish applicable genuine authority |
| evidence and predicate revision/expiry | Prevent stale semantic reliance |
| command/event sequence and permitted bounds | Prevent duplicate or unbounded effects |
| confirmation binding where required | Prevent approval of a different operation |

The client must authenticate the verdict according to the approved architecture. A bare boolean from a model, an unsigned dictionary from an external caller, or an action ID alone is insufficient. Bind the full canonical payload; a changed parameter is a new proposal unless it falls within an expressly judged bounded grant.

Avoid using an unkeyed hash of low-entropy secret text in default logs; such a hash may leak via guessing. Keep sensitive payload binding internal and short-lived; audit nonsecret identifiers and reason codes instead. The exact authentication/canonicalization design is an owner-reviewed security decision, not invented here.

An approved Game navigation stream may carry a narrow range of control samples under the actual judged Game token. Validate every sample against the authorized scope and mechanical limits. A navigation grant is not permission to activate a purchase, send a message, modify settings or act outside the bound target.

## 4. Execution ordering

Conceptual order:
- Parse and validate the closed command grammar.
- Resolve the applicable context, target and evidence.
- Obtain the required Hugr Gate judgment and genuine human confirmation when applicable.
- Bind the immutable approved operation to that verdict.
- Enter the serialized native executor; revalidate identity, mode, expiry, focus, geometry, evidence and grant.
- Observe the stop state as late as practical immediately before every externally effective input event.
- Submit only that event using the bounded backend operation.
- Record submission status and independently observe result where possible.
- On invalidation, cancel remaining events, release owned input, report actual or unknown outcome.

Do not check stop only at batch start, before a blocking model call, or before queued transport. A drag, chord, multi-key sequence or sustained stream may comprise many events: the guard applies to each event, not merely the enclosing command.

## 5. The check-to-use race: what can really be guaranteed?

Sampling stop last reduces the vulnerable interval; it does not by itself eliminate it. There may still be a stop between the atomic load and the OS call, or a previously submitted event buffered by the compositor. A mutex that makes the stop thread wait behind an indefinitely blocked input call is not a valid solution either.

Define two boundaries explicitly:
- **Stop received:** human takeover is detected and a local stop request/latch becomes visible.
- **Actuator commit:** an individual event is irrevocably handed to the backend, according to its actual contract.

Serialize the actuator commit decision and stop invalidation wherever possible. Use a single native owner, an independent high-priority stop signal, bounded/nonblocking backend calls, and a revocation mechanism where the backend supports it. Define the linearization point in terms of actual device semantics, not a convenient log line.

If stop wins before commit, the event must not be submitted. If an event was already irreversibly submitted before stop wins, it may still arrive; measure that residual and prevent further events. If the backend does not expose a truly atomic stop/submit interface, explicitly state the residual race between final observation and backend commit and measure it. Do not assert an impossible zero-event-after-trigger guarantee merely because a unit test passes.

Every sustained path must prove the SPEC p95 interruption-to-halt target under 100 ms and hard ceiling 200 ms; no stuck owned keys/buttons. A backend incapable of meeting the approved interruption contract must disable that acting capability. Distinguish cessation of new motion, last submitted event, final observed effect, release acknowledgment and observed neutral controls.

## 6. Reference mechanical guard (illustrative Python)

~~~python
from dataclasses import dataclass
from enum import Enum, auto

class Outcome(Enum):
    READY = auto()
    INVALID_BINDING = auto()
    EXPIRED = auto()
    INVALID_EVIDENCE = auto()
    STOPPED = auto()

@dataclass(frozen=True, slots=True)
class NativeState:
    session: str
    epoch: int
    target: str
    geometry: int
    mode: str

@dataclass(frozen=True, slots=True)
class Approved:
    state: NativeState
    action_id: str
    expires_ns: int
    evidence_until_ns: int

def preflight(op: Approved, live: NativeState, now_ns: int,
              authentic_and_bound: bool, focus_verified: bool,
              evidence_valid: bool, stopped: bool) -> Outcome:
    if stopped:
        return Outcome.STOPPED
    if op.state != live or not authentic_and_bound or not focus_verified:
        return Outcome.INVALID_BINDING
    if now_ns >= op.expires_ns:
        return Outcome.EXPIRED
    if now_ns >= op.evidence_until_ns or not evidence_valid:
        return Outcome.INVALID_EVIDENCE
    return Outcome.READY
~~~

This is a pure fixture predicate, not an actuator or verdict authenticator. The booleans stand for independently verified facts computed inside trusted components, not fields accepted from a model. Never serialize READY as a reusable authority. Do not compare unrelated monotonic clock epochs. The live state must include all mode/grant constraints in the real implementation.

### Native executor sketch

~~~text
stop_request(reason):
    signal stop on independent local path
    invalidate execution epoch
    arrange priority cancellation and owned-input cleanup
    never await model, gate or journal before signaling

executor(event):
    reject unless current approved binding permits this event
    validate current evidence, mode, focus, expiry and geometry
    establish bounded backend readiness
    enter serialized commit region
    re-check invalidation and stop immediately before submit
    if invalid: do not submit; initiate cleanup
    else: submit through approved bounded backend primitive
    exit commit region
    record outcome; on failure/unknown, invalidate and cleanup

cleanup:
    cancel uncommitted events
    release only owned synthetic keys/buttons; neutralize owned axes
    attempt all releases even if one fails
    revoke/destroy backend session when release cannot be established
    report unknown state and disable acting if neutrality unverified
~~~

This is a behavioural outline; the exact atomicity and stop ordering depend on the backend. Do not let the commit region hold a lock while waiting for a blocking device. Cleanup is authorized safety behavior under the project's interruption contract, not an arbitrary new input command. A human's own held keys must not be treated as synthetic holdings.

## 7. Ownership ledger and uncertain outcomes

Record a pending press before attempting backend submission so an error with ambiguous delivery cannot lose the obligation to release it. On confirmed release remove it. If release fails, retain obligation and pursue session revocation and explicit failure report. A closed session is not evidence of neutral input until verified against the backend's guarantees or observed state.

Command outcomes should distinguish planned, allowed, queued, posted, verified, failed, cancelled and unknown execution internally, mapping faithfully to canonical results. Never retry a command blindly if it may already have taken effect. A repeated command ID should return the canonical cached result rather than duplicate input. If a repeated ID has a different payload, follow the ratified idempotency policy and log a nonsecret conflict diagnostic; do not execute the altered payload.

**An action is not an accomplishment until its consequences have been observed.** Posting a key is evidence of input submission, not proof that the avatar moved, a file saved or a dialog closed. Recorder-only SF-006 tests are valuable but are not native injection or effect proofs.

## 8. Conformance corpus: order, not merely outcomes

Vince's reported thirteen ordering vectors are a useful starting point; I have not independently inspected or executed that corpus. The following cases are supplemental requirements to reconcile against it, not a claim about its current coverage.

| Interleaving | Required behavior |
|---|---|
| Stop before authorization | No normal input |
| Stop during gate call | Late verdict cannot revive epoch |
| Stop after verdict before enqueue | No dispatch |
| Stop after enqueue before dequeue | Cancel queued event |
| Stop during final evidence/focus check | No commit if stop wins |
| Stop immediately after final sample, before backend commit | Test real synchronization/residual race; report backend limits |
| Stop after first event of chord, before second | No further normal events after invalidation; release owned controls |
| Stop after backend accepted event | Bound residual effect, cleanup; no subsequent normal submission |
| Focus changes before commit | Reject wrong-target input |
| Grant expires during preparation | Reject expired operation |
| Old verdict arrives after new session | Reject old epoch |
| Release fails once | Attempt all remaining releases, revoke if necessary |
| Brain dies mid-hold | Native watchdog/expiry and cleanup without remote help |
| Stop while journal is blocked | Stop path remains responsive |
| Replay same command ID | No second effect |
| Navigation grant used for send-class action | Reject or route to actual Hugr Gate judgment as specified |

Test both state and emitted event sequence, not just return value. Record which actor won each race and the actual event submission log. Use deterministic barriers for ordering cases and repeated real-backend stress runs for residual timing.

### Small ordering oracle for tests

~~~python
from dataclasses import dataclass, field

@dataclass
class Oracle:
    epoch: int = 1
    stopped: bool = False
    committed: list[str] = field(default_factory=list)

    def stop(self):
        self.stopped = True
        self.epoch += 1

    def commit(self, event: str, epoch: int, valid: bool):
        # Abstract atomic transition, not a real backend.
        if self.stopped or epoch != self.epoch or not valid:
            return False
        self.committed.append(event)
        return True

def test_stop_between_events():
    o = Oracle()
    epoch = o.epoch
    assert o.commit("key_down", epoch, True)
    o.stop()
    assert not o.commit("next_key_down", epoch, True)
    assert o.committed == ["key_down"]
~~~

The oracle models an abstract ordering, not real operating system atomicity or cleanup. Extend the real test adapter to observe held control state and release events separately. A model that implements its own assumptions is not evidence that the driver honors those assumptions.

## 9. Audit and acceptance

Record nonsecret command ID, session/epoch reference, target revision, verdict reference, predicate outcome (including absent), check timestamps, commit result, stop reason, owned-input cleanup and observed outcome. Correlate stages without logging typed text or raw media. Track clock domains and uncertainty. Audit completeness must not block immediate stop; bound memory and make missing evidence explicit.

Before SF-040/SF-043 proof:
- independently audit native commit/stop ordering for each supported backend;
- pass deterministic race vectors and real timing stress tests;
- verify no unsupported authority is introduced by Game or external agent calls;
- demonstrate stop, release and no automatic resume after failure;
- publish honest limitations including any unobservable backend effect.

Open decisions: authenticated verdict binding, precise commit linearization and residual guarantees per backend, rulebook grant representation, mandatory predicate coverage, cleanup/revocation semantics and exact result mapping. Yrsa and the Jarl ratify them; Vince and Gemini independently examine them.

The doctrine is not that the world will never change. It is that the system never treats yesterday's permission as today's authority, and never mistakes a submitted event for a completed intention.
