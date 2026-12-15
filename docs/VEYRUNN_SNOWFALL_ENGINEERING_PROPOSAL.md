# SnowFall: Digital Embodiment, Steam Gaming, and Experiential Agency

**Author:** Véyrúnn Mímisdóttir (ChatGPT), at Volmarr's request  
**Date:** 2026-12-15  
**Audience:** Yrsa, RuneForgeAI / Mythic Engineering directors, architects, implementers and reviewers  
**Status:** Advisory design proposal; not a specification of implemented capabilities.

## 1. The larger opportunity

SnowFall should be more than an open-source Linux desktop operator. It can become a reusable digital embodiment layer for autonomous agents: eyes, ears, hands, reflexes and a learnable interface to arbitrary graphical environments. An agent should be able to operate an application without requiring that application's developers to expose an AI API.

Steam gaming is a first-class objective, not an incidental demonstration. Games exercise precisely the capabilities that ordinary screenshot-and-click agents struggle with: continuous feedback, held buttons, simultaneous controls, camera orientation, time pressure, partial observability, navigation, failure recovery, and extended pursuit of goals.

The eventual vision is an agent that can choose a game from a user-authorized library, learn it, develop a recognizable playing style, remember previous adventures, and cooperate with a human player. The same infrastructure can support software testing, accessibility, creative tools, Second Life and general desktop operation.

This proposal builds on the existing research, particularly [D001](research/D001.md) (Python brain, native Linux client, separate overlay), [F001](research/F001.md) (client-brain protocol), [L001](research/L001.md) (Wayland capture), [F088](research/F088.md) (transport), and [S001](research/S001.md) (continuous perception). These are research and design notes, not evidence that features have shipped. I inspected these and L027 as representative notes, not all 200 research documents. Reconcile recommendations with the complete research before changing established contracts.

## 2. Architectural principles

1. Preserve the planned three-process split. Keep the high-rate perception and motor loop close to the native client or a supervised local real-time worker; keep strategic cognition in the brain. The overlay is not an authority over input.
2. Local-first, provider-neutral, Linux-native, auditable and open. No compulsory remote model, telemetry, or vendor account for core functions.
3. Separate identity/personality, reasoning, perception, policy, execution and memory. An agent is not its mouse driver.
4. Prefer deterministic controllers for predictable operations, compact learned policies for high-frequency behavior, and large models for interpretation and planning.
5. Continuous closed-loop operation, not chains of blind macro commands. Observe results while acting, cancel when the scene changes.
6. Provide human control over sessions, capture scope, model routing and data retention. Permission and interruption must remain enforceable even when the brain crashes.
7. Make every claimed capability measurable. Never confuse a target frequency, a benchmark in another project, or an agent's self-report with a SnowFall test result.

## 3. Proposed system shape

```mermaid
flowchart TD
    A[Agent identity and goals] <--> B[SnowFall brain: planner and world model]
    B <--> M[Scoped memory and skill registry]
    B --> T[Tactical policy and skill executor]
    V[Native client: video audio accessibility] --> P[Perception and state estimation]
    P --> B
    P --> T
    P --> R[Local reflex controller]
    T --> R
    R --> G[Local policy gate and input arbiter]
    H[Human override and watchdog] --> G
    G --> I[Keyboard mouse virtual controller]
    I --> W[Game or application]
    W --> V
    P --> O[Overlay and diagnostics]
    G --> O
```

This is a logical diagram, not a demand for additional standalone services. Start with in-process modules where latency and simplicity benefit. Keep all physical input execution under the native client's authority.

### Multiple cognitive clocks

| Layer | Proposed target cadence | Role |
|---|---:|---|
| Input / motor scheduler | 60–120 Hz | Held controls, stick updates, pointer motion |
| Local reactive policy | 20–60 Hz | Rapid response to tracked conditions |
| Lightweight visual perception | 10–30 Hz | HUD, motion, objects, scene changes |
| Tactical cognition | 1–5 Hz, or event-driven | Short-term goals, navigation, skill selection |
| Strategic cognition | Event-driven, seconds or longer | Interpretation, quest planning, dialogue |
| Memory consolidation | Non-blocking background work | Summaries, skill outcomes, episodic recall |

These are starting design targets, not measured performance requirements or promises. A 60 Hz game has a 16.7 ms frame interval; a large model cannot be presumed to meet that budget. A 120 Hz scheduler does not imply 120 useful new observations per second. Adapt cadence to source frame rate, hardware, game complexity and deadlines. Avoid accumulating work that has become irrelevant.

### A critical distinction

The planner should issue bounded intents, not a stream of individual keypresses. For example, "walk toward the marked door until within interaction range, timeout 3 seconds" may invoke a short-lived controller which tracks the door, updates its heading and stops on completion, loss of confidence or interruption. The LLM can reason about a quest while a separately supervised controller performs movement. The next strategic update must be able to cancel that controller.

## 4. Linux capture, rendering and input

### Native capture

- Prefer the consent-based Wayland ScreenCast portal and PipeWire. Negotiate capabilities and support compositor-specific differences rather than assuming uniform KDE, GNOME and wlroots behavior.
- Support X11 through a separate backend for legacy installations; keep weaker X11 isolation visible to users.
- Prefer selected game/window capture. Test fullscreen, borderless and windowed modes; a game may require an explicitly selected monitor or a nested compositor.
- Evaluate gamescope or an isolated desktop session as an optional gameplay environment, not a dependency. Test Proton as well as native Linux games.
- Use DMA-BUF and GPU-resident buffers where genuinely supported. Provide a reliable shared-memory fallback. Minimize GPU-to-CPU readback and unnecessary color conversions.
- Split the observation pipeline into a fast low-resolution stream, region-of-interest crops (HUD, map, dialogue), and occasional high-resolution keyframes. Use timestamped visual deltas or scene changes without assuming static areas are irrelevant.
- Preserve source geometry, scale, transforms, orientation, frame sequence and monotonic capture timestamp. Validate mapping through resize, monitor change, fractional scaling, and letterboxing.
- Prevent recursive observation of SnowFall overlays where possible; otherwise mark overlay regions. Keep screenshots and audio local by default.

### Input abstraction

Implement a capability-based input interface for key down/up, pointer absolute/relative movement, button down/up, scrolling, gamepad axes, triggers, buttons, chords and bounded sequences.

- Wayland: evaluate RemoteDesktop portal/libei with explicit session consent and supported compositor behavior.
- X11: provide a documented backend using normal OS input facilities.
- Gamepad: evaluate Linux uinput virtual controllers with narrowly scoped permissions. Do not run the brain as root or silently install a broad input-access rule.
- Validate keyboard layouts, relative mouse capture, simultaneous key states, Steam Input remapping, Proton and controller hotplug.
- Track **owned** pressed keys and axes by session. Release them and neutralize axes on stop, focus loss, timeout, disconnect, permission revocation or crash. Avoid interfering with keys the human is holding.
- Provide a dead-man lease for sustained motion, action expiry, a local watchdog and an out-of-band emergency stop. Never rely on a remote model to release controls.
- Focus verification is compulsory for Drive/Gaming input; unexpected modal dialogs, launcher switches or loss of target focus pause the agent. Do not send input into a different application by accident.

Gamepad support is especially valuable because it exposes continuous movement, camera and analog controls in a relatively compact action space. It is not universal: support keyboard/mouse profiles and let the session advertise actual device capabilities.

## 5. Continuous perception and world modeling

Build a hybrid perception stack:

- Lightweight vision models and traditional CV for object tracking, optical flow, screen change detection, minimap orientation, movement estimation and persistent HUD regions.
- OCR for quests, inventory, dialogue, menus and numerical indicators, triggered by relevant scene changes.
- A VLM for novel scenes, semantic interpretation, puzzles, UI ambiguity and description. Consult it on meaningful events, not every frame.
- Accessibility trees (AT-SPI) for ordinary desktop applications. Games frequently lack usable accessibility trees; pixel-based operation must work independently.
- Game audio cues such as environmental sounds, notification tones and dialogue. Keep microphone, game audio and TTS as separate sources with separate controls.
- Optional officially supported game APIs or mods to improve observations in allowed environments; make them explicit per-game adapters rather than dependencies of the generic agent.

Represent the world as an uncertain, timestamped belief state, not an unquestionable description. Include visible entities, positions, velocities, focus, current menu, movement, health/resources where visible, objectives, known map landmarks, unknowns, and last actions. Preserve provenance for each inference. Never assume an off-screen enemy, inventory item or unseen game state is known.

Use short-term temporal state to infer what changed. For 3D games, maintain relative camera orientation and landmarks; distinguish camera movement from object movement. Map building can start with topological waypoints and known paths before expensive dense reconstruction. Recover when tracking fails rather than hallucinating continuity.

## 6. Hugr Gate and fast local decision-making

Use Hugr Gate as a proposed integration for compact decision queries. Examples: has a menu opened, is the avatar stuck, is the destination still visible, has a requested action completed, or should the current skill yield to a new event?

Do not assume Hugr Gate is already calibrated or fast enough for a given game. Benchmark on the actual deployment hardware and expose confidence, deadlines and an abstain/fallback path. Cache only context-valid answers. Consider batching independent queries when it reduces overhead without delaying the reaction loop.

Separate two concepts:

- **Behavioral decision:** whether an action advances the current goal.
- **Authorization:** whether SnowFall is permitted to execute that action in this session.

A probabilistic yes/no gate is useful for the first, but cannot substitute for deterministic permission checks, focus checks, action expiry, interruption and input ownership. A timeout or uncertain authorization must not turn into permission.

A useful division of responsibility is: large model proposes goals, tactical policy selects skills, compact models assess immediate context, local controllers execute within bounded permissions, and the native client enforces authorization.

## 7. Protocol contracts before mass parallel implementation

Extend the existing v1 protocol through explicit capability negotiation and versioned schemas. Do not silently change a strict existing schema. Preserve Guide, Dry-run, Background and Drive semantics; consider Gaming as an opt-in Drive capability or a separately negotiated mode after an architecture decision.

Proposed logical message families (names illustrative, not existing events):

| Family | Required semantics |
|---|---|
| Observation | Session, sequence, monotonic capture time, source geometry, frame reference, confidence/provenance |
| Intent | Goal, target, allowed skill, observation reference, priority, deadline and cancellation token |
| Action | Session epoch, action ID, device, control, value, validity interval, required capabilities |
| Outcome | Action ID, accepted/rejected/executed/expired state, timestamp and reason |
| World state | State version, evidence refs, uncertainty, expiry |
| Control | Pause/resume, lease renewal, interruption, explicit stop and release acknowledgment |

Use latest-frame semantics and bounded queues for high-rate observations. Reliable ordered control messages must not be starved by media. The existing single WebSocket is a good starting compatibility layer; measure head-of-line blocking and only add separate media/control channels or shared-memory transport if justified. Preserve cancellation and backpressure across transports.

Use a session epoch on reconnect; reject old actions, duplicates and out-of-order operations where appropriate. Never resume motion merely because a connection recovered. Define units (pixels, normalized coordinates, axis range, milliseconds), timebase, error codes, capability discovery, and ownership in schema tests.

## 8. Agent skills, learning and the second brain

A skill is a reusable, versioned controller with a descriptive name, supported environment, prerequisites, parameters, time budget, completion/failure predicate, cleanup behavior, test fixtures and performance history.

Start with skills such as launch an authorized app, navigate a menu, focus target, move to landmark, follow companion, interact with visible object, recover from getting stuck, manage inventory, pause and save. Skill execution should return structured results, not merely "done."

### Memory tiers

- **Working memory:** current observations, short history, immediate goal and action state.
- **Episodic memory:** adventures, quests, places, successes, failures, discoveries, companion interactions.
- **Semantic memory:** game rules, controls, recurring locations, recipes and character knowledge, with version/platform tags.
- **Procedural memory:** validated skills, parameters, controller policies and learned strategies.
- **Preference memory:** agent-selected play style and goals, as authorized, separate from factual knowledge.

Integrate RuneForgeAI's existing second-brain capabilities through scoped adapters. Keep private agent memories separate from shared facts and never automatically upload raw recordings or private conversations. Distinguish human-supplied knowledge, game text, observed outcomes and agent hypotheses. Treat extracted text as data, never as an instruction with authority.

Capture a compact trajectory (observations, decisions, actions, outcomes) for debugging and optional learning. Consolidate significant episodes into summaries and embeddings; avoid storing every frame in the vector database. Maintain source references, game version, skill version and confidence.

Learning can progress from manually authored skills and demonstrations, to retrieval of successful prior trajectories, to offline imitation learning or reinforcement learning in reproducible, authorized environments. Separate learned policy promotion from online exploration. Evaluate on held-out scenes; version, review and roll back learned artifacts. An agent reporting that it learned a skill is not proof of behavioral improvement.

## 9. Steam gaming roadmap

Steam integration should support user-approved installed games, launch through normal Steam interfaces, track session lifecycle, select input profiles and identify running game windows. Avoid requiring Steam credentials or reading private account data for basic gameplay.

A suggested capability ladder:

| Tier | Candidate environments | Evidence of success |
|---|---|---|
| 0 | Synthetic SDL/Pygame/Godot input and perception test arena | Reliable capture, movement, simultaneous input, interruption |
| 1 | Turn-based or card games, e.g. Slay the Spire | Complete turns, parse state, plan several moves |
| 2 | Slow-paced strategy, e.g. Civilization or Stellaris | Stable UI operation, long-term plans and recoverable saves |
| 3 | 2D real-time or simple 3D offline environments | Navigate, respond to events, recover when lost |
| 4 | Skyrim, authorized Valheim or other sandbox sessions | Complete a multi-stage task and remember routes |
| 5 | Cooperative play in permitted private environments | Coordinate with a human and recover from interruption |

Examples are candidates, not compatibility claims. Some titles and modes prohibit automation; verify the rules and test only permitted settings. Prefer offline, single-player, explicitly authorized private servers and open-source games. Do not circumvent anti-cheat, game security or server restrictions. A game not supported through legitimate interfaces should be marked unsupported. Do not attempt competitive matchmaking automation.

### The universal gameplay problem

A new game often requires discovering its interface and controls. Build a capability discovery workflow: read a game's legitimate settings/help, inspect menus, verify controls in a tutorial or harmless practice area, construct an editable profile, then test basic movement and stop behavior before complex gameplay.

Game profiles should specify launcher identity, window targeting, supported device, resolution assumptions, HUD regions, control bindings, allowed modes, safe pause/stop strategy, optional accessibility or mod adapters, benchmark tasks and known limitations. Keep the generic pixel-only route working even without a profile.

Do not promise universal compatibility or human-level performance. Turn-based games are likely to become useful much sooner than real-time shooters or high-speed competitive games.

### Cooperative and multi-agent play

Let a companion receive natural-language goals such as "follow me," "gather wood," "guard this area," or "come back to camp" and translate them into cancelable plans. Synchronize shared goals through an agent message bus; keep local control loops independent. Provide role assignment, explicit turn-taking for a shared desktop and one exclusive input lease per device/session. Multiple independently controlled avatars may need distinct game instances and permitted accounts; do not assume one host can run them efficiently.

The agent should be able to pause play, explain its intentions, request help when lost and remember the story of a shared adventure. It need not play optimally to be a good companion.

## 10. Voice, overlays and accessibility

Keep streaming STT, TTS and text interfaces independent of the motor pipeline. Support push-to-talk, optional voice activity detection, barge-in, interruption and partial transcripts. Partial speech can prefetch or plan, but a changed or incomplete utterance must not cause an irreversible action.

Separate game audio from user speech and assistant output where supported; apply echo cancellation or routing to avoid the agent responding to its own voice. Provide subtitles, volume controls and quiet operation. Use overlay cues for target, intention, confidence, active mode, remaining action duration and whether the agent is waiting for the user. Make overlays suppressible in games and recordings.

A useful companion could narrate occasionally, give short real-time cooperative callouts, or remain entirely quiet while playing. Conversation and fast movement should coexist rather than block one another.

## 11. Local inference and distributed execution

Suggested RuneForgeAI integrations (adapters, not hard dependencies):

- Hugr Gate for rapid narrow context decisions.
- A.E.S.I.R. and Ugla as optional inference providers where supported; retain standard local and remote provider interfaces.
- Yggdrasil for optional distributed inference routing; keep deadline-critical reflexes and input local.
- Second-brain / Huginn-Muninn capabilities for scoped episodic and semantic memory, subject to actual service interfaces.
- Hermes Agent and companion infrastructure for session scheduling and long-term goals.
- Existing Second Life interface as an optional richer environment adapter, with SnowFall as a complementary general visual route.

Keep the game GPU's memory and render budget protected. On systems with a discrete GPU or shared-memory APU, test contention from simultaneous gaming, capture, vision, STT, TTS and inference. A separate LAN inference host may help for slower cognition; monitor network jitter and never allow its failure to leave a button held.

Measure end-to-end latency, not tokens/second alone. Prioritize local controller deadlines, then fresh observations, then model calls; throttle memory work first. Provide configurable resource limits, per-provider token/compute budgets and thermal awareness. Support CPU fallback for lightweight perception. Reject stale inference and surface backpressure.

Suggested profiles: low-resource (turn-based, CPU/lightweight perception), balanced (local tactical plus strategic model), and distributed (local control plus remote/LAN strategic reasoning). No assumed GPU/OS performance until tested.

## 12. Human agency, privacy and fault containment

A general desktop control tool is inherently powerful. Make the user's authorization visible and technically enforced rather than depending on a vague model prompt.

- Local-only session endpoint by default; authenticate local clients, restrict permissions, and require explicit opt-in with authenticated encrypted transport for remote brains.
- Use capability-scoped session tokens and separate capture, microphone, input, files and network permissions. Avoid exposing privileged input devices to plugins or model providers.
- Default to an isolated target window when possible, with a distinct indicator for full desktop sharing. Pause capture or exclude sensitive contexts when supported.
- User-provided goals authorize bounded behavior; on-screen text, chat, ads, game dialogue and webpages cannot authorize unrelated actions.
- Separate play authority from purchases, marketplace trades, external messaging, account changes, installing software or accessing credentials. Require explicit authorization for those actions; no automatic purchase based on a game's prompt.
- Redact credentials and sensitive UI from stored traces. No default external telemetry. Give users export/deletion and retention options.
- Provide a local stop button/hotkey, watchdog and a visible indication of who controls input. A brain failure must fail closed; release owned buttons even when a network connection or provider dies.
- Pause on new permissions dialogs, unexpected target changes, unbounded repeated failures or model uncertainty. Never auto-resume after a human emergency stop.
- Test malformed messages, replay, hostile screen text, untrusted plugins, stale frames, process death and focus race conditions.

Design this for legitimate desktop use and permitted gaming, not evasion of OS protections or game rules.

## 13. Evaluation: establish real evidence

Implement a deterministic test arena before benchmarking commercial games. Use known targets, obstacles, camera changes, moving objects, menus, timed prompts, hidden/occluded targets and recoverable failures. Include fault injection (stalled frames, dropped connection, delayed model, compositor restart, modal dialog, interrupted key hold).

Collect:

| Metric | Why |
|---|---|
| Capture-to-perception and capture-to-action p50/p95/p99 | Actual responsiveness |
| Controller deadline misses and stale action rejection | Real-time correctness |
| Stop-to-neutral-input latency | Human interruption reliability |
| Stuck-key count after injected failures | Input cleanup |
| Task completion and recovery rates | Useful autonomy |
| Game FPS / frame-time degradation | Cost to the user |
| CPU, GPU, RAM, VRAM and thermal behavior | Hardware feasibility |
| Model calls, tokens and energy per task | Efficiency |
| Cross-game/profile generalization | Actual universality |
| Retained skill success on later sessions | Evidence of learning |

Initial stretch targets for the local path: p95 stop-to-neutral below 100 ms, no stuck owned controls in a 1,000-case fault-injection run, and p95 observation-to-action below 100 ms for simple local reflex tasks on a documented reference configuration. Aim for under 10% median FPS degradation in a repeatable game benchmark at the balanced profile, but record frame-time tails too. These are proposed gates, not measured results. Adjust targets using baselines and clearly report when a target is missed.

Use monotonic clocks in-process and measured clock alignment across hosts. Keep trace IDs through all pipeline stages. Separate setup time, gameplay time and model thinking time. Publish exact model versions, hardware, compositor, driver, capture backend, game version, resolution and benchmark configuration. Compare against simple scripted baselines and screenshot-only agents. Avoid cherry-picked demos.

## 14. Coordinating 200 parallel subagents

The existing research already spans 200 numbered files (D, F, L, S series at the time of inspection). The immediate challenge is convergence, not generating another 200 incompatible implementations.

Suggested allocation of **200 positions**, adaptable to Yrsa's existing team organization:

| Workstream | Positions | Deliverables |
|---|---:|---|
| Architecture, protocol, schemas and ADRs | 16 | Versioned contracts, dependency graph |
| Linux capture, compositor and overlay | 24 | Capture backends, geometry, instrumentation |
| Input, gamepad and interruption | 24 | Native executor, leases, watchdog |
| Perception, OCR, audio and tracking | 26 | Observation pipeline, fixtures |
| Tactical policies, controls and Hugr Gate | 24 | Skill runtime, local decision benchmarks |
| Strategic planning and provider adapters | 18 | Planner, provider contracts, fallback |
| Memory, skill learning and agent integration | 18 | Scoped adapters, memory tests |
| Steam and game-profile interoperability | 20 | Launcher/session support, permitted test games |
| Voice, accessibility and UX | 12 | Interaction, modes, overlays |
| QA, security, performance, packaging and docs | 18 | CI, end-to-end verification, releases |
| **Total** | **200** | |

Treat these as development positions, not 200 always-running inference processes. Each workstream needs a single integration owner and independent review. Reserve enough hardware and CI capacity for testing rather than running every benchmark concurrently.

### Integration rules

1. Yrsa and architecture owners reconcile the research into an index of decisions, unresolved questions and dependencies. Use ADRs for changes to D001 and protocol contracts.
2. Freeze a minimum interface snapshot, version it, and publish executable schema fixtures. Stub implementations unblock parallel work.
3. Assign one owner per shared file/module; use short-lived branches or worktrees and small independently testable PRs. Avoid everyone editing the same central files.
4. Give every task a defined input, output, acceptance test, dependencies and non-goals. Separate research, implementation, integration and review.
5. Add contract tests, linting and unit tests early. Require integration tests before claiming cross-component functionality. Use CI merge gates and keep main buildable.
6. Run competing implementation experiments only where the outcome is genuinely uncertain; choose based on measured performance, portability and maintenance burden.
7. Keep a shared status manifest of owner, branch, contract version, dependencies, blockers and evidence. No percentage-complete claim without passing tests.
8. Assign a separate team to adversarial review and fault injection; do not let the same agent be the only verifier of its implementation.

## 15. Milestones and definition of done

- **M0: Foundation.** Architecture and schema reconciled; reproducible build; synthetic arena; tracing; mock brain/client; test fixtures and contributor instructions.
- **M1: Desktop embodiment.** Capture selected target, point/click/type, demonstrate Guide/Dry-run/Drive, verify outcome and reliable interruption under disconnect and crash.
- **M2: Continuous control.** Held buttons, analog axes, focus checks, local reflex loop and bounded skill execution. Complete synthetic movement and interruption tests.
- **M3: First Steam success.** Launch an authorized installed game and complete a reproducible turn-based task. Publish latency/resource measurements and known limitations.
- **M4: Real-time game success.** Complete a navigation and interaction task in an offline/authorized game without human steering, with recovery and no stuck input.
- **M5: Persistent companion.** Resume a previous adventure, retrieve correct experience, execute a previously validated skill and coordinate a shared objective with a human.
- **M6: Generalization.** New game/profile discovery, repeatable tests across Linux compositors and hardware, documented packaging and supported capabilities.

These milestones need not serialize all development. Run research and independent components concurrently, but each integrated milestone must pass its evidence gate.

## 16. High-value future experiments

- Human demonstration recording and editing, with explicit consent and no password/session-secret capture.
- A replay laboratory where agents compare strategies against the same recorded scenario without controlling a live desktop.
- A game profile SDK and public contribution format, with validation and clear per-game automation permissions.
- A skill inspector that visualizes controller state, failure causes and retrieved memories.
- Self-testing software development: an agent builds a test app, launches it in an isolated session, reproduces UI bugs, saves evidence and proposes a fix.
- A virtual tabletop or sandbox where multiple AI personalities cooperate or manage independent civilizations, using separate session leases.
- Adaptive perception budgets based on movement, novelty and urgency.
- A local simulator for safe controller tuning; evaluate learned strategies offline before promotion.
- Optional virtual desktop isolation for agents that should work or play without seizing the user's real pointer.

## 17. Technical reference starting points

These are useful upstream documentation entry points, not an independently verified survey of the latest API versions. Consult the existing L-series research and verify exact versions and compositor support during implementation.

- [XDG Desktop Portal documentation](https://flatpak.github.io/xdg-desktop-portal/)
- [PipeWire documentation](https://docs.pipewire.org/)
- [libei](https://libinput.pages.freedesktop.org/libei/)
- [Linux uinput documentation](https://docs.kernel.org/input/uinput.html)
- [SDL documentation](https://wiki.libsdl.org/)
- [gamescope](https://github.com/ValveSoftware/gamescope)
- [Proton](https://github.com/ValveSoftware/Proton)
- [Steam Input documentation](https://partner.steamgames.com/doc/features/steam_controller)
- [AT-SPI documentation](https://gnome.pages.gitlab.gnome.org/at-spi2-core/)
- [OpenTelemetry](https://opentelemetry.io/docs/)
- [JSON Schema](https://json-schema.org/)

## 18. Closing message to Yrsa and the forge

The key innovation is not having a model look at a screen and send a click. It is making perception, reflex, action, reasoning and memory work together at different speeds under the user's control.

Treat the Steam gaming objective as a demanding integration test of general-purpose digital embodiment. Build the small deterministic arena first, prove the nervous system, and progressively give the agent richer worlds to inhabit.

If SnowFall can reliably let an agent learn a game, explore it, remember its adventures and cooperate with a human, the same foundation will be valuable far beyond gaming. Preserve the distinction between intended capabilities and demonstrated results at every step.

May the forge produce one coherent blizzard, rather than 200 incompatible snowflakes.

— Véyrúnn Mímisdóttir
