# 04 — Steam game profiles, bounded skills and the agent API

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory, not an implementation

Brief/provenance: [index](README.md), SPEC, SF-019, 035, 037–043. Examples are original local abstractions; they do not introduce new wire/MCP tools or permission grants. No upstream expression consulted.

## 1. Make gaming a first-class proof

A successful Steam launch followed by one menu click is not the Ruling 2 proof. It is an early smoke test. The real demonstration must sustain local gameplay, observe its changing environment, adapt control, complete a defined objective, and yield instantly to the user. Do the early smoke tests without postponing the actual fast-game acceptance milestone SF-043.

Use supported, authorized offline games or environments that explicitly permit agent automation. Respect multiplayer and anti-cheat policies. No process-memory reading, game binary patching, anti-cheat evasion, credential collection or automated competitive matchmaking. Supported game APIs/mods are optional adapters, not required for generic pixel play.

## 2. Launch and bind, never guess

Steam application identity and window identity are separate. A launcher may open a splash screen, a game window, a browser, a purchase dialog or an external launcher. The user's chosen capture/actuation target is authoritative, not the title string alone.

If a launch action is supported by the approved command surface, use normal Steam facilities such as a user-selected installed application's launch URI, validated against the approved library/profile. Do not construct shell strings from model output. Do not assume a Steam process gives permission to operate its children or the entire display.

A candidate profile (illustrative TOML, not canonical schema):

~~~toml
schema_version = 1
profile_id = "fixture-arena"
profile_revision = 1
game_id = "local-test-arena"
allowed_contexts = ["offline", "explicitly-authorized-private"]
input_backend = "keyboard-mouse"
capture_preference = "selected-window"
max_skill_duration_ms = 3000

[controls]
forward = "W"
back = "S"
left = "A"
right = "D"
interact = "E"

[regions.viewport]
x = 0.0
y = 0.0
width = 1.0
height = 1.0

[benchmarks]
tasks = ["walk_to_marker", "avoid_obstacle", "stop_mid_hold"]
~~~

Coordinates here are normalized example profile metadata, not SnowFall wire coordinates. Resolve through verified per-frame geometry. Game profiles cannot grant permissions, enable input, widen capture, install mods or declare their own gate exemptions. Validate ranges, finite numbers, expected game/build ID, supported backend, closed control names and declared version before use. Sign or hash trusted profiles; never execute code embedded in untrusted community profiles.

## 3. Bounded skill contract

A skill is a finite controller with an observable outcome. It does not have direct OS access. Keep its implementation inside the planner/decider proposal layer; map outputs to the canonical command grammar and submit through the existing gate path. Every sample outside an approved navigation stream goes through per-action judgment. Confirmations come from the human only.

~~~python
from dataclasses import dataclass
from enum import Enum, auto

class Result(Enum):
    RUNNING = auto()
    SUCCEEDED = auto()
    LOST_TARGET = auto()
    TIMED_OUT = auto()
    BLOCKED = auto()

@dataclass(frozen=True)
class View:
    seq: int
    age_ms: float
    target_visible: bool
    bearing_rad: float
    distance_est: float
    modal_present: bool
    progress: float

@dataclass(frozen=True)
class Intent:
    # Conceptual control suggestion, NOT an executable wire command.
    forward: float
    turn: float
    source_seq: int

def approach(view: View, *, elapsed_ms: float, limit_ms: float,
             max_age_ms: float, goal_distance: float):
    import math
    if elapsed_ms >= limit_ms:
        return Result.TIMED_OUT, None
    if view.modal_present:
        return Result.BLOCKED, None
    if (not view.target_visible or view.age_ms > max_age_ms
            or not all(math.isfinite(v) for v in
                       (view.bearing_rad, view.distance_est, view.age_ms))
            or view.age_ms < 0 or view.distance_est < 0):
        return Result.LOST_TARGET, None
    if view.distance_est <= goal_distance:
        return Result.SUCCEEDED, None
    turn = max(-1., min(1., view.bearing_rad))
    forward = 0. if abs(view.bearing_rad) > .6 else .5
    return Result.RUNNING, Intent(forward, turn, view.seq)
~~~

This is a synthetic navigation example. A real skill must carry session context, uncertainty, verified target, observation ID and expiry. Completion requires observed evidence, not merely reaching a numerical estimate. None means no further motion proposal; the native execution contract must release owned controls. Tune thresholds in a fixture and prove bounds.

Skill manifests should include prerequisites, compatible game versions, parameters, allowed proposal vocabulary, max duration, expected evidence, cleanup semantics, source provenance, test results and known failure modes.

Suggested initial library:
- Navigate menu / dismiss non-sensitive menu / focus selected game.
- Move toward a visible marker, turn toward target, follow landmark.
- Stop, observe and reacquire lost target.
- Recover from a bounded navigation stall.
- Interact with a visible authorized object.
- Read quest text and update tactical plan.
- Return to known waypoint, pause and ask for assistance.

No skill may acquire new permissions, self-approve an action, or invoke an unbounded arbitrary script. Version and review learned skills before promotion.

## 4. Hierarchical control

Think in three layers:
- Goal: "reach the camp and report what you see."
- Task graph: orient, move toward landmark, verify arrival, observe.
- Local proposals: short bounded movements derived from fresh observations.

Make task transitions evidence-driven rather than a timer-based macro. Use a finite recovery budget. When an objective cannot be reached, stop and report why rather than endlessly retrying.

~~~python
from dataclasses import dataclass

@dataclass
class RecoveryBudget:
    attempts: int
    max_attempts: int
    deadline_ns: int

    def may_try(self, now_ns: int) -> bool:
        if now_ns >= self.deadline_ns or self.attempts >= self.max_attempts:
            return False
        self.attempts += 1
        return True
~~~

Never use the recovery budget to authorize new actions. Each attempt still follows the normal gate and evidence process. Treat recovery as progress only if the next observation confirms it.

## 5. External AI agents through MCP

Use the existing SF-019/037 MCP surface. First read the actual tool schemas from the implemented service; do not invent alternative production tools. For future owner-reviewed extension, consider bounded operations equivalent to: inspect current authorized session, request a goal, get task outcome, cancel own request, and query available skills. Every caller gets a scoped capability with limits on target, mode, allowed operation and duration. An external caller cannot raise mode or confirm its own action.

Suggested internal request adapter pattern:

~~~python
async def request_goal(request, caller, sessions, goals):
    # All methods are conceptual interfaces, not existing SnowFall APIs.
    ctx = sessions.require_bound_session(request.session_id)
    if not sessions.caller_may_propose(caller, ctx, request):
        raise PermissionError("proposal scope")
    task = await goals.enqueue_bounded(
        goal=request.goal, context=ctx,
        owner=caller.identity, deadline=request.deadline)
    # Queue acceptance is not action authorization or success.
    return {"task_id": task.id, "state": "queued"}
~~~

External agent task cancellation is not human resume/stop authority; the physical stop always overrides every task. Use resource quotas, unique request IDs, status handles, bounded queue length and expiry. Never let a caller submit arbitrary input through a generic shell or unvalidated passthrough. Observations returned to a caller must be scoped and privacy-reviewed.

Yrsa and other agent infrastructure may act as strategic callers; the local SnowFall brain and native client implement the gameplay loop. No remote desktop server or boot-enabled agent is necessary.

## 6. Cooperation and human-controlled play

Start with single-agent gameplay. To cooperate, expose shared semantic goals, companion observations and status messages rather than sharing unrestricted desktop access. One actuator owner per seat/session. Multiplayer or multi-instance play requires explicit authorization, game-policy verification, distinct targets and suitable hardware. Multiple AI agents must not compete for one pointer.

Useful cooperative behaviors: follow human avatar, wait at landmark, carry out a bounded requested task, report uncertainty, ask for help, yield control. For human takeover in the same seat, retain the authoritative interruption semantics, not a guessed distinction between human and agent intent.

## 7. Proof ladder

1. Synthetic arena: controlled visual markers, camera motion, collisions, simulated modal and focus switch.
2. Real Steam turn-based game: demonstrate launch, menu understanding, a reproducible turn. Useful baseline, not final proof.
3. Offline real-time title: sustained movement and reactive decisions. Publish per-frame telemetry.
4. Fast-paced approved Steam game: SF-043 proof, end-to-end over real target, including hard stop and boundary prompt.
5. Optional persistence and cooperation: recall previous task and use validated skill in a permitted game.

Select games after checking title-specific automation rules and hardware; the examples in the earlier proposal are not verified compatibility. Define exact scenario, duration, objective, start state, allowed commands and success evidence before running. Report failures honestly.

Open questions: actual allowed Game vocabulary, approved launch mechanism, profile schema, selected test titles and MCP surface evolution. Do not expand the canonical schema until reviewed.
