# 08 — Temporal world state and evidence-driven control

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory, untested internal reference patterns

Behaviour brief and provenance: [advanced briefs](ADVANCED_BRIEFS.md). Derived from SnowFall's own requirements, not studied upstream expression. Preserve the canonical protocol, client/brain separation and Hugr Gate as sole decision layer. All identifiers here are illustrative internal types.

## Why a screenshot is not a world model

A game scene has history. The avatar may be moving, a door may be closing, a modal may have appeared, or a landmark may have become obscured. A vision model answering isolated screenshots can repeatedly rediscover the same things and miss motion altogether. A useful Game brain maintains a small temporal belief state, updated by evidence, and lets its expensive model attend only to significant changes.

Keep three categories distinct:

- Observed: something the current authorized capture actually shows.
- Inferred: a hypothesis supported by one or more observations.
- Unknown: the available evidence does not establish it.

Never upgrade a hypothesis to fact merely because it appears in repeated generated summaries. Evidence freshness depends on semantics: a moving target's bearing may expire in tens of milliseconds, whereas an unchanged control binding can remain useful until the game profile changes. Authorization is not a belief and must not be inferred.

## 1. Context-bound observations

An internal evidence object might contain session generation, target identity, geometry revision, frame sequence, capture clock, interpretation clock, source, uncertainty and expiry. Do not add arbitrary fields to strict v1 messages. Adapt actual negotiated protocol fields to internal types.

~~~python
from dataclasses import dataclass
from enum import Enum
from math import isfinite

class Knowledge(Enum):
    OBSERVED = "observed"
    INFERRED = "inferred"
    UNKNOWN = "unknown"

@dataclass(frozen=True, slots=True)
class Context:
    generation: int
    target: str
    geometry_revision: int

@dataclass(frozen=True, slots=True)
class Fact:
    context: Context
    frame_seq: int
    captured_ns: int
    expires_ns: int
    value: object
    confidence: float
    kind: Knowledge

def usable(f: Fact, ctx: Context, now_ns: int) -> bool:
    return (
        f.context == ctx
        and f.captured_ns <= now_ns < f.expires_ns
        and isfinite(f.confidence)
        and 0.0 <= f.confidence <= 1.0
        and f.kind != Knowledge.UNKNOWN
    )
~~~

The timestamps above must already belong to a common calibrated monotonic clock domain. This is not an authorization function. A usable fact is merely eligible evidence for a proposal. The value must have an actual typed schema in production, and an inferred fact must carry its evidence references. Confidence scores from different models are not inherently comparable.

## 2. Reject delayed interpretations without losing useful history

Multiple vision jobs can finish out of order. The slow model may describe frame 80 after the tracker has already processed frame 100. A history log may preserve the frame-80 interpretation if retention policy allows, but the current steering state must not move backward.

~~~python
class FactTable:
    def __init__(self, context: Context):
        self.context = context
        self._facts: dict[str, Fact] = {}

    def update(self, name: str, f: Fact, now_ns: int) -> bool:
        if not usable(f, self.context, now_ns):
            return False
        old = self._facts.get(name)
        if old is not None and f.frame_seq <= old.frame_seq:
            return False
        self._facts[name] = f
        return True

    def get(self, name: str, now_ns: int):
        f = self._facts.get(name)
        return f if f and usable(f, self.context, now_ns) else None
~~~

Single owner/event loop only. For production, restrict names and values to typed fields, bound the table size, handle multiple independent evidence sources on the same frame, and define explicit conflict resolution. On focus or geometry revision change, discard incompatible entries. A separate durable history is opt-in; the default working state ends with the session.

## 3. Event-triggered interpretation

Use a lightweight detector to generate events such as scene changed, menu opened, landmark lost, progress stalled, dialogue changed or unexpected modal. These are evidence signals, not instructions. A larger model can interpret ambiguous changes while the local loop continues only within its approved scope and freshness budget.

Use hysteresis to prevent a noisy detector from making a controller oscillate.

~~~python
from dataclasses import dataclass

@dataclass
class Debounce:
    enter: float = .80
    exit: float = .45
    needed: int = 3
    active: bool = False
    run: int = 0

    def update(self, score: float) -> bool:
        if not isfinite(score) or not 0 <= score <= 1:
            self.run = 0
            return self.active
        qualifies = score <= self.exit if self.active else score >= self.enter
        self.run = self.run + 1 if qualifies else 0
        if self.run >= self.needed:
            self.active = not self.active
            self.run = 0
        return self.active
~~~

Tune thresholds on representative scenes. Never debounce physical stop, permission revocation, target loss or other fail-closed signals in a way that delays interruption. Missing detector evidence does not establish absence of danger. Reset temporal filters at scene/context changes.

## 4. Planning with evidence, not endless reaction

For a navigation task, distinguish goal state, immediate route, current control and recovery. A tactical plan can say: orient toward a visible landmark, approach under the approved Game scope, stop when within interaction distance, verify arrival, then ask the strategic planner for the next goal. It cannot authorize interacting with a new external dialog.

Suggested task fields:
- semantic objective and owner;
- allowed proposal vocabulary;
- context generation and evidence references;
- expected progress and completion predicates;
- bounded timeout and recovery attempts;
- cleanup and observed outcome.

On lost tracking, cease dependent movement and reacquire fresh observations. On unexpected menu, stop the navigation skill and classify the proposed new action under the existing gate rules. On interruption, invalidate outstanding proposals; do not resume because the scene looks unchanged.

## 5. Predictive state as a research direction

Simple optical flow and visual motion may support a short-horizon estimate of camera movement. Start with synthetic scenes whose actual motion is known. Compare predicted motion to subsequent displayed evidence; use uncertainty bounds. Never use prediction as a substitute for the selected target or a verified authorization. A predictor must know when it cannot predict.

Navigation in an unfamiliar 3D world can begin with a topological map: visited locations, recognizable visual landmarks, directed transitions and confidence. Avoid expensive full-world 3D reconstruction until evidence demonstrates that it improves task success. Graph edges should record direction and game-version/profile compatibility. Do not persist maps or game data outside approved scope.

## 6. Acceptance tests

| Test | Expected result |
|---|---|
| Frame 100 update then frame 80 result | Current fact never rolls back |
| Geometry changes at same frame number | Old-context evidence rejected |
| Capture timestamp in future | Invalid observation |
| Missing frames during movement | Stale control proposal expires |
| Detector noise around threshold | No high-frequency oscillation |
| Modal appears mid-navigation | Navigation ends, new action follows gate |
| Human takeover during expensive vision call | Late result never restores actuation |
| Model claims unseen location | Hypothesis remains unknown/inferred |

Measure impact on task completion, recovery, fresh-frame age and model calls per successful objective. Compare with the existing baseline. An elegant world model that slows gameplay without improving results is not automatically an improvement.

Open questions: authoritative internal evidence model, clock translation, perception providers, exact freshness thresholds, game-specific calibration. Keep this supplemental until reviewed.
