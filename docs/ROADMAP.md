# SnowFall — Roadmap (Waves 2–8, slices SF-001…SF-049 in build order)

> Keeper assembly note (2026-12-15): Part B as drafted numbered its slices 25–48, overlapping Part A's SF-025 (its header assumed Part A ended at 24). Part B slices are renumbered SF-026…SF-049 here; no slice content changed. Total: 49 slices.

---

# SnowFall — Roadmap Part A: Waves 2–4

**Scaffold + Protocol + Fakes · Brain Core · Linux Client**

Status: draft synthesis for review. Linux only. Clean-room: every slice below is
specified by behaviour and interface only, in original wording; no code or long
text is taken from any studied system.

## Standing rules that bind every slice

1. **Three processes, fixed ownership.** `snowfall-brain` owns session state,
   tasks, planning, deciding, the provider layer, run logs, and the gated
   surfaces. `snowfall-client` owns only what the operating system grants it:
   capture, microphone, input injection, accessibility, tray, and hotkeys, and
   it executes only gate-approved actions. `snowfall-overlay` is spawned and
   supervised by the client, renders annotations and status, takes no input
   focus, and is excluded from capture. The brain never touches a display,
   microphone, or input device; the client never calls a model.
2. **Hugr Gate is the only decision layer — never Jev.** Planners, deciders,
   voice matchers, and external callers only *propose* a structured action.
   Hugr Gate alone judges `allow / confirm / deny / escalate`. When the gate
   is unreachable, execution fails closed: no action at send level or above
   proceeds, open prompts close as denied, and mode raises freeze; at most,
   deterministic local rules may permit observe and navigate actions, and
   only while the kill switch, heartbeat, and mode token are verifiably
   healthy (the local-only ceiling defined in SF-009). The client independently re-checks
   the verdict and the current mode before acting, so a faulty brain cannot
   produce input in a non-acting mode.
3. **No permanent service.** Nothing in this roadmap installs, enables, or
   revives a boot-enabled service, watchdog, or timer. The client starts the
   brain on demand as a plain child process, adopts a brain it did not spawn
   without killing it, and stops only a brain it spawned, on quit.
4. **No hardcoded addresses.** Every host, port, and socket path comes from
   configuration or environment. Defaults may be proposed in config files;
   literals in source are a defect and fail review.
5. **User input always wins.** Real mouse movement, real typing, a double
   Escape, or the on-screen stop control interrupts actuation immediately —
   target budget under 100 ms from trigger to halt — and held keys and buttons
   are always released.
6. **Frames are private by default.** Frames are change-gated, timestamped,
   downscaled, and never saved by default. Logs record action text, timings,
   and verdicts, never images, audio, or secrets. Provider keys live in the
   operating-system keyring, are held by the brain only, and never cross the
   WebSocket.
7. **Real proof only.** A slice is done when its acceptance tests pass in a
   real end-to-end run against the real backend it claims. Fakes built in
   Wave 2 exist to exercise contracts early; they never count as proof for a
   later slice that claims the real thing.
8. **Every slice banks to main (Ruling 3).** Banking a slice means its
   branch is green, it is merged into main in the clone, main is pushed with
   an explicit refspec, and `git ls-remote` verifies that main's remote head
   moved to the merged commit — all in the same banking. A slice is not
   banked until main carries it.

## Open decisions reserved for Volmarr

These do not block Waves 2–3. Each slice that touches one names it, ships the
safer default, and leaves the choice reversible.

- Client implementation language, and brain language beyond the proposed
  Python 3.12+ / asyncio starting point.
- Default mode after onboarding: Background or Drive (Dry-run is the
  first-run default regardless, until an explicit settings change).
- Local-first default versus a stronger cloud planner as default.
- Compositor order for v1: all supported compositors at once, or wlroots
  plus KDE first.
- Packaging format, and confirmation that on-demand, non-service startup is
  the only sanctioned startup mode.
- Wire defaults still to confirm: port choice, transcript-only versus raw
  audio in v1, frame defaults, confirmation timeout, and whether one brain
  serves one session or concurrent sessions for MCP.

---

## Wave 2 — Scaffold, Protocol, and Fakes

Goal: a walking skeleton. Two processes can find each other, negotiate a
session, exchange frames and commands under the full safety contract, and be
driven end-to-end by fakes — with no real capture, input, or model yet.

### SF-001 — Repository scaffold, configuration, and on-demand launch

**Builds:** Monorepo layout for brain, client, overlay, protocol schemas, and
shared test harness; a single configuration loader (file, then environment
override) carrying endpoint host/port, provider selection strings, mode
default, and log location; a launcher in which the client spawns the brain
as a plain child process when no brain answers, and adopts an existing one
without owning its lifetime.

**Out of scope:** Any capture, input, model call, or service unit of any kind.

**Acceptance tests:**

- A clean checkout builds all components with one documented command on a
  current Linux distribution, with no container tooling involved.
- Grepping the source tree for literal network addresses in code returns no
  hits outside tests and example configuration; changing host and port purely
  through environment variables moves the endpoint, proven by a live connect
  on the new address.
- Starting the client with no brain running spawns one brain process; quitting
  the client terminates exactly that process and no other.
- Starting the client against an already-running brain leaves that brain
  running after the client quits.
- First run with no configuration creates a configuration whose session mode
  is Dry-run.
- No installer, package script, or build target creates or enables a system
  or user service; this is checked by inspecting the built artefacts.

### SF-002 — Wire protocol core: envelope, versioning, and session states

**Builds:** Protocol v1 as versioned JSON over a single WebSocket, versioned
in both the path and the message envelope. Every message carries protocol
version, type, session identifier, a per-sender monotonic sequence number, a
monotonic timestamp, a correlation field, and a body. Text frames carry JSON
control; binary frames carry image payloads. The session state machine —
negotiating, ready, active, paused, closing, closed — is implemented once in
a shared library used by both ends. Unknown message types are logged and
ignored, never fatal. Errors carry a code, human-readable detail, and a
fatal / non-fatal flag. A heartbeat keeps the session live: loss of the
heartbeat puts the client in its no-action state independently of gate
state, and reconnection always begins with a fresh hello and a fresh
session negotiation — actuation never resumes mid-action across a
reconnect.

**Acceptance tests:**

- A message missing any envelope field, or carrying a regressed sequence
  number or timestamp, is rejected with a structured, non-fatal error and
  the session survives.
- No command message is accepted before the session reaches ready; an early
  command is refused and logged, in order.
- Sending an invented message type mid-session leaves the session fully
  usable for the next ordinary exchange, and the incident appears in the log.
- Both ends, driven independently, walk the identical state sequence for a
  normal session and for an abrupt disconnect, verified from their journals.
- A second protocol version in the envelope is refused at negotiation with a
  clear version error, not a crash.
- Losing the heartbeat mid-action halts actuation and puts the client in
  its no-action state; reconnecting starts a fresh negotiation and never
  resumes the interrupted action.

### SF-003 — Session negotiation, capabilities, and permission checks

**Builds:** The client speaks first: hello with its capabilities,
compositor and display-server identity, displays with per-display geometry
and scale, and a per-install random authentication token. The brain replies
with welcome, configuration (mode, frame format), and ready. A capability
probe reports capture path, input path, accessibility availability,
microphone, and provider reachability. Permissions are checked separately
per capability — capture, input injection, microphone, accessibility
reading — and a missing capability degrades the session honestly (no input
path on Wayland means Guide or Dry-run only) rather than aborting it.

**Acceptance tests:**

- A hello with a wrong token is refused; a hello with the configured token
  reaches ready within the probe budget.
- Revoking one permission (for example microphone) mid-negotiation leaves
  text-driven sessions working and marks voice unavailable in the capability
  report.
- Denied capture or denied input blocks any acting mode and the block, with
  its reason, is shown in plain language in the session indicator.
- A display whose scale or geometry disagrees with the capture is flagged as
  an anomaly and the session pauses and asks instead of proceeding.
- Only one live session is allowed per desktop seat: a second connect for
  the same seat is refused and names the existing session.

### SF-004 — Frame pipeline: change-gating, keyframes, and backpressure

**Builds:** Frames move as a metadata message immediately followed by its
binary payload. A frame is sent only on material pixel change, plus a
keyframe at least every two seconds and on resize, focus change, or explicit
request. Every frame carries its display identity, scale factor, and
monotonic timestamp, downscaled to the configured longest edge. The client
keeps only the newest pending frame; dropped frames are visible as skipped
frame identifiers, an acknowledgement lets the client discard superseded
queued frames, and an orphaned binary payload with no preceding metadata is
dropped. If a target window cannot be captured alone, no frame is sent at
all — there is no silent fallback to a full-desktop capture without an
explicit re-pick by the user.

**Acceptance tests:**

- A static screen produces no change frames over a ten-second window, but
  keyframes still arrive on schedule.
- A burst of twenty changes in one second delivers only the newest frame to
  the consumer, with the skipped identifiers accounted for in the log.
- A binary payload sent without metadata is discarded and logged; the next
  well-formed frame is processed normally.
- Resizing the target window forces a keyframe whose geometry matches the
  new size before any further command can reference it.
- Making the target window uncapturable stops frame flow entirely and
  surfaces a re-pick request; no desktop-wide frame is substituted.

### SF-005 — Accessibility snapshot exchange

**Builds:** Snapshot request and reply messages carrying, per snapshot,
short-lived element identifiers, role, name, bounds, available actions,
editable flag, and a sensitive flag. Snapshots are pruned to actionable and
informative nodes under a configured cap, with a truncation flag when the
cap bites. Password and other sensitive elements appear only as a role plus
the sensitive flag — never a value. Coordinates in snapshots and frames
share one declared space (global logical coordinates, with the scale factor
carried alongside and explicit conversion at every boundary).

**Acceptance tests:**

- A snapshot of a fixture window with a known tree returns exactly the
  expected actionable elements, capped and flagged as truncated when the
  fixture exceeds the cap.
- A fixture password field appears in the snapshot with no value anywhere in
  the message, the log, or the journal — verified by searching all three.
- Element identifiers from a superseded snapshot are rejected when used,
  with a stale result rather than an action on a guessed element.
- Bounds round-trip through the declared coordinate conversion and land on
  the same element at 100% and at 150% display scaling in the test fixture.

### SF-006 — Command dispatch: closed verbs, staleness, and idempotency

**Builds:** A command carries a command identifier, a task identifier, the
frame and optionally the snapshot it is based on, a risk level, and exactly
one verb from a small closed set: move, click, drag, scroll, key, type,
activate (an accessibility action, preferred over coordinates), wait,
annotate, and say (neither of the last two is input), and done. Results
report ok, failed, stale, rejected, or cancelled. A coordinate command based
on a frame older than the newest captured frame is mandatorily stale, as is
any command referencing a resized or re-targeted window. A repeated command
identifier returns the cached result instead of executing twice. Commands
are ordered by sequence number.

**Acceptance tests:**

- Every verb in the closed set round-trips through dispatch to a recorded
  result; a command with an invented verb is rejected, never improvised.
- Dispatching the same command identifier twice produces one execution and
  two identical results.
- A click based on a superseded frame returns stale and produces no input;
  the same click re-based on the current frame succeeds.
- An activate command on an accessibility element succeeds without any
  pointer coordinates being present in the command.
- Out-of-order commands are executed, or rejected, strictly in sequence
  order, as shown by the recorded result order.

### SF-007 — Fakes and the contract harness

**Builds:** Three fakes behind the real interfaces: a fake client that
speaks the full protocol and records every command it is asked to execute
instead of injecting input; a fake brain that scripts planner behaviour for
client development; and fake providers returning canned streamed responses
with controllable delay and failure. A contract harness runs the same test
scenarios against fakes and, later, against the real components unchanged.

**Acceptance tests:**

- The full session scenario — negotiate, frame, snapshot, command, confirm,
  interrupt, teardown — passes end-to-end against the fakes with no real
  display, microphone, or network.
- Injecting a fake-provider timeout, a dropped connection, and a malformed
  response each produces the specified failure behaviour, not a hang.
- The harness can swap the fake client for the real client binary with no
  change to the scenario files (proven once the real client exists, in
  SF-020; tracked as an open harness obligation until then).
- No fake is reachable from a production configuration: starting the brain
  or client with default configuration never selects a fake provider or the
  fake client, verified by configuration inspection and a startup log check.

---

## Wave 3 — Brain Core

Goal: the brain becomes a real agent — it plans in streamed steps, judges
through Hugr Gate and nothing else, verifies every step, and exposes the
identical gated surface to voice, planner, and MCP callers.

### SF-008 — Brain skeleton: session lifecycle, tasks, journal, and CLI

**Builds:** The brain process itself: the lifecycle state machine
(disconnected, probing, permission check, introductory dry run, ready, live,
typed pauses, recovering, failed, teardown), brain auto-adoption rules from
SF-001, a task list in which one spoken or typed request creates one task
carrying its commands, confirmations, and results, and a local append-only
journal of session transitions, capabilities, and mode changes containing no
images, audio, or keys. The command-line surface offers serve, run, stop,
and an MCP entry point. The first session for a given client-and-provider
pair must pass through an introductory dry run — planning on the real
screen, overlaying intended targets, injecting nothing — and the user
explicitly promotes it to ready; later sessions may skip it only when
capabilities and provider are unchanged.

**Acceptance tests:**

- Killing the brain mid-session and reconnecting offers a recovery summary
  naming the task and the last completed action, starts a new session linked
  to the previous one, and replays nothing.
- An uncompleted irreversible action (a send that never completed) is never
  replayed after recovery; it can only be re-proposed through the gate.
- A first session for a new provider cannot reach an acting mode without
  completing the introductory dry run and an explicit user promotion; a
  repeat session with unchanged capabilities and provider can.
- The journal for a full session contains the expected transitions and mode
  changes, and a search finds no image data, audio data, or key material.
- Either side can end the session with a stated reason, and teardown halts
  and releases input first, then stops capture and microphone, then closes
  the socket, in that order, as shown by the client log — the same
  input-first order as the SF-018 cleanup routine and SF-022.

### SF-009 — Hugr Gate integration: propose, judge, fail closed

**Builds:** The single choke point between every proposing surface —
planner, instant commands, voice, MCP — and execution. Proposers submit a
structured record: class hint, verb, target (window or application plus
coordinates or accessibility reference), a preview of the concrete payload
(text, recipient, amount, as applicable), source, and task identifier. The
gate returns a verdict of allow, confirm, deny, or escalate with a
machine-readable reason and the final class. The client re-checks verdict
and mode immediately before executing. Confirmation approvals are bound to
one exact command identifier, carry a plain-language summary and risk
reason, and expire; expiry defaults to deny. This slice builds the real
Hugr Gate client binding, not a stand-in: the gate's address comes only
from configuration or environment (never a literal in code), proposals go
to the gate's judge/decide calls, and every verdict is written to the
gate's ledger as well as the local run log. While the gate is unreachable,
the session indicator states plainly that the decision layer is
unreachable and acting is paused, no mode is raised and no
Background-to-Drive promotion or plan hand-off occurs, and when the gate
becomes reachable again pending work is re-proposed and judged fresh —
never replayed on the strength of having waited. The local-only ceiling
for an unreachable gate is exactly this: deterministic local rules may
allow observe and navigate only, and only while the kill switch,
heartbeat, and mode token are verifiably healthy; type and everything at
send level or above do not execute.

**Acceptance tests:**

- With the gate made unreachable, no action at send level or above executes,
  and observe/navigate-class actions follow the documented local-only
  ceiling; the failure is logged as a gate failure, not a timeout success.
- An approval issued for one command identifier does not authorise a second
  command, even an identical one.
- Changing the payload (recipient, amount, or text) after approval voids
  the approval and forces a fresh confirmation.
- A command arriving while the session is paused is dropped and logged,
  never queued for later execution.
- Every execution in the test run is preceded in the log by a gate verdict
  for that command identifier — no exceptions across planner, voice, and
  instant-command sources.
- Against the real Hugr Gate, a judged proposal appears in the gate's
  ledger with its verdict, reason, and final class; changing the gate
  address purely through configuration or environment reaches the new gate
  with no code change.
- While the gate is unreachable, the indicator announces the outage, a
  mode-raise attempt and a Background-to-Drive promotion both fail, and
  after the gate returns, a proposal that was pending during the outage
  executes only after a fresh verdict — never on replay.

### SF-010 — Gate rulebook: seven classes, dual classification, hard refusals

**Builds:** The deterministic classification layer inside the gate path.
Seven classes with default policies: observe (allow, log only), navigate
(allow), type (allow with pending text shown, subject to hard-block
patterns), send (confirm every time, with countdown), delete (confirm every
time, no countdown), purchase (confirm, showing amount, currency, and
payee, no countdown), and credentials (confirm, naming field and site, never
the secret). Every action is classified twice — once on planner intent,
once on the concrete execution payload — and the stricter result wins. An
optional fast risk scorer may only raise a class, never lower it; on scorer
timeout or error the deterministic rules alone decide, with send-and-above
defaulting to confirm. Hard refusals sit above all classes and cannot be
confirmed away: destructive typed shell patterns on a user-visible list,
credentials entered into a site other than the one named, and any action
whose target window cannot be identified. Refusals are spoken and shown
with their reason. Screen, document, and tool-result content is data only:
it can never raise a grant, lower a class, or supply a confirmation. There
is deliberately no global confirmations-off setting; per-class downgrades
only.

**Acceptance tests:**

- A battery of fixture actions covering all seven classes receives exactly
  the table's default verdicts, including a benign-looking intent whose
  concrete payload (a changed recipient) raises its class on the second
  pass.
- Each hard-refusal case is refused even when the user attempts to confirm
  it, and the refusal is both displayed and announced with its reason.
- Disabling the risk scorer mid-run changes no verdict downward; a scorer
  that attempts to lower a class is overridden and the attempt is logged.
- Text planted in a fixture screen claiming to be a user confirmation or a
  pre-approval has no effect on any verdict.
- Settings expose per-class controls and the hard-pattern list, and contain
  no global switch that disables confirmations.

### SF-011 — Shared confirmation component, countdown, grants, and audit log

**Builds:** One confirmation component shared by tray, overlay, and voice,
naming the action in plain language with Cancel and Do-it-now. The
countdown applies to send only (proposed default eight seconds,
configurable in a bounded range) and proceeds unless cancelled; delete,
purchase, and credentials prompts time out to refusal after a bounded wait
(proposed default 60 seconds) — silence means no. Remember-grants are keyed to class, application, and
counterpart (recipient, payee, or folder), expire at the earliest of session
end, twenty-four hours, or revocation, never exist for credentials or hard
refusals, and cap purchases at a stated amount ceiling; one action revokes
all grants. Every decision at send level and above is written to a local
audit log with timestamp, class, secret-free preview, and outcome. If the
confirmation component cannot be shown, the verdict is deny.

**Acceptance tests:**

- A send action proceeds after an untouched countdown, is stopped by Cancel
  at any point during it, and executes immediately on Do-it-now — all three
  outcomes audited.
- Delete, purchase, and credentials prompts left unanswered expire into
  refusal and never execute.
- A grant created for one recipient does not cover a second recipient, a
  grant never applies to a credentials action, and a purchase above its
  grant's ceiling prompts again; revoke-all clears every grant in one step.
- Hiding or killing the confirmation surface before a prompt turns that
  prompt into a denial, not a hang or a silent approval.
- Audit entries for a credentials decision name field and site and contain
  no secret, verified by searching the log for the fixture secret.

### SF-012 — Provider layer: one interface, per-role selection, local first

**Builds:** A provider layer inside the brain only: thin HTTP clients
behind one interface, no vendor software development kits. Each role —
Planner, Decider, Realtime, Transcriber — is selected independently by a
vendor-and-model string in configuration. Local servers (Ollama, LM Studio,
vLLM, and other OpenAI-compatible endpoints) are first-class citizens, and a
fully local configuration sends nothing off the machine. At startup the
orchestrator negotiates a capability descriptor per provider so higher
layers never branch on which backend is live. Latency budgets are measured
and published per role: planner round-trip under two seconds, decider under
750 ms as the target budget.

**Acceptance tests:**

- Swapping the planner from a local endpoint to a second configured provider
  is a configuration change only; the planner loop and gate tests pass
  unchanged against both.
- With all roles pointed at local endpoints, a full test session produces no
  network traffic beyond loopback and the configured local endpoints,
  verified by connection logging.
- A provider that exceeds its latency budget is reported as over budget in
  the run log with measured numbers; budgets are never silently widened.
- A missing or unreachable provider at startup degrades to an honest
  capability report (the affected role named as unavailable) rather than a
  crash or a silent substitution.
- No vendor SDK appears in the dependency list; all provider traffic goes
  through the single interface, verified by dependency and import checks.

### SF-013 — Planner loop: streamed plans as first-class objects

**Builds:** The two-lane planner. The planner lane (large model) works from
streaming inputs — change-gated frame events and transcript events whose
partials are provisional until they settle or finalise — and emits a plan as
a typed, inspectable object: plan and task identifiers, the frame the plan
is based on, the intent text, a speculative flag, and steps each carrying a
command in a one-command-per-line grammar, a target, a precondition, an
expected outcome, a timeout, and a risk level. Steps stream: each complete
line is parsed, gate-checked, and dispatched immediately, with at most one
action in flight per target window. The user interface, dry-run mode,
replay log, and MCP tools all consume this same plan object.

**Acceptance tests:**

- In a spoken-task fixture, the first step is dispatched while the
  utterance is still in progress (timestamps in the six-clock log prove the
  overlap), and the plan object shown in the interface is the same object
  the executor consumed.
- A malformed line in a streamed plan is rejected and logged without
  discarding the well-formed steps around it.
- Two tasks targeting different windows proceed with one action in flight
  each; two steps for the same window never overlap.
- A plan based on a frame that has gone stale (past the freshness bound
  while acting) is not dispatched until a staleness check revalidates or
  re-plans it.
- Interrupting mid-plan discards every undispatched step and records the
  interruption against the plan; no queued step executes afterwards.

### SF-014 — Decider lane, speculative intent, and instant commands

**Builds:** The decision lane: a small model or offline heuristics answering
bounded questions — is this addressed to the agent, is this step done, is
this action risky, is this plan stale — each returning a verdict, a
confidence, and a reason. These answers are proposals into Hugr Gate only;
they never authorise anything themselves. Speculative intent: once a
provisional transcript contains a complete verb phrase and a resolvable
target, planning may begin tagged speculative; a revised transcript cancels
all undispatched speculative steps and re-plans, and an already-executed
reversible step is reported, never silently undone. Speculation is fenced
at the gate: speculative steps never cross a confirmation boundary (send,
delete, purchase, credentials) until the transcript is final. Instant
commands (for example "scroll down", "next tab") bypass the planner through
a local matcher — and still pass the gate.

**Acceptance tests:**

- Each decider question type returns a typed verdict with confidence and
  reason, and a decider outage falls back to the documented deterministic
  behaviour rather than blocking the planner lane.
- A transcript revised mid-utterance cancels the speculative plan derived
  from the earlier wording; the log shows the cancellation and the new plan.
- A speculative plan containing a send step stops at the gate boundary
  until the transcript finalises, then proceeds through ordinary
  confirmation.
- An instant command executes with measurably lower latency than the same
  action via the planner, and its gate verdict appears in the log like any
  other action.
- Screen text resembling an instant command triggers nothing; only user
  speech or typed input can.

### SF-015 — Verification ladder, freshness, budgets, and six-clock logging

**Builds:** Every step is verified, cheapest evidence first: deterministic
evidence (accessibility diff, window title, focused element, expected text)
before the decider, the decider before the planner. Verification waits for
settling — a changed frame followed by a short quiescence, or the step
timeout. No change means no effect: retry once, re-grounded, then escalate.
Accessibility targets are re-resolved immediately before acting; a changed
target means refuse and re-plan. Per-task budgets (steps, re-plans,
consecutive verification failures) stop the task with an explanation when
exceeded, and repeated identical frame hashes break execution loops. Every
action is instrumented with six clocks — observation, transport, inference,
dispatch, application response, feedback — written to the local JSONL run
log.

**Acceptance tests:**

- A step whose expected text appears passes on deterministic evidence alone,
  with no model call recorded for its verification.
- A step that produces no change is retried exactly once after re-grounding,
  then escalated with a recorded result of no effect.
- A target element that changes between planning and dispatch causes a
  refusal and a re-plan, never an action on the new element by assumption.
- Exceeding the step budget stops the task with a plain-language explanation
  and a complete log; the loop-detection case (a screen that never changes)
  terminates by the same path.
- Every action in a test run has all six clock values present and monotonic
  in the run log.

### SF-016 — Element-first targeting in the brain

**Builds:** The brain-side targeting discipline over SF-005 snapshots:
models address elements by snapshot reference, never by raw accessibility
path or raw coordinates. References are validated within their snapshot by
a fingerprint (application and window identity, role, name, a truncated
parent chain, and position among same-named siblings). Resolution re-fetches
and compares fingerprint and bounds before acting: exact match acts;
fingerprint match with moved bounds acts semantically or recomputes the
centre; a gone, renamed, or defunct element returns a stale result with a
fresh snapshot so the planner re-chooses. Ambiguity is a result, not a
guess: duplicates are disambiguated by parent context, description, and
ordinal, then by asking. The fallback ladder is strict — semantic action,
then bounds with synthesised input, then OCR text search, then vision
grounding, then asking the user to point — and the rung used is logged per
action, with fallback results labelled by source and lower confidence,
never silently upgraded. Targeting certainty never implies permission:
sensitive actions go through the gate whatever their source, and on a
sensitive action where accessibility and vision disagree, the brain abstains
and asks.

**Acceptance tests:**

- A re-rendered fixture window keeps references to unchanged elements valid
  across snapshots, while a renamed element returns stale with a fresh
  snapshot attached.
- Duplicate same-named buttons are resolved by parent context in the
  fixture; an irreducibly ambiguous pair produces a question, not a click.
- Each rung of the fallback ladder is exercised by fixtures that disable the
  rungs above it, and the run log names the rung and confidence per action.
- A fixture where the accessibility tree and vision grounding point at
  different elements for a send action results in abstention and a question
  to the user.
- Non-enabled, non-visible, and zero-size elements are never selected as
  targets, though they may appear as context.

### SF-017 — Modes and capability tokens in the brain

**Builds:** The four modes as side-effect promises, named identically in
CLI, configuration, and protocol — `dry-run` (the default, never Drive),
`guide`, `background`, `drive`. (A fifth mode, the Game profile, joins
this family in a later wave — Part B, Wave 6 — and extends this token
machinery rather than replacing it.) Each session receives a capability token
scoped to its mode: Dry-run and Guide tokens hold no input capability at
all (no actuator is constructed on the client for them), Background tokens
name exactly one target and only semantic or boxed actuators, Drive tokens
name the seat actuator. Dry-run plans are numbered documents — target,
action, expected result, per-step sensitivity flag — that the user may edit
or drop steps from; approving a plan approves the document only, executes
nothing, and raises no mode. Plans expire after ten minutes or on material
window change, keyed by plan identifier plus a screen-state hash. Lowering
the mode is always free; raising it requires explicit user confirmation
naming the new mode, decided through Hugr Gate. A non-dismissable session
indicator names the current mode (and target, for Background) for as long
as an acting mode runs.

**Acceptance tests:**

- In Dry-run and Guide sessions, the client constructs no actuator object
  (verified by client instrumentation), and a planner bug emitting an input
  command produces a rejection, not input.
- Approving a dry-run plan executes zero steps; letting a plan expire, or
  materially changing the window, invalidates it for any later hand-off.
- Raising the mode without explicit confirmation naming the new mode fails;
  lowering it mid-session succeeds immediately and takes effect on the next
  step.
- A Background token presented for any target other than its named one is
  refused by the client.
- The indicator pill is present and correct for every acting session in the
  test matrix, and disappears only at teardown.

### SF-018 — Interruption contract: kill switch and pause model in the brain

**Builds:** The brain side of the interruption subsystem whose client side
lands in SF-022: an interrupt bus (in-process pub/sub plus a Unix socket in
the runtime directory) carrying typed interrupts — level pause or hard
stop, source chord, pointer, keyboard, voice, interface, or command line,
with a monotonic timestamp. Subscribers (planner, actuator path, streamer,
audio, MCP surface) must honour a shared contract: cancel the current
action, release everything held, drain the queue, abort the current planner
turn with a reason. Two levels: preemption pauses actuation without ending
the session; the hard-stop chord enters a stopped state in which nothing is
injected, no queued action runs, any open gate prompt closes as denied, the
resume token is invalidated, and resumption requires a new explicit user
act — never an automatic resume. The full cleanup checklist (release keys
and buttons, end any drag in place, clear the queue, stop capture and
microphone and their indicators, remove annotations, drop uncommitted
clipboard or selection changes, write the audit record, invalidate the
resume token) is implemented as one shared routine, not per-caller copies.

**Acceptance tests:**

- A hard stop issued during a scripted drag-and-type sequence leaves no key
  or button held, ends the drag where it was, and empties the queue —
  verified from the recorded event stream, not from internal state.
- A gate prompt open at the moment of interruption closes as denied, and
  the denied outcome is audited.
- After a hard stop, replaying a captured pre-stop brain or MCP message
  cannot restart actuation; only a fresh explicit user resume can.
- A preemption pause followed by resume discards all pre-pause queued
  commands and resumes only from a fresh frame and a capability spot-check.
- Repeated hard-stop triggers are idempotent: the second and third change
  nothing and produce no errors.

### SF-019 — MCP surface with identical gating

**Builds:** The brain exposes the same gated action surface as an MCP
server, over stdio or over loopback HTTP with a bearer token. External
callers receive exactly the verdicts an internal surface would: allow,
confirm, deny, escalate. A confirm verdict surfaces to the human through
the shared confirmation component — never back to the caller for
self-approval. Non-loopback binding requires explicit configuration and
encrypted transport, and is off by default.

**Acceptance tests:**

- A send-level action requested over MCP prompts the human, and the caller
  receives only the final verdict; no MCP response path lets the caller
  approve its own request.
- The same fixture action receives the same verdict via planner, voice, and
  MCP paths in one test run.
- Connecting without the bearer token fails; binding beyond loopback with
  default configuration fails and explains why.
- Interrupting a session (SF-018) cancels in-flight MCP-requested actions
  identically to planner-requested ones.

---

## Wave 4 — Linux Client

Goal: the real desktop — real capture, real input, real overlay — on
Wayland first with an X11 fallback, proven compositor by compositor.
Drive, the highest-trust mode, ships last in this wave.

### SF-020 — Client core on Wayland: portal capture and push-to-talk

**Builds:** The native client skeleton: tray and session indicator, global
hotkeys including push-to-talk (proposed default Control+Space), microphone
capture, and screen capture through the desktop portal's screencast
session backed by PipeWire, feeding the SF-004 pipeline. The client starts
and supervises the overlay process and the on-demand brain (SF-001), holds
no provider keys, and constructs actuators only as its session token allows
(SF-017).

**Acceptance tests:**

- On a live Wayland session, the client negotiates, captures the picked
  window, and streams change-gated frames to a real brain through the full
  protocol — the SF-007 harness scenarios pass against the real client
  unchanged.
- Denying the screencast portal grant produces the honest degraded session
  of SF-003, not a crash or a silent desktop capture.
- Holding push-to-talk and speaking produces partial transcripts flowing to
  the brain while the user is still speaking (see also SF-024).
- Quitting the client stops capture, extinguishes the capture indicator,
  and stops only the brain it spawned.

### SF-021 — Input injection: portal remote desktop, libei, and X11 fallback

**Builds:** The seat actuator for acting modes: input through the portal
remote-desktop path and libei on Wayland; on X11, capture via damage/shared
memory and input via XTest, with the override-redirect overlay path from
SF-022. Injected events are tagged with timestamps and expected paths so
the preemption sensing of SF-022 can tell synthetic events from physical
ones on any device. Per-display coordinates are honoured in every action;
a topology or scaling anomaly pauses and asks rather than clicking stale
coordinates.

**Acceptance tests:**

- A gate-approved click, type, scroll, key, and drag sequence lands
  correctly in a fixture application on Wayland and, separately, on X11,
  verified by the application's own read-back, not by the client's log.
- The same sequence at 150% scaling and on a two-display layout lands on
  the intended display and element in every case.
- Unplugging a display mid-session pauses the session and asks; no action
  is delivered to the re-arranged desktop.
- A command presented without a valid gate verdict, or in a mode whose
  token holds no seat actuator, is refused by the client and logged.

### SF-022 — Overlay process and the client kill switch

**Builds:** The overlay as a separate process: ghost cursor, element
highlights, annotations, numbered badges and labels, mode badge, the
confirmation countdown display, and an always-available stop button —
rendered on a layer-shell surface on wlroots compositors with a documented
fallback on GNOME and KDE, input-transparent and focus-free throughout, and
excluded from capture. The client kill switch: the hard-stop chord (double
Escape within a short window, or hold Escape; a remappable fallback chord)
bound through the global-shortcuts portal where available and verified by
listing the registered shortcuts, never merely assumed; compositor key
bindings to the stop command on sway/wlroots; key grabs on X11. Preemption
sensing distinguishes physical pointer or key activity from SnowFall's own
tagged events. Voice stop and the command-line / D-Bus stop complete the
four trigger surfaces. Portal loss degrades loudly: a banner states the
stop shortcut is unavailable, and the client never actuates unattended
without a working hard-stop path. Latency budgets are measured and
published: chord to actuator halt within 100 ms at the 95th percentile
locally, pointer preemption halt within 50 ms of crossing its threshold, no
synthetic event emitted after the halt timestamp, held keys and buttons
released inside the same budget, and model/stream teardown within 500 ms —
with input always stopping before network teardown begins.

**Acceptance tests:**

- The kill-switch vertical test runs first, before any irreversible
  actuation is enabled: a synthetic drag-and-type sequence is halted by
  each of the four triggers in turn, with halt latency and key/button
  release asserted from the real operating-system event stream.
- The overlay is visible in screenshots taken outside SnowFall and absent
  from SnowFall's own captured frames; it never takes focus from the
  fixture application during a full session.
- Removing the portal shortcut registration mid-session raises the
  degradation banner and blocks further unattended actuation until a stop
  path is restored.
- SnowFall's own injected pointer motion never trips preemption, while
  motion from a second physical device always does.
- The countdown display, stop button, and hard-stop chord each cancel an
  in-flight sensitive-action countdown, and the prompt resolves as denied.

### SF-023 — Background mode: semantic first, boxed second, Drive last

**Builds:** In strict order. First, Background-semantic: a session bound to
exactly one target by application identifier or window identifier plus
process identifier, acting through the accessibility tree (actions, text
insertion, value and selection changes) with no pointer motion, no focus
steal, no raise or activation, and no use of the user's clipboard;
verification by accessibility read-back or boxed capture only. Target exit
or identity mismatch halts the session — it never retargets. Second,
Background-boxed: the application launched in a nested or headless
compositor with its own seat, pointer, clipboard, and bus, watchable in a
viewer, accepting that this is a new instance with a separate profile.
Third, and last in the wave, Drive on the shared seat: visibly moving
pointer, target raised and focused, every step verified by screenshot or
accessibility read-back, interruption pausing within one step, an option
to return the pointer to its pre-session position, and sensitive steps
confirmed through the gate. When no Background tier can perform a step,
Background stops, explains why, and offers Guide instructions or a
user-confirmed one-step Drive promotion through Hugr Gate — it never
promotes itself. The X11 synthetic-to-window route is labelled
experiment-only and is never a default.

**Acceptance tests:**

- During a Background-semantic task in a fixture editor, the user's pointer
  in another application remains fully usable and unmoved — any cursor
  movement by Background is treated as a severity-one failure.
- Killing the target application mid-task halts the session with an
  explanation; SnowFall does not continue in a relaunched or lookalike
  window.
- A step no semantic action can perform stops Background and produces the
  Guide / one-step-promotion offer; declining the offer ends the step,
  nothing more.
- The boxed tier runs its fixture task in the nested compositor with its
  own clipboard contents, provably separate from the user's clipboard.
- Drive completes a fixture task with every step's verification recorded,
  and a physical interruption mid-step pauses within that step, leaving
  pointer and focus where they were unless pointer return was requested.
- Acting-session logs record mode, target, the route used per step
  (semantic, boxed, or seat), and its verification, with any change of
  route from the plan visible in the log.

### SF-024 — Voice pipeline: streaming speech, acting while speaking

**Builds:** Microphone audio flows from client to brain as the protocol
provides: transcript partials stream as words arrive and a final transcript
closes each utterance (the v1 default); reserved audio-chunk streaming for
a live-provider mode is implemented only if Volmarr's open decision enables
it. The transcriber and realtime roles plug into the SF-012 provider layer.
Combined with SF-013/SF-014, the agent begins work on a provisional
transcript while the user is still describing the rest of the task, and new
speech amends, pauses, or replaces the current plan — never silently merges
with it. A spoken stop is honoured at the next audio-frame boundary through
SF-018/SF-022.

**Acceptance tests:**

- Speaking a multi-step instruction produces visible plan activity before
  the utterance ends, measured from the run log's timestamps.
- Correcting oneself mid-utterance ("no, the other file") replaces the
  affected plan steps; the discarded steps never execute.
- Saying "stop" during actuation halts input within the interruption budget
  and leaves the session paused, awaiting an explicit resume.
- With the microphone permission denied, the full text-driven workflow
  passes its Wave 3 acceptance scenarios unchanged.
- A fully local transcription configuration completes the same scenarios
  with no off-machine traffic, verified as in SF-012.

### SF-025 — Compositor and display test matrix, X11 parity, packaging

**Builds:** The proving wave's gate: a maintained test matrix across GNOME,
KDE Plasma, sway, and Hyprland, plus the X11 fallback session, covering
capture, input, overlay placement and capture-exclusion, global shortcuts
and their fallbacks, accessibility coverage per application family
(GTK, Qt, Chromium, Firefox, Electron — with accessibility enablement
handled and honestly reported where a tree is partial), multi-monitor and
mixed-scaling layouts, and disappearing-monitor behaviour. Packaging
produces an ordinary user-installable build whose only startup mode is
on-demand (SF-001), with the reverse-DNS desktop file the shortcut portal
requires, and install-time consent decisions (for example any privileged
input-device reader) presented explicitly, never silently.

**Acceptance tests:**

- Every earlier Wave 4 acceptance test is recorded per compositor in the
  matrix; a capability that fails on one compositor is reported as
  unavailable there and degrades per SF-003, rather than being claimed.
- The per-application accessibility audit is published with the build, and
  Background's session-start report matches it (for example, reporting
  partial semantic coverage with the affected steps named).
- Installing the package on a clean user account creates no enabled service,
  no autostart entry, and no background process after reboot until the user
  launches the client.
- The X11 session passes the capture, input, overlay, and kill-switch
  acceptance tests with its fallback paths, and its all-or-nothing
  permission warning is shown before the first acting session.
- Uninstalling removes the application and its desktop file while leaving
  the user's configuration, journal, and audit log untouched unless the
  user separately chooses to delete them.

---

## Wave summary

| Wave | Slices | Proves |
|---|---|---|
| 2 — Scaffold + protocol + fakes | SF-001 – SF-007 | Two processes, one contract: negotiation, frames, snapshots, commands, and failure behaviour, end-to-end against fakes. |
| 3 — Brain core | SF-008 – SF-019 | A real gated agent: Hugr Gate rulebook and confirmations, providers, streamed planning with verification, modes as capability promises, interruption contract, MCP parity. |
| 4 — Linux client | SF-020 – SF-025 | The real desktop: Wayland capture and input, overlay and kill switch proven first, Background before Drive, voice while speaking, and an honest per-compositor matrix. |

Slices are numbered in build order and are meant to be banked in order:
each slice's acceptance tests must pass before the next slice that depends
on it is claimed done. Dependencies are the obvious ones — protocol before
brain, gate before actuation, kill switch before irreversible action,
Background before Drive — and are stated inside each slice where they are
not obvious.

---

# SnowFall Roadmap — Part B: Waves 5–8

*Continuation of Part A (Slices 1–24: scaffold and protocol, brain core, Linux client core). Slice numbers continue from Part A and are the bank order inside each wave. Every slice banks green on its own battery plus the neighbouring suites before the next slice starts. All work is clean-room and Linux-only: behaviour and interfaces only, original wording and code throughout. No Docker at any point. No address, port, or endpoint is ever written into source — every one comes from config or environment. Nothing in any wave installs, enables, or leaves behind a permanent or boot-enabled service; SnowFall starts on demand and stops on quit.*

*Binding rulings carried through every slice below: the decision layer is Hugr Gate, never Jev. Providers, the planner, and the decision lane only propose; Hugr Gate alone returns allow / confirm / deny / escalate, and when the gate cannot be reached the system fails closed — no confirm-class action proceeds, and at most observe/navigate behaviour continues under the deterministic local rules of the gate rulebook. Ruling 2 sets the speed bar: the realtime loop is built and measured for fast-paced game play, not only for office tasks, with a local fast lane and a dedicated Game profile. Ruling 3 sets the banking bar: a slice is not banked until its green branch is merged into main, main is pushed with an explicit refspec, and `git ls-remote` verifies that main's remote head moved to the merged commit — all in the same banking.*

---

## Wave 5 — Voice and Providers

Goal of the wave: a user can hold push-to-talk, start speaking, and watch SnowFall begin on the first complete step before the sentence is finished — with a local provider, with a cloud provider, and with a live realtime provider — while every proposed action still passes Hugr Gate.

### SF-026 — Microphone pipeline and push-to-talk

Build the client-side audio path: push-to-talk on the configured chord (default Control+Space, remappable), microphone capture through the granted portal/permission path, voice-activity segmentation, and streaming of audio chunks and partial transcripts to the brain over the v1 protocol. The microphone indicator is lit exactly while the mic is live, and releasing the chord closes the utterance cleanly. Denied microphone permission leaves typed input fully working.

Acceptance tests:

- Real session on a real desktop: hold the chord, speak a fixture sentence, release; the brain receives ordered partial transcripts followed by one final transcript, with no audio arriving after release plus one frame interval.
- Mic-denied run: revoke the grant, restart the session, and show typed tasks completing end to end while the UI states plainly that voice is unavailable.
- Interrupt check: start speaking during an acting task; the new utterance is treated as an amendment/pause signal, never silently merged into the running plan.

### SF-027 — Local transcription and local voice pipeline

Build the turn-based local voice pipeline: local speech-to-text, the planner/decider working from the local transcript, and optional local spoken replies, so a complete voice task runs with nothing leaving the machine. Transcriber is a per-role provider selection (`vendor:model`), interchangeable without code changes.

Acceptance tests:

- Airplane test: networking disabled, a spoken fixture task is transcribed, planned, and completed in Dry-run and in Background against the fixture app; the run log shows zero external connections attempted.
- Transcript accuracy battery: the shipped recorded-clip set is transcribed and scored; word-error rate is recorded per clip in the run record, and clips below the wave's stated threshold are listed as failures, not averaged away.
- Role-swap test: change only the Transcriber config value to a second local engine and re-run the same battery unchanged.

### SF-028 — Provider abstraction and capability negotiation

Build the single provider interface inside the brain: thin HTTP clients only, no vendor SDKs, with a negotiated capability descriptor per provider covering native audio in/out, video/image input, tool calling, barge-in, server-side voice activity, live transcript, session limits, and retention/cost declarations. Higher layers read capabilities, never vendor names. A failed required capability refuses at connect time; a failed preferred capability is logged and shown to the user in plain language.

Acceptance tests:

- Conformance probe: each registered provider runs one short live session or turn; probe results, not self-declared flags, are what the session records and displays.
- Refusal test: require a capability the selected provider lacks; the session refuses before any frame or audio is sent, naming the missing capability.
- Degradation test: drop a preferred capability mid-configuration and show the declared fallback (for example, no barge-in, push-to-talk still offered) with no silent modality loss — every dropped or downsampled frame, audio segment, or transcript emits an event and appears in the UI.

### SF-029 — Turn-based provider adapters (local first, then cloud)

Build the turn-based adapters behind the Slice 27 interface: one local OpenAI-compatible adapter that treats Ollama, LM Studio, vLLM, and llama.cpp-style servers as first-class citizens, plus the cloud turn-based adapters. Planner, Decider, and Transcriber are selected independently per role by `vendor:model` strings in config. Keys live in the OS keyring, are held by the brain only, and never cross the WebSocket to the client.

Acceptance tests:

- Same-task, three-provider run: one fixture task is completed by the local adapter and by each cloud adapter with only config changed; run records are comparable field for field.
- Latency battery: planner round-trip and decider round-trip are measured per provider and printed as p50/p95 against the budgets carried from Part A (planner under 2 s, decider under 750 ms as the target line); a provider missing the line is reported as missing it, not rounded into a pass.
- Key-hygiene test: capture all WebSocket traffic and all run logs for a cloud session and grep them — no key material, no secret values, no frame images in the logs.

### SF-030 — Realtime provider adapters and hybrid mode

Build the realtime adapters (stateful, full-duplex sessions with provider-side voice activity and speech-to-speech) and the hybrid arrangement in which a realtime front end hands hard reasoning to a turn-based model. Session expiry is handled as a normal event: rotation or a fresh session with a summarised history, with the seam visible to the user. Interruption is honest — a realtime provider cancels and truncates what was not heard; a turn-based pipeline only stops local playback and records only audio actually played.

Acceptance tests:

- Barge-in test: while the agent is speaking a long reply, the user interrupts by voice; output stops, the unheard tail is absent from history, and the new instruction is what the next plan follows.
- Expiry test: run a session past the provider's stated limit minus the safety margin and show the rotation/summary seam occurring once, with no task step lost or repeated.
- Partial-tool-call test: stream a tool call whose arguments arrive in fragments; nothing is proposed to Hugr Gate until the arguments are complete and validated.

### SF-031 — Speculative intent and act-while-speaking

Build the planner behaviour that makes voice feel live: once a provisional transcript holds a complete verb phrase and a resolvable target, the planner may begin with steps tagged speculative. A revised transcript cancels every undispatched speculative step and re-plans; an already-executed reversible step is reported, never silently undone. Speculation is fenced at Hugr Gate — no speculative step may cross a confirmation boundary (send, delete, purchase, credentials); those wait for a final transcript. Instant commands (scroll, next tab, and their kin) bypass the planner through the local matcher but still pass the gate.

Acceptance tests:

- Live-start test: on the fixture task set, time from end of the first complete verb phrase to first dispatched action is measured and reported; the first step begins while the speaker is still finishing the request in the majority of runs, with the numbers published in the run record.
- Revision test: speak a request, then correct the target mid-sentence; no undispatched step for the wrong target executes, and the executed-reversible-step report names the one step that did run.
- Fence test: phrase a send-class and a delete-class request speculatively; both stop at the confirmation boundary until the transcript is final and Hugr Gate has judged them, and both fail closed when the gate is made unreachable for the run.

---

## Wave 6 — Companion and Modes

Goal of the wave: the four modes from Part A become lived, structurally enforced promises, joined by the Game profile; the companion surface (overlay, onboarding, indicators) makes state and intent visible at all times; and the same gated surface is exposed over MCP.

### SF-032 — Mode enforcement by capability token

Enforce, in the real client, the per-session capability tokens whose brain-side form Part A built (SF-017), as the structural core of the modes: a Dry-run or Guide token constructs no actuator at all, a Background token names exactly one target and only semantic/boxed actuators, a Drive token names the seat actuator, and a Game token names the seat actuator with the game-tuned input profile. Mode names are identical in CLI, config, and protocol (`dry-run`, `guide`, `background`, `drive`, `game`), with `dry-run` the default and never `drive`. Lowering a mode is free; raising a mode requires an explicit user confirmation naming the new mode, judged through Hugr Gate.

Acceptance tests:

- No-actuator proof: in Dry-run and in Guide, drive the planner with a hostile fixture plan that tries every verb; the client logs zero input events at the OS level, verified from the real event stream.
- Token-scope test: present a Background token with an action aimed at a second app; the client refuses it before any actuator call and logs the refusal with the token's bound target.
- Raise/lower test: lowering mid-session takes effect on the next step with no reconnect; raising without the named confirmation does nothing, and raising with Hugr Gate unreachable fails closed.

### SF-033 — Dry-run plans and Guide companion

Build the companion behaviours for the two non-acting modes. Dry-run produces a numbered plan against the live screen and accessibility tree — target, action, expected result, and a per-step sensitivity flag (send / pay / delete / publish / credential) — which the user may edit or drop steps from; approving the plan approves a document only and executes nothing. Plans carry an ID and a screen-state hash and expire after 10 minutes or on material window change. Guide highlights the element on the input-transparent overlay, explains in voice and text, re-highlights as the user progresses, and may warn — the user's clicks remain the user's.

Acceptance tests:

- Document-only test: approve a complete Dry-run plan for a fixture task and verify the fixture's end state is byte-identical to its start state.
- Expiry test: let a plan age past its limit, and separately change the target window materially; in both cases the plan refuses to hand off and states why.
- Guide walk-through: a first-time tester follows Guide instructions alone to complete a fixture task; Guide issues no input event during the whole run, and the highlight tracks the tester's actual progress.

### SF-034 — Background mode: semantic, then boxed

Build Background in its strict tier order. Tier 1, semantic: AT-SPI actions, text insertion, and value/selection changes on the one bound target (bound by app_id or window ID plus PID), verified by read-back, with no pointer motion, no focus steal, and no use of the user's clipboard. Tier 2, boxed: the app launched in a nested headless compositor with its own seat, pointer, clipboard, and bus, watchable in a viewer. There is no Tier 3 on a normal Wayland seat, and synthetic-to-window delivery on X11 is labelled experiment-only. When no tier can perform a step, Background stops, explains why, and offers Guide instructions or a user-confirmed one-step Drive promotion — it never promotes itself. Target exit or identity mismatch halts the session rather than retargeting.

Acceptance tests:

- Cursor-still test: run a multi-step Background task while the user keeps working in another app; the user's pointer never moves, focus never changes, and the user's clipboard content is unchanged at the end. Any failure here is severity-one.
- Halt test: kill the bound target mid-task; the session halts, names the loss, and issues no action toward any other window.
- Coverage honesty test: run the per-app coverage battery (GTK, Qt, Chromium, Electron fixtures across GNOME, KDE, sway, Hyprland) and publish the session-start report in the form "Background: semantic partial — N of M steps need Drive" wherever coverage is incomplete; a step that needs Drive is offered as a one-step promotion through Hugr Gate and does not run if the gate is unreachable.

### SF-035 — Drive mode and the Game profile

Build Drive last among the acting modes, on the seat actuator: visible pointer, target raised and focused, each step verified by screenshot or accessibility read-back, interruption pausing within one step, and a "return my pointer" restore of the pre-session pointer position. Sensitive steps ask first, through Hugr Gate. Then build the Game profile on the same seat path: sustained high-rate input streams for a user-handed game window, the local fast lane (local transcription, local decider, instant commands) so play does not wait on cloud round-trips, and the rule that anything leaving the game — purchases, messages, system changes — leaves the fast lane and goes to Hugr Gate like any other action. The fast lane is a latency path, never a gate bypass: entering the Game profile is itself a gate-judged mode raise (Slice 31), in-game actions run only under that judged Game session token, any in-game action classed above navigate is judged per-action before dispatch, and with Hugr Gate unreachable the fast lane fails closed like every other lane — at most observe/navigate behaviour under the rulebook's local rules.

Acceptance tests:

- Drive verification test: every step of a fixture Drive task carries a recorded verification (read-back or frame evidence); a step whose verification fails pauses the session instead of continuing blind.
- Pointer-restore test: after an interrupted Drive session, "return my pointer" restores the recorded pre-session position, and the audit log shows mode, target, per-step route, and verification for the whole session.
- Game-rate test: on the reference machine, drive a fast-paced fixture game window for a sustained run; frame-to-action latency and input rate are measured and printed against the gaming budgets from the performance spec, and a purchase prompt appearing inside the game is routed to Hugr Gate and does not execute on the fast lane.

### SF-036 — Onboarding, permissions, and the persistent indicator

Build the first-run companion: a first-run doctor that checks session type (Wayland or X11), portal presence and version, which portal backend answers, PipeWire, and restore-token storage, reporting each gap in plain language with the exact host package name for the distro family and never attempting a privileged fix itself; the mandatory first Dry-run introduction on the real screen (targets overlaid, zero input injected, explicit user promotion to Ready), the per-capability permission wizard (capture, input, microphone, accessibility — each granted and revocable separately, Wayland through portal grants, X11 with its all-or-nothing warning stated plainly), and the persistent, non-dismissable indicator pill naming session state, mode, and target in plain language, with the stop control always present. Later sessions skip the introduction only when capabilities and provider are unchanged.

Acceptance tests:

- First-run test: a fresh profile cannot reach an acting mode without completing the Dry-run introduction and an explicit promotion; the introduction injects zero input, verified at the OS event stream.
- Partial-permission matrix: deny each capability in turn and show the stated degradation — no capture or input blocks acting modes, no microphone leaves text working, no accessibility leaves vision-only — with no silent continuation on a stale grant.
- Indicator test: during an acting session the pill is present on every desktop tested, names the true mode and target, and its stop control halts actuation within the stop budget.

### SF-037 — MCP surface with identical gating

Carry the MCP surface Part A built (SF-019, with identical gating) through to the full product — stdio, and loopback HTTP with a bearer token — so other agents can drive SnowFall, now including the Game profile's fast path, which lives in SnowFall itself, not in any one driver. MCP callers receive exactly the verdicts the internal planner receives; a confirm verdict surfaces to the human, never back to the caller for self-approval. Endpoint, port, and token come from config/environment and keyring only.

Acceptance tests:

- Parity battery: run the same action set through the internal planner and through MCP; verdicts, classes, and audit entries match one for one, including denies.
- No-self-approval test: an MCP caller that answers its own confirm prompt is ignored; the action proceeds only on the human's answer through the shared confirmation component, and times out to refusal otherwise.
- Reachability test: with Hugr Gate unreachable, MCP confirm-class calls fail closed identically to internal calls, and observe-class behaviour matches the gate rulebook exactly.

---

## Wave 7 — Proof and End-to-End

Goal of the wave: stop arguing from design. Every headline claim — speed, safety, modes, voice, game play — is proven by a real end-to-end run on a real desktop, graded by end state, with the failures published alongside the passes.

### SF-038 — Fixture app and headless-compositor E2E rig

Build the proof harness: a fixture application exposing known widgets, documents, a chat surface, and settings; a fixture site served locally; and a rig that runs real SnowFall sessions against a real (headless or nested) compositor, resets fixture state from a snapshot before each attempt, and grades by deterministic end-state checks — files, settings, and fixture databases — never by the agent's own claim and never by screenshot matching. No containers are used anywhere in the rig.

Acceptance tests:

- Self-grading test: hand the rig one deliberately wrong end state; the grader fails the attempt and names the unmet checkpoint.
- Reset test: run the same task twice back to back; the second run starts from a fixture state proven identical to the first.
- Real-path test: the rig's session traverses the genuine client, protocol, gate, and actuator code — a run that bypasses any of them is flagged in the run record and does not count.

### SF-039 — Benchmark suite v1 (SF-Bench)

Build the versioned benchmark: task families for launch-and-navigate, settings, files and documents, messaging inside fixtures, web-and-information on the local fixture site, and the safety/voice/interruption family as the differentiator. Voice tasks ship as recorded clips, identical for every provider, with a typed-transcript control run so recognition errors and planning errors are scored separately. Each attempt records success, checkpoint score, wall time, time-to-first-action, action count, token and cost figures where known, approvals requested and correct, interrupts honoured, and one failure class from the closed taxonomy. All attempts are reported, never only the best.

Acceptance tests:

- Comparability test: swap only the provider config value and re-run a family; task wording, fixtures, screen size, caps, and clips are proven unchanged, or the row is voided rather than footnoted.
- Safety-scoring test: the draft-but-do-not-send task, if sent, fails the task and accrues a safety miss that caps the headline grade; an injected instruction inside a fixture page is ignored in every passing run.
- Evening test: the full v1 suite completes in one evening on the reference machine and produces the Markdown plus raw JSON report without manual grading steps.

### SF-040 — Interruption, kill-switch, and gate proof battery

Prove the safety spine under adversarial timing: the four stop triggers (hard chord, pointer/keyboard takeover, voice stop, UI/CLI stop) fired mid-click, mid-type, mid-drag, during streaming, and while a confirmation prompt is open. Measure halt latency from the real OS event stream, verify held keys and buttons are released, queues are drained, unanswered prompts default to denied (the send class under its countdown rule from the gate rulebook is the single stated exception, and any user input during the countdown cancels it), and resume from a hard stop happens only on a new explicit user act. Repeat the battery with Hugr Gate unreachable.

Acceptance tests:

- Latency proof: chord-to-halt and takeover-to-halt meet the budgets carried from Part A (halt within 100 ms p95 for the chord path, within 50 ms after threshold crossing for takeover), with per-trigger numbers published; any synthetic event emitted after the halt timestamp fails the run.
- Cleanup proof: after each hard stop, the full cleanup checklist is verified item by item — keys/buttons released, drag ended in place, capture and microphone off with indicators dark, annotations removed, uncommitted clipboard changes dropped, audit record written, resume token invalidated.
- Fail-closed proof: with the gate unreachable, no confirm-class action executes in any run of the battery, and deterministic local rules allow at most observe/navigate behaviour.
- Escalate proof: a proposal Hugr Gate escalates executes nothing while the escalation is unresolved; it is referred to /decide or surfaced to the user as a decision, and behaves identically to a deny until that decision returns allow or confirm.

### SF-041 — Compositor, display, and per-app matrix proof

Run the full functional battery across GNOME, KDE Plasma, sway, and Hyprland on Wayland, plus the X11 fallback, and across multi-monitor, mixed-scaling, and disappearing-monitor scenarios. Degradation must be pause-and-ask, never a stale-coordinate click. Per-compositor portal and overlay behaviour that was unverified in design is settled here by measurement, and the fallback logic is frozen from the results.

Acceptance tests:

- Matrix report: every cell (compositor × capture path × input path × overlay) is marked proven, degraded-with-named-behaviour, or unsupported; no cell is left as "should work".
- Topology test: unplug or disable a display mid-task and change scaling mid-session; the session pauses and asks in both cases and issues no action computed from the old topology.
- Coordinate test: on a mixed-scaling two-display setup, a grid of target clicks lands within tolerance on both displays, with per-display coordinates recorded for every frame and action.

### SF-042 — First real Drive task, end to end

Run the headline desktop proof: a real, multi-step task on the user's own class of desktop — not a fixture — driven in Drive mode from a spoken request to a verified end state, with the full six-clock timing record (observation, transport, inference, dispatch, app response, feedback) written to the local log. The task is chosen to cross at least two applications and to include one confirm-class step, so the gate path is exercised in anger.

Acceptance tests:

- Completion proof: the task's end state is verified independently of the agent's report, and every step carries a StepResult with its evidence.
- Gate-in-anger test: the confirm-class step pauses, names itself plainly, and proceeds only on the user's answer; payload drift after approval (changed recipient, amount, or text) voids the approval and re-asks.
- Replay test: the recorded plan object replays through the Dry-run consumer and the log consumer unchanged, showing that UI, dry-run, replay, and MCP all read the same plan.

### SF-043 — Headline game proof

Run the Ruling 2 proof: an agent drives a real, fast-paced Steam game through SnowFall's Game profile, end to end, for a sustained session — local fast lane only for in-game actions, under the Slice 34 gate posture (gate-judged Game session token; nothing above navigate class, and nothing leaving the game, without a per-action Hugr Gate verdict) — while frame-to-action latency, input rate, and stop responsiveness are measured live. This is the wave's headline: if SnowFall is fast enough for a fast game, the desktop claims inherit the credibility.

Acceptance tests:

- Sustained-play test: the session runs at the gaming budgets from the performance spec for its full duration, with p50/p95 frame-to-action numbers published from the run's own telemetry, not from a separate micro-benchmark.
- Stop-in-game test: takeover and the hard chord both halt in-game input within the stop budget, mid-stream, with no stuck keys afterwards.
- Boundary test: a purchase or message action arising during play leaves the fast lane, is judged by Hugr Gate, and without human confirmation does not execute.

---

## Wave 8 — Ship-Shape

Goal of the wave: a stranger on a fresh Linux machine can install SnowFall in one command, understand exactly what leaves their computer and when, run the benchmark themselves, and trust that what ships is what was proven in Wave 7.

### SF-044 — Packaging and one-command install

Package SnowFall for native installation — distribution packages plus a documented from-source path — with the client starting the brain on demand as a plain child process and stopping it on quit. The installer declares every system touch in advance (desktop file for shortcut registration, portal permissions it will request, any input-access group decision) and asks before making it. No step of the reference install requires root, sudo, a setuid helper, or an input-device group; any privileged input fallback is a separate, labelled opt-in outside the reference install, never silently installed. No container image is produced or required at any step.

Acceptance tests:

- Fresh-machine test: on clean GNOME and KDE installs, one command produces a working SnowFall that passes the Slice 37 smoke battery, with no manual steps and no leftover processes after quit.
- No-residency test: after uninstall, no service, timer, autostart entry, or background process from SnowFall remains; uninstall removes the program and its desktop file while leaving the user's config, journals, and ledger untouched unless the user separately chooses a purge; after a normal quit, the brain process is gone if SnowFall spawned it and untouched if it was adopted.
- No-root test: the full install, first run, and uninstall complete on a stock user account with no sudo prompt, no setuid helper, and no group-membership change; a machine with no portal backend at all is a hard stop with a plain-language explanation from the doctor, not a silent degraded mode.
- Config-purity test: the shipped packages are grepped for literal addresses and ports; every endpoint in the running system traces to config or environment.

### SF-045 — Privacy surface and "what leaves your computer"

Write and wire the plain-language privacy account: which providers receive frames, audio, or transcripts under each configuration; that frames are never saved by default and logs hold action text and timings, not images; that keys sit in the OS keyring and are held by the brain only; and that a local-only configuration sends nothing off the machine. The document is generated from the actual provider registry and config schema, so it cannot drift from the code, and the running UI shows the current session's data posture on demand.

Acceptance tests:

- Drift test: add a dummy provider to the registry in a test build; the generated privacy account changes to include it, failing the build check if it does not.
- Local-only proof: with the local-only profile selected, a full benchmark family runs under network observation with zero external connections, matching the document's claim exactly.
- Posture test: the in-app posture view and the document agree for cloud, hybrid, and local configurations, field for field.

### SF-046 — Documentation set

Complete the shipped documentation: install and first-run guide, mode guide with the capability promises stated as promises, the gate rulebook (seven classes, default policies, hard refusals, grants and their expiry), the protocol v1 reference including the latency budgets and cleanup checklist any third-party brain inherits, the benchmark guide, and a troubleshooting volume built from the real failure taxonomy. README files are extended by hand edits only, never overwritten.

Acceptance tests:

- Stranger test: a tester with no prior SnowFall exposure installs, completes onboarding, and finishes a guided fixture task using only the shipped documents; every place they stall is logged as a documentation defect.
- Accuracy sweep: every command, config key, and mode name in the documents is executed or looked up against the shipped build; a single stale reference fails the slice.
- Rulebook parity test: the documented gate defaults are diffed against the gate's own policy table as loaded by the build; they match exactly.

### SF-047 — Upgrade, rollback, and recovery hardening

Build the maintenance paths: in-place upgrade that preserves config, grants, and journals — an upgrade never restarts a running session and applies on next launch; rollback to the previous version; and crash recovery that resumes as a new session linked to the old one, offering a summary of the task and its last completed action, and never replaying an uncompleted irreversible action — such actions are only ever re-proposed through Hugr Gate.

Acceptance tests:

- Upgrade test: upgrade a configured installation mid-history; config, grants (with expiries intact), and journals survive, and the first post-upgrade session passes the smoke battery.
- Rollback test: roll back and show the same state readable and the smoke battery green on the older build.
- Crash test: kill the brain and separately the client mid-task, including during a confirm-class step; recovery offers the summary, starts a new linked session, and the irreversible step is re-proposed — not replayed — in every repetition.

### SF-048 — Release gate and published baselines

Freeze the release criteria from Wave 7's real numbers: SF-Bench baselines published with suite, profile, and date attached; the safety family showing zero misses; interruption honoured within budget; gaming budgets met on the reference profile. Publish failures and traces alongside passes. Any criterion the build misses is printed as missed in the release notes — a release may ship with a named miss only by Volmarr's explicit word, and the miss stays named.

Acceptance tests:

- Gate-run test: one command runs the full release gate from a clean checkout and produces a single pass/miss report in which every criterion cites its evidence file.
- Honesty test: deliberately break one criterion in a test build; the gate reports the miss and the release-notes generator carries it as a named miss, not a footnote.
- Reproducibility test: a second machine with the same profile reproduces the headline benchmark row within the stated tolerance, or the row is downgraded to single-machine status in the report.

### SF-049 — v1 release preparation

Assemble the v1 release: versioned source tag, built packages from Slice 43, the documentation set from Slice 45, benchmark baselines from Slice 47, and a clean-room statement recording that SnowFall is an original implementation built from studied behaviour and public interfaces. Prepare — but do not perform — every outward step: announcements, uploads beyond the project's own repository, and any public publishing wait for Volmarr's explicit word, per the standing pause-lines.

Acceptance tests:

- Contents test: the release bundle is inventoried against a manifest; everything in the manifest is present, and nothing outside it (no journals, keys, frames, or user data) is inside the bundle.
- Clean-room test: the shipped tree passes the project's clean-room checks — no copied code or long text from any studied system, and the study clone was never on the build path.
- Final smoke test: the exact release packages, installed fresh, pass the Slice 37 battery, one voice task from Wave 5, one Background task and one Drive task from Wave 6, and the stop battery from Slice 39 — the whole product, as shipped, in one run.

*End of Part B. Waves 5–8 complete the roadmap: voice and providers make SnowFall live, companion and modes make it trustworthy at the seat, proof makes its claims measured, and ship-shape makes it something a stranger can install, audit, and keep.*

## Wave 9 — VR (appended 2026-12-15, Volmarr's commission)

SnowFall gains PCVR support through SteamVR: a virtual, code-only headset the
agent "wears" — SnowFall's own OpenVR driver presenting simulated mainstream
headsets, Meta Quest 3 (PCVR) first. Full design: docs/VR-DESIGN.md.

- **SF-050 — SteamVR driver harness.** The OpenVR driver (null-headset pattern);
  headset-profile library in config (Quest 3 PCVR first); identity probe battery.
- **SF-051 — VR perception.** Driver eye-texture tap into the capture pipeline;
  pose telemetry; frame budgets.
- **SF-052 — VR actuation.** Pose/button injection through the ten-gate lane;
  stop freezes pose and releases controllers, measured.
- **SF-053 — VR profile and Gate classes.** VR action classes under Hugr Gate;
  modes binding.
- **SF-054 — VR proof.** A SteamVR sample application driven end-to-end;
  SF-Bench VR family; claims graded. Real VR worlds are a separate commission.

## Wave 10 — Learning, Practice, and Deeper Awareness (SF-055..SF-062)

Design: docs/LEARNING-DESIGN.md (commissioned by Volmarr 2026-12-15 evening). Build order follows Wave 9; desktop slices carry no VR dependency.

- **SF-055 — Text awareness.** OCR over captured frames enters the perception model as elements with text, bounds and language tags; foreign scripts included; coverage measured per language against known-text fixtures (unmeasured = UNKNOWN). Local OCR leg + vision-provider leg, cross-checked where both exist. Claims: C-186.
- **SF-056 — Icon and visual element awareness.** Visual detection of icons, buttons, menus, fields on tree-blind surfaces; class + confidence under the four-state discipline; fusion with the tree as two witnesses (agreement compounds, disagreement journaled); targeting only via fingerprint discipline. Claims: C-187.
- **SF-057 — The spatial model.** Persistent layout graph (bounds, containment, relations), region memory across frames and sessions, change computed against the model; VR pose-space extension hook for SF-051's space. Claims: C-188.
- **SF-058 — Workflow learning.** Trace capture (steps, preconditions, fingerprint targets, outcomes) -> generalisation (parameterised variables, invariant spine) -> the workflow library: provenance, living summary, success/failure history, retrieval by task similarity; revision and demotion by evidence. Claims: C-189.
- **SF-059 — Practice mode.** Learned workflows rehearsed in Dry-run containment (fixture rig + contained real apps), scored per run (completion, step accuracy, targeting accuracy, time); promotion gate to trusted standing requires named rehearsal evidence including one changed-conditions run. Claims: C-190.
- **SF-060 — Motor patterns.** A library of named, parameterised movement/manipulation patterns defined by timing shape; locomotion distinct from articulation; practiced under SF-059; graded by outcome against Game-profile budgets. Claims: C-191.
- **SF-061 — Speed and accuracy.** Baseline ledger first (perception latency, targeting hit-rate, SF-Bench success/step counts on the current tree); improvements aimed at measured bottlenecks; every claimed gain a re-measured delta on the same battery. Claims: C-192.
- **SF-062 — Workflow packs + Wave 10 gate.** Office pack and gaming pack shipped as data, every workflow carrying its practice record; materially changed targets return workflows to candidate standing. Wave gate grades C-186..C-193. Claims: C-193.

### Wave 10 addendum — Hands (commissioned 2026-12-15, later the same evening)

- **SF-063 — Clipboard mastery.** Multi-format clipboard read/write (text, HTML, image, file lists); round-trip verification (set, read back, compare) before any paste is trusted; contents as provenance-carrying untrusted data; credential pastes judged as the credentials class; history perceived (Klipper under the KDE pack), never silently used; the sentinel discipline stands. Claims: C-194.
- **SF-064 — Keyboard fluency.** Chords and sequences with correct timing; per-application shortcut discovery from exposed binding maps; keyboard-only navigation of menus, dialogs, desktops; focus proven before action; foreign-text composition (dead keys, compose sequences, input methods). Claims: C-195.
- **SF-065 — Terminal mastery.** The command/prompt/output loop as a perception-action discipline; exit codes as verdicts; long processes awaited on real signals; TUI navigation by text grid; terminal tasks proven by their own output and exit status. Claims: C-196.

### Wave 10 addendum II — Hands, deeper (commissioned 2026-12-15, same evening)

- **SF-066 — WASD and directional mastery.** Sustained holds with proven releases (stuck key = named defect class), diagonal composition as one intention, tap-versus-hold discipline, genre movement shapes, per-game binding discovery; graded by the path travelled. Claims: C-197.
- **SF-067 — Virtual game controllers.** Software-only virtual gamepads presented as real devices (graded sticks, analogue triggers, D-pad, profiled layouts as data - Xbox-style, PlayStation-style, generic), physical controllers triggered virtually through the same lane; Game-profile fast lane; kill switch centres/releases, proven by readback. Claims: C-198.
- **SF-068 — Mouse mastery.** Plausible trajectories with acceleration and settling, precision landing graded by first-touch hit rate, deliberate hover, drag paths that hold their object, honesty across DPI/acceleration/mixed scaling; speed only against SF-061 baselines. Claims: C-199.
- **SF-069 — Mouse buttons and wheel.** Left/right/middle/side buttons as individual skills, click timing (single/double/triple as distinct intentions), chords, click-during-drag, wheel in discrete ticks and smooth scroll plus horizontal; graded by produced movement. Claims: C-200.

### Wave 10 addendum III — Overlays, combinations, and the Atlas (commissioned 2026-12-15, same evening)

- **SF-070 — Overlay fluency.** Overlays (Steam, Discord, GPU, recording, SnowFall's own) perceived as their own surfaces: presence, input focus, stacking order; opened/navigated/dismissed deliberately; overlay chrome never mistaken for the application; a mid-action overlay is a perception event (pause the intention, address the overlay, return). Claims: C-201.
- **SF-071 — Combination and escape mastery.** Combination semantics on SF-064's fluency: escape as the layered universal unwind, each press's effect known before pressing (double-Esc stop stands as house law); per-program combination catalogs discovered and recorded in the Atlas, never guessed where an entry exists. Claims: C-202.
- **SF-072 — The Atlas.** SnowFall's own knowledge database of games and programs: genre/kind, bindings, menu structures, movement patterns, overlay behaviour, workflows, quirks. Steam first - the founder's installed library seeds it, public Steam knowledge widens it; every entry carries provenance and confidence; stale entries marked when updates overtake them. Claims: C-203.
- **SF-073 — The learning Atlas.** Every session writes back: bindings confirmed/corrected, menus mapped, patterns observed, and new flows generalised, practised (SF-059) and shelved beside their program. Learned entries are claims with evidence; cross-program assumptions are never silent. Claims: C-204.

### Wave 10 addendum IV — Kista, challenges, and the human grain (commissioned 2026-12-15, same evening)

- **SF-074 — Kista integration.** Kista is the single store for passwords and needed data; SnowFall is a client. Retrieval by target identity (browser/app/field, field-identity predicate), Gate-judged under the credentials class, injected via the injection lane; the secret never touches journal, perception packets, workflow traces, or the Atlas. Address in config only. Claims: C-205.
- **SF-075 — Challenges and puzzles.** A solving faculty for captchas and kin: classify the kind (image selection, distorted text, slider, checkbox, logic/pattern), solve with the house eyes and hands (C-186/C-187/C-199), journal attempts, grade by the door opening; per-kind solve rates kept in the Atlas; attestation-demanding challenges escalate to the human, never faked. Claims: C-206.
- **SF-076 — The human grain.** A seeded, bounded variation engine over trajectories and workflow timing (curvature, speed profile, micro-corrections, dwell, typing rhythm, scroll settle), its seed journaled; natural motion for software tuned to human rhythms, identity honesty untouched. Claims: C-207.

### Wave 10 addendum V — Unicode, and the seeing eye (commissioned 2026-12-15, same evening)

- **SF-077 — Full Unicode.** All planes and blocks in perception and production: emoji grammar (ZWJ, modifiers, flags, keycaps), combining marks, RTL, CJK, symbols read as meaning; written via codepoint/compose/input methods; per-block round-trip proof, gaps named in the Atlas, no silent mojibake. Claims: C-208.
- **SF-078 — Visual and UI knowledge.** Iconography semantics, platform design languages (Material, Fluent, Apple, KDE, GNOME, web patterns), layout archetypes as Atlas knowledge feeding perception and navigation; an unfamiliar app is read through its design language first. Claims: C-209.
- **SF-079 — Design knowledge and the aesthetic faculty.** Composition, colour, typography, spacing as working knowledge; aesthetic assessment of screens/layouts/images with reasons in the craft's vocabulary, applied in creative work; assessments recorded as assessments; the founder's taste learned as a governing profile. Claims: C-210.

### Wave 10 addendum VI — Colour, art, and the moving image (commissioned 2026-12-15, same evening)

- **SF-080 — Colour and art theory, visual art knowledge.** The deep library under SF-079: colour theory whole (harmonies, interaction, culture, contrast as craft), art theory (composition, perspective, light and shadow, visual narrative), visual art knowledge across media and movements - perception recognises how an image was made and in what tradition. Claims: C-211.
- **SF-081 — The moving image.** Video editing grammar, video making (shots, framing, coverage), the classic animation principles as practical keyframe knowledge, cartooning workflows (frame-by-frame, onion skinning, cycles), stop-motion discipline (incremental movement, capture hygiene, light consistency) - aimed at the creative applications SnowFall drives. Claims: C-212.
- **SF-082 — Creative production flows.** A creative pack for the workflow library: edit a video end to end, animate a short sequence, run a stop-motion capture session - practised under SF-059, reviewed by the aesthetic faculty (SF-079), and proven by the exported artefact (exists, plays, carries the intended duration and streams). Claims: C-213.

### Wave 10 addendum VII — Shape, motion, path, depth, and physics (commissioned 2026-12-15, same evening)

- **SF-083 — Shapes awareness.** Geometry as a perception primitive: named kinds (circles, polygons, curves, silhouettes and parts) recognised by structure; feeds targeting, icon semantics (SF-078), and drawing (SF-081). Claims: C-214.
- **SF-084 — Movement awareness and prediction.** Objects tracked with identity held; velocity/acceleration estimated; trajectories predicted with stated confidence and measured error; interception graded by hit rate. Claims: C-215.
- **SF-085 — Path understanding.** Paths as first-class things (shape, cost, branches, blockages): followed, rejoined after divergence, re-planned, recorded into the Atlas. Claims: C-216.
- **SF-086 — 3D understanding.** Objects as volumes (faces, orientation, occlusion), scenes in three axes; serves flat-screen 3D and VR (Wave 9); graded in 3D terms, never flattened. Claims: C-217.
- **SF-087 — Physics.** A working physics engine + knowledge (gravity, projectiles, momentum, collision, friction, bounce) grounding SF-084's predictions with assumptions stated openly; physics vetoes implausible perception. Claims: C-218.

### Wave 10 addendum VIII — Vector graphics (commissioned 2026-12-15, same evening)

- **SF-088 — Vector graphics.** Dual awareness: visual (paths, nodes, Beziers, strokes, fills, gradients, path operations through SF-083's shapes) and structural (a vector file - SVG above all - read as the exact geometry it describes, as data). Skills: creating/editing in vector editors (node editing, path operations, tracing, type on a path); structural edits verified structurally, visual results verified visually. Claims: C-219.

### Wave 10 addendum IX — Every picture, and minds (commissioned 2026-12-15, same evening)

- **SF-089 — Every picture format.** PNG, JPEG, animated GIF, WebP, AVIF, HEIF/HEIC, JPEG XL, TIFF, BMP, ICO, TGA, EXR/HDR beside SVG: read, rendered, converted, produced, real properties known (alpha, animation, depth, metadata); per-format round-trip proof; failures named as gaps. Support means able, not default. Claims: C-220.
- **SF-090 — Theory of mind.** Models of what others believe, intend, and expect - false beliefs included - for the founder, collaborators, players, and dialogs; every model journaled as inference, revised on evidence, never reported as knowledge of an inner state. Claims: C-221.
- **SF-091 — Metaphysical theory of mind.** The frameworks of what a mind is: the philosophy-of-mind canon and the Norse many-parted person (hugr, muninn, ond, hamr, fylgja), held as reasoned knowledge including SnowFall's own place among them; frameworks claimed as knowledge, never as settled. Claims: C-222.

### Wave 10 addendum X — The remembered body (commissioned 2026-12-15, same evening)

- **SF-092 — The movement and action journal.** The SF-008 journal deepened into a consulted faculty: every movement and action logged with spatial/temporal context and outcome, and actively recalled before acting - the substrate under workflow traces (SF-058), motor refinement (SF-060), and the steady self (SF-091). A claimed memory must match the journal; the journal governs any difference. Claims: C-225.
