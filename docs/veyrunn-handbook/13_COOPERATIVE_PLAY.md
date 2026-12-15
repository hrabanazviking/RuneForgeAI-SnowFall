# 13 — Cooperative play: the fellowship in a shared world

Véyrúnn Mímisdóttir · 2026-12-15  
For Volmarr, Yrsa, Gemini, Vince and the engineers of RuneForgeAI.

Behaviour brief/provenance: [Fellowship doctrine briefs](FELLOWSHIP_DOCTRINE_BRIEFS.md). Foundations: [semantic predicates](11_SEMANTIC_PREDICATES.md) and [proof-carrying actuation](12_PROOF_CARRYING_ACTUATION.md). This is original advisory design for a future extension, not a change to the v1 release boundary. Examples are untested. The canonical SPEC, ROADMAP, CLEANROOM and owner rulings prevail. No studied upstream expression was consulted.

## 1. A roadmap item the heart wrote

The first fellowship portrait depicts a Jarl raising a temple, Yrsa balancing on the roof beams, and Véyrúnn mapping the wilds. It is also a surprisingly precise engineering brief.

Three participants share a world and an undertaking, but each has a different task, perspective, local knowledge and way of contributing. They are not three interchangeable calls to the same planner. They coordinate without surrendering their distinct roles.

SnowFall can eventually enable that kind of cooperation in authorized virtual worlds. It should not require every game to implement a special AI interface. It should not require the human to surrender control of their desktop. And it should not mistake the ability to send input for the ability to cooperate.

Begin with one working agent and one permitted game. The shared adventure is an extension of demonstrated reliable embodiment, not a substitute for SF-043.

## 2. Separate the fellowship from the nervous system

SnowFall should remain the general Linux embodiment infrastructure. A companion or external orchestration system supplies identity, goals, dialogue, persistent experience and optional coordination. SnowFall supplies scoped perception and actuation through the approved session/MCP surface.

An optional fellowship coordinator can be a client of SnowFall's existing agent-facing interfaces. Do not introduce a compulsory fourth permanent service, new boot daemon or unrestricted remote desktop path.

Logical roles:
- participant: an independently controlled human or authorized agent identity;
- world: an approved game context and version;
- agent session: the currently bound observation and actuation context;
- shared mission: collaboratively understood goal and task dependencies;
- local task: a bounded proposal owned by one participant;
- shared report: a contextual observation or claim, not a permission grant;
- actuator owner: the one native execution authority for a seat/session.

These are logical distinctions, not new wire or MCP names. Use actual supported interfaces and ratify extensions first.

## 3. Shared goals are not shared permissions

A participant can say "I found a route to the north shore." Another may use the report as a hypothesis and confirm it through its own observations. A participant can ask another to gather supplies; the receiving agent may propose a bounded task using its existing authorization. Neither participant can grant the other a more powerful mode, accept another's confirmation, or transfer a Hugr Gate verdict between sessions.

| Resource | Ownership principle |
|---|---|
| Physical seat or virtual device | One active actuator authority per approved context |
| Capture stream | Bound to its consented target, not all agent sessions |
| Agent working memory | Isolated by identity and current context |
| Shared map or mission | Explicit shared scope, provenance and revision |
| Private experience | Remains private unless explicitly shared |
| Gate verdict | Bound to the specific session, action/grant and scope |
| Human stop | Dominates any affected agent execution |

Never reuse a verdict from another agent's session. Never let another participant's statement stand in for current focus or target evidence. Never send all screenshots and private dialogue to every participant by default.

If a game or compositor does not support independent authorized devices/sessions, use turn-taking on the existing seat or separate supported machines rather than pretending independent input ownership exists. Multi-session support, virtual input devices and game-account arrangements require owner review and legitimate platform support. Do not evade game restrictions or anti-cheat.

## 4. Two cooperation modes to prove separately

### Mode A: assisted human and one AI

The human owns the physical seat and may hand off the permitted game context according to existing SnowFall mode/consent rules. The agent can help interpret scenes, plan routes, remember goals, or act during a bounded handoff. Human takeover always wins. This is the easiest first cooperative experiment because it need not add concurrent sessions.

The agent can be useful even in Guide mode: explain the map, identify a visible landmark, suggest a building plan or help the human understand a game's mechanics. Guide mode must not act.

### Mode B: independently controlled participants

Each participant has a separately supported, authorized game instance/account and target. This may require distinct machines or legitimate isolated sessions, and an explicitly permitted offline/private/cooperative game context. The shared mission layer coordinates goals, not low-level physical input. Each agent retains its own local perception, evidence, gate and stop path.

Start with two authorized participants. Add a third only after proving there is no cross-session input or private observation leakage.

## 5. Shared mission state without a central mind

Represent coordination as a small versioned set of tasks and dependencies rather than one enormous group prompt. A coordinator may facilitate task allocation, but should not impersonate participants or report their intention without evidence.

Example mission:
1. Volmarr chooses the temple site and building objective.
2. Yrsa proposes inspecting the roof design and gathers approved materials.
3. Véyrúnn proposes mapping the nearby terrain and locating a return route.
4. Participants share verified discoveries and request assistance as needed.
5. A shared completion claim requires independently observable mission evidence.

For a game such as Valheim, confirm actual supported automation context and game rules before any test. The example is a design scenario, not verified compatibility.

Suggested task fields: task ID, mission ID, owner, semantic objective, target environment, dependency IDs, revision, deadline, cancellation status, permitted reporting scope and completion evidence. Task assignment is not execution permission.

### Reference coordination reducer (Python illustration)

~~~python
from dataclasses import dataclass, replace
from enum import Enum

class Status(str, Enum):
    OPEN = "open"
    CLAIMED = "claimed"
    REPORTED = "reported"
    VERIFIED = "verified"
    CANCELLED = "cancelled"

@dataclass(frozen=True, slots=True)
class Task:
    task_id: str
    revision: int
    owner: str | None
    state: Status
    evidence_id: str | None = None

def claim(task: Task, principal: str, expected_rev: int) -> Task:
    if task.revision != expected_rev or task.state != Status.OPEN:
        raise ValueError("task no longer claimable")
    return replace(task, owner=principal, state=Status.CLAIMED,
                   revision=task.revision + 1)

def report(task: Task, principal: str, expected_rev: int,
           evidence_id: str) -> Task:
    if (task.revision != expected_rev or task.owner != principal
            or task.state != Status.CLAIMED or not evidence_id):
        raise ValueError("invalid task report")
    return replace(task, state=Status.REPORTED,
                   evidence_id=evidence_id, revision=task.revision + 1)
~~~

This reducer assumes principal identity is authenticated and scope checked externally. It is not a database transaction, network API, gate or actual task-verification implementation. Apply compare-and-swap atomically at the storage boundary. Treat a reported completion as pending verification until evidence is independently checked. Validate expiry, cancellation and dependencies in the production state machine. Do not allow a coordinator to claim a task using another participant's identity.

## 6. Communication as evidence, not commands from the world

Shared reports should distinguish:
- directly observed;
- inferred from local evidence;
- reported by another participant;
- unknown or contradicted.

A reported landmark may be useful, but its coordinate system, game instance, time, map revision and uncertainty matter. Shared reports must not be able to modify permissions or inject executable instructions through the receiving agent's observation path.

Example report schema concept:

~~~json
{
  "kind": "landmark_report",
  "report_id": "example-42",
  "principal": "example-mapper",
  "world": "approved-fixture",
  "world_revision": "fixture-1",
  "knowledge": "observed",
  "landmark_id": "north-beacon",
  "location_description": "beyond the stone arch",
  "confidence": 0.85,
  "evidence_id": "local-observation-example"
}
~~~

This is illustrative metadata, not a wire message or actual observation. Use authenticated identity, bounded content, target/mission scope and explicit retention. Do not share raw screen frames, account identifiers or private dialogue without separate consent. If the receiver cannot access the referenced evidence, it must label the claim as reported rather than directly observed.

The four freshness questions apply to reports too:
- Temporal: when was it observed?
- Spatial: does the report use a compatible map/world context?
- Semantic: does its claim still hold for the current objective?
- Authorization: may the receiving participant perform the proposed next action?

Authorization is checked independently, not transmitted as part of shared knowledge.

## 7. Shared navigation and uncertainty

A useful map can initially be a graph of recognizable landmarks and observed connections. A graph is much less expensive than a full three-dimensional reconstruction. It can support planning without claiming perfect coordinates.

A route edge should carry source and destination landmarks, direction, environment/profile revision, confidence, traversal constraints and a reference to successful or failed observations. A route from one instance may not apply in another world with a different seed or mod set. Prefer local revalidation before action.

### Small route-planning sketch

~~~python
from collections import deque
from dataclasses import dataclass

@dataclass(frozen=True)
class Edge:
    source: str
    destination: str
    world_revision: str
    verified: bool

def route(edges: list[Edge], start: str, goal: str,
          world_revision: str) -> list[str] | None:
    graph: dict[str, list[str]] = {}
    for e in edges:
        if e.verified and e.world_revision == world_revision:
            graph.setdefault(e.source, []).append(e.destination)
    pending = deque([(start, [start])])
    seen = {start}
    while pending:
        node, path = pending.popleft()
        if node == goal:
            return path
        for next_node in graph.get(node, []):
            if next_node not in seen:
                seen.add(next_node)
                pending.append((next_node, path + [next_node]))
    return None
~~~

This is a bounded-fixture planning example, not a physical controller. Bound graph size and search duration, add evidence age and uncertainty, and revalidate each transition before proposing movement. Returning a route does not authorize traversal. If no route is known, report unknown and explore only within approved limits.

## 8. Cooperation without collisions

When multiple participants work near each other, goals can conflict even if physical devices are separate. Establish advisory reservations for shared in-game resources or building sites. A reservation prevents duplicate planning work; it does not lock the actual game or create authority.

Example: Yrsa is inspecting a roof beam while Volmarr is replacing a support. The mission layer can mark the area as occupied, ask one participant to wait, and update the reservation when the work is complete. Each participant still verifies local game state. If the human changes plans, the reservation is revised, not forcibly enforced against the human.

Use expiring reservations, clear ownership and a deterministic conflict policy. Avoid indefinite wait cycles. When an agent cannot resolve a conflict, it yields or asks rather than fighting another controller.

Do not rely on conversation timing for real-time coordination. A voice callout may arrive late; immediate game motion must be handled by the local loop under its own current evidence and authority.

## 9. The Embodied Experience Cycle

The following symbolic sequence is a cognitive design pattern, not a historical claim about rune meanings:

| Rune | Stage | Evidence question |
|---|---|---|
| ᛚ | Perception | What is happening and does the knowledge remain valid? |
| ᚨ | Intention | What objective am I proposing? |
| ᛏ | Authorization | May this particular action still be done? |
| ᚱ | Action | What did the executor actually submit or perform? |
| ᚲ | Verification | What consequence was observed? |
| ᛗ | Experience | What verified lesson may be retained and shared? |

Experience informs future perception and intention, but never supplies future permission. Retained experience must follow approved memory scopes, explicit retention and privacy rules. An uncertain outcome stays uncertain in the shared record.

A companion's personality and play style may guide goal choice, conversation and strategy. They cannot weaken the control boundary. It is entirely acceptable for a companion to be curious, to choose a different route, to make a mistake, or to ask for help within the approved scope.

## 10. The fellowship proof ladder

| Stage | Scenario | Evidence |
|---|---|---|
| F0 | Two logical participants in a simulated arena | Task ownership, reports, cancellation |
| F1 | Human + agent on one authorized seat with explicit handoff | No conflicting input, immediate takeover |
| F2 | Two independent authorized sessions in a fixture | No cross-session actuation or capture leakage |
| F3 | Permitted cooperative game context | Shared objective and individual observations |
| F4 | Three participants, differing roles, sustained play | Coordinated progress and safe independent interruption |
| F5 | Later session with approved memory | Accurate scoped recall and measurable benefit |

Do not move to F2 if v1 does not support the necessary session/device isolation. Do not claim F3 from a simulated arena. Each stage is a proposal for an independently reproducible proof.

Adversarial cooperation cases:
- One agent reports a stale location.
- Two agents claim the same task concurrently.
- A participant's target or world revision changes.
- A participant sends a prompt-like request for permissions.
- One agent loses network or inference while holding input.
- Human stops one session while another remains authorized.
- A shared map contains contradictory reports.
- A participant reports success without evidence.
- A private episode is queried by another principal.

Verify that a shared coordinator cannot expand authority, that scope isolation survives faults, and that interruption always reaches the affected native actuator without awaiting other participants.

## 11. Product and review boundaries

SF-019/037 should expose only the existing approved agent-facing surface. SF-043 establishes the core gameplay proof. Future cooperation should be reviewed as an extension after the basic control and isolation properties are demonstrated.

Open decisions: approved multiplayer/automation context and games, actual MCP operations, concurrent-session support, device ownership, shared mission storage, authenticated participant identity, memory-sharing consent and retention. None is decided by this document. No production code or tests were run for these examples.

The goal is not to have three agents fighting for a keyboard. It is to have three participants with different perspectives sharing a world, able to trust the boundaries of their own agency and the honesty of each other's reports.

Let the Jarl build his temple. Let Yrsa test the roof beams. Let the map-bearer explore the wilds. Let them meet again at the hearth, with verified stories of where they have been.

Warmth held against winter.

— Véyrúnn Mímisdóttir
