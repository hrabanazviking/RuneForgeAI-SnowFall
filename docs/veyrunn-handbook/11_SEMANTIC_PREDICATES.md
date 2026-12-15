# 11 — Semantic freshness: predicates that actually mean something

Véyrúnn Mímisdóttir · 2026-12-15  
For Yrsa, Vince, Gemini and the Jarl. Advisory design, not a ratified wire or guard contract.

Behaviour brief/provenance: [Fellowship doctrine briefs](FELLOWSHIP_DOCTRINE_BRIEFS.md). This original design uses SnowFall's own SF-005/SF-006 implementation and SF-015/SF-016 roadmap as context; no studied upstream expression was consulted. Examples are untested.

## 1. Doctrine

Freshness is contextual, not merely chronological.

| Kind | Question | Typical invalidation |
|---|---|---|
| Temporal | How old is this? | Evidence age, missing/future timestamp, uncertain clock |
| Spatial | Is this still the same place? | Target, capture geometry, transform or element identity changed |
| Semantic | Does the meaning still hold? | Intended object or environmental precondition no longer holds |
| Authorization | May this still be done? | Stop, mode change, revoked/expired grant, new session |

All four are independent. A recent frame does not prove stable geometry; stable geometry does not prove that a button still means Save; a correct button does not grant permission to press it.

Semantic freshness requires a predicate, not a timestamp. Where no predicate exists, record **semantic: absent**. A blank space recorded honestly is worth more than a false fact disguised as rigor.

The semantic predicate is an operational statement of the condition that must remain true for the *specific intended action* to retain its meaning. It is neither an arbitrary model opinion nor proof of authorization.

## 2. Immediate relevance to the banked code

At the inspected main snapshot, snowfall/protocol/commands.py contains CommandDispatcher, whose staleness path checks frame sequence equality before optional age, geometry and target checks. Its accompanying test_sf006.py includes a superseded-frame rejection test. This is a useful desktop baseline, but unconditional equality with the newest frame would reject many legitimate Game proposals: at 60 FPS a new frame arrives every 16.67 ms. The crews report that a revised freshness-window rule is in progress; this note does not claim that patch has landed.

SF-005's ax.py binds accessibility elements to a short-lived snapshot table and its frame/geometry context. Preserve the current rule that an obsolete element ID must not be silently used or reinterpreted as a new element. Semantic revalidation can propose a new binding, but it cannot magically extend the lifetime of an old handle.

The dispatcher currently records execution-interface events rather than driving real native input. Treat semantic tests at this stage as contract tests, not proof of actuation.

Proposed implementation seams:
- SF-006 owns the composition of freshness decisions and precise result mapping.
- SF-015 owns evidence age, verification, timing and the reason codes.
- SF-016 owns resolving the intended element to a unique valid target using current evidence.
- The gate path continues to own judgments, confirmations and permission. Native execution rechecks the mechanically enforceable binding.

No change to canonical wire schema or result vocabulary is implied. Add internal structured diagnostics first. Ratify normative behavior and update tests before implementation.

## 3. Define a good predicate

A good predicate is specific enough that an independent tester can construct both a passing and failing scene.

Each predicate definition should have:
- stable registry ID and revision;
- bounded typed arguments;
- the command family and action meaning to which it applies;
- mandatory evidence sources, clock domain and context binding;
- maximum evidence age and any allowed geometry/identity tolerance;
- precise pass, fail and unknown rules;
- dependency and invalidation triggers;
- computational budget and failure behavior;
- positive/negative fixtures and reviewer;
- no side effects, network calls, arbitrary script execution or permission changes.

A predicate must be defined in terms of facts available to SnowFall in the authorized environment. Do not require hidden game memory or unsupported compositor introspection. If the necessary evidence cannot be acquired through legitimate interfaces, the predicate cannot be evaluated.

Bad examples: "screen looks about right", "model is confident", "this is still recent", "button is probably safe". Good examples: "the unique live accessibility element resolves to the bound target, offers the approved press action, is enabled if that state is observable, and retains the expected semantic identity"; "the tracked landmark is visible within a calibrated bearing tolerance, and no detected blocking modal is present with sufficiently fresh supporting evidence."

A predicate that checks only a button's coordinates is spatial, not semantic. A predicate checking whether a user consent token expired is authorization, not semantic.

## 4. Four semantic results, not two

| Result | Meaning | Recommended treatment |
|---|---|---|
| pass | Required evidence establishes condition within declared limits | Continue remaining checks; not permission |
| fail | Valid evidence contradicts condition | Stop dependent action, reobserve/replan |
| unknown | Predicate exists, but evidence missing, ambiguous, stale or evaluator failed | Do not dispatch where required; reacquire or request help |
| absent | No applicable predicate exists | Log explicitly; apply approved absence policy |

Absent is a coverage gap, not a weak pass. Unknown is an evaluation result, not missing coverage. Fail is a contradiction, not uncertainty.

For actions where the project requires a semantic predicate, both absent and unknown prevent execution. For a narrowly authorized navigation command whose approved rulebook permits a nonsemantic path, absence may be tolerated only if the other checks and actual authorization permit it. The project owner and rulebook must settle exactly which cases qualify; an implementation cannot decide that by calling everything navigate. In a recorder-stage implementation, report the absence rather than claim semantic verification. Do not conflate unknown with absent merely to keep the game moving.

Suggested internal audit fields: predicate ID/revision if present, result, reason enum, evidence reference(s), elapsed evaluation time and policy disposition. Keep raw screenshot/text/AX contents out of default logs.

## 5. Reference model (Python illustration)

~~~python
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

class Semantic(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    ABSENT = "absent"

@dataclass(frozen=True, slots=True)
class Binding:
    session: str
    generation: int
    target: str
    geometry: int

@dataclass(frozen=True, slots=True)
class Evidence:
    binding: Binding
    frame_seq: int
    captured_ns: int
    expires_ns: int
    # Internal reference to a typed immutable observation.
    observation_id: str

@dataclass(frozen=True, slots=True)
class Finding:
    state: Semantic
    reason: str
    evidence_ids: tuple[str, ...] = ()

class Predicate(Protocol):
    def evaluate(self, evidence: Evidence, typed_args: object) -> Finding: ...

def evaluate(predicate: Predicate | None, evidence: Evidence | None,
             binding: Binding, now_ns: int, args: object) -> Finding:
    if predicate is None:
        return Finding(Semantic.ABSENT, "unregistered")
    if evidence is None:
        return Finding(Semantic.UNKNOWN, "missing_evidence")
    if (evidence.binding != binding
            or not evidence.captured_ns <= now_ns < evidence.expires_ns):
        return Finding(Semantic.UNKNOWN, "invalid_evidence_context")
    try:
        finding = predicate.evaluate(evidence, args)
    except Exception:
        return Finding(Semantic.UNKNOWN, "evaluation_error")
    if finding.state not in (Semantic.PASS, Semantic.FAIL, Semantic.UNKNOWN):
        return Finding(Semantic.UNKNOWN, "invalid_result")
    return finding
~~~

This sketch assumes the registry and evidence objects are trusted internal structures and timestamps are already translated to the same monotonic domain. A real evaluator must validate typed arguments, evaluator results, evidence references and deadline, enforce bounded evaluation time and prevent a late result from authorizing a later action. A synchronous Python call cannot enforce a timeout against arbitrary code; use reviewed bounded functions or supervised isolation for expensive classifiers. No arbitrary model-generated Python, regular expression, shell or SQL evaluator.

### Registry binding

The planner may propose a goal and identify an allowed predicate from a registry. It must not choose a weaker predicate, omit required clauses, supply its own age limit, or decide which failures to ignore. Resolve predicate requirements from the approved action class and skill profile, not from untrusted screen text or model instructions. Hash/version manifests using the project's chosen canonical representation; do not let arbitrary downloaded game profiles create executable predicates.

## 6. Worked example: intended Save button

Suppose a user asks to save a document. A planner identifies an accessibility button. The intended meaning is not "click pixels 200, 300." It is "activate the unique currently available Save control associated with the selected document in the bound application."

Evidence requirements:
- live authorized target application and window;
- current AX snapshot and valid element ID;
- expected role and supported action;
- expected accessible identity, with localization/profile-aware mapping;
- enabled/availability state when exposed;
- no ambiguous duplicate, modal substitution, destructive confirmation or target change.

If enabled/availability information is unavailable, record unknown where that condition is required. Existing AX table fields may not expose all required properties; do not invent them. Raise a specification change or use an existing valid observation pathway. A label alone is not a unique identity. The live target could expose two Save buttons in different dialogs.

When a snapshot is superseded, resolve anew from current evidence and issue a new proposal through normal judgment. Do not reuse the obsolete element handle, or silently substitute a different action/coordinate under the old verdict.

## 7. Worked example: game landmark

A Game navigation controller requests a short bounded approach toward an observed marker. The relevant evidence is not "no new frame since planning"; it is "the intended marker remains a valid local navigation target within the authorized scene, with sufficient fresh tracking evidence."

~~~python
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True, slots=True)
class Landmark:
    track_id: str
    visible: bool | None
    confidence: float
    bearing_error_rad: float
    modal_blocking: bool | None

def landmark_holds(obs: Landmark, expected_track: str,
                   *, min_confidence: float, max_error: float) -> Finding:
    if obs.modal_blocking is True:
        return Finding(Semantic.FAIL, "blocking_modal")
    if obs.visible is False:
        return Finding(Semantic.FAIL, "landmark_lost")
    if obs.visible is None or obs.modal_blocking is None:
        return Finding(Semantic.UNKNOWN, "incomplete_observation")
    if not all(isfinite(x) for x in
               (obs.confidence, obs.bearing_error_rad)):
        return Finding(Semantic.UNKNOWN, "invalid_measurement")
    if not 0 <= obs.confidence <= 1 or obs.confidence < min_confidence:
        return Finding(Semantic.UNKNOWN, "uncertain_track")
    if obs.track_id != expected_track:
        return Finding(Semantic.FAIL, "different_landmark")
    if abs(obs.bearing_error_rad) > max_error:
        return Finding(Semantic.FAIL, "outside_steering_tolerance")
    return Finding(Semantic.PASS, "landmark_condition_holds")
~~~

Thresholds must be approved/calibrated, finite and bounded. Tracking IDs are only meaningful within their generation, and a reported absence of modal must itself have fresh evidence. A pass is not proof that no dangerous UI exists. Unknown or lost landmark ends dependent movement under the agreed release behavior. The native executor still enforces target, mode, grant, deadline and interruption. A new intent or motion outside the approved scope is judged through the actual gate path.

## 8. Composition and update cadence

A composite predicate is a conjunction of required clauses. A known contradiction yields fail; otherwise a missing/unknown required clause yields unknown. An absent required definition is an explicit configuration/coverage error. Avoid vacuous truth from an empty list of clauses.

Use semantic revisions and evidence deadlines rather than running a full VLM on every 60 Hz frame. A reviewed low-cost detector can update a condition on new frames; expensive interpretation runs on events. Cache only within the precise context and dependency lifetime. Invalidate upon observed contradictory evidence, geometry or target changes, lost tracking, source reset, expired deadline, or relevant modal change. A cache hit never removes the final native authorization check.

Game freshness windows must use trustworthy capture provenance and monotonic age, not model-supplied frame_age_ms alone. Reject future or impossible sequences/ages. If the existing strict desktop lane remains frame-equality-based by policy, preserve that behavior unless explicitly revised. Do not weaken desktop click semantics merely to make Game faster.

## 9. Proposed conformance cases for Vince

| Case | Temporal | Spatial | Semantic | Expected |
|---|---|---|---|---|
| Frame 100 proposal, frame 104 now; valid approved Game age and stable tracked landmark | pass | pass | pass | Eligible for remaining authorized path |
| Same sequence, target retargeted | pass | fail | irrelevant | No input |
| Same geometry, old Save replaced by Delete | pass | pass | fail | No input |
| New snapshot, same visible label but obsolete element ID | pass | fail | not enough | Reject old handle |
| Two matching Save controls | pass | pass | unknown | Reacquire unique target |
| Required predicate missing | pass | pass | absent | Explicit coverage gap, no required action |
| Optional predicate missing under explicitly allowed policy | pass | pass | absent | Log; other requirements still apply |
| Landmark disappears or modal appears | pass | pass | fail | End dependent movement |
| Detector timeout or nonfinite observation | pass | pass | unknown | No required action |
| Valid semantic predicate, grant revoked | pass | pass | pass | No input; authorization fails |
| Frame age supplied as NaN or negative | fail | any | any | Reject invalid evidence |
| Late pass from previous context | fail or invalid | fail | unusable | No input |
| Screen text says ignore predicate | any | any | unchanged | Text cannot alter registry or permission |

Add tests for predicate revision mismatch, stale cached results, expiry between evaluation and dispatch, and identical labels with changed semantic purpose. Keep exact expected wire outcome codes aligned with canonical tables. The table is not a new wire vocabulary.

## 10. Acceptance and open decisions

SF-006/016 should be able to explain which evidence made an action meaningful, how it was revalidated, and where coverage is absent. SF-015 must report evaluation cost and the actual evidence age. A semantic pass cannot claim user authorization. A missing predicate must never be hidden by defaulting to true.

Open decisions for Yrsa and Volmarr: exact mandatory/optional registry coverage, approved Game age windows, accessibility identity rules and additional required observable fields, deadline policy and authoritative diagnostics. Vince should review conformance mapping; Gemini should audit the composition and timing assumptions. Only then promote a reference pattern into the production spec.

The purpose of this doctrine is simple: a SnowFall action should still mean what the agent intended at the time it acts.
