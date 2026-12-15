# SnowFall — Project Memory Map (Draft)

**Status:** Draft synthesis from the 200 research notes (design atoms D001–D032, freefall study atoms F001–F100, Linux atoms L001–L042, Skydive atoms S001–S026) and Rulings 1–3. Not yet ratified as the living map. Cross-checked 2026-12-15: Ruling 2 and Ruling 3 sections added by the checker (see §5.3–§5.4); they were missing from the original draft.
**Scope:** Linux only. Clean-room reimplementation, in original wording and code, of the behaviours studied in OpenAI Skydive and the freefall project.
**Purpose of this document:** A single place to find what SnowFall is, how its parts fit, where each part lives, what has been decided, and what still waits on Volmarr.

---

## 1. What SnowFall Is

SnowFall is a desktop agent for Linux. A person holds a push-to-talk key, speaks or types a task, and the agent begins work while the request is still being spoken. It watches the screen through change-gated frames and accessibility snapshots, plans one small step at a time, and — only after a safety verdict — clicks, types, scrolls, presses keys, or waits. It can explain and point without acting, rehearse a plan without touching input, work inside one chosen application while the person's own pointer stays free, or drive the real pointer and keyboard.

Four promises run through every part of the design:

1. The person can stop it instantly, by several independent means.
2. No action reaches the machine without passing the decision layer.
3. Nothing runs as a permanent or boot-enabled service; the program starts on demand and leaves when quit.
4. Frames, audio, and secrets are handled as private material by default, not as data to keep.

## 2. Architecture Map

SnowFall is three processes, plus a decision layer that stands between planning and execution.

```
                        ┌─────────────────────────────┐
   Person ── voice ───► │                             │
   Person ── text ────► │        snowfall-brain       │
   MCP caller ────────► │  session state, task list,  │
                        │  planner, decider,          │
                        │  provider layer, run logs,  │
                        │  CLI, MCP surface           │
                        └──────────────┬──────────────┘
                                       │ proposes an action record
                                       ▼
                        ┌─────────────────────────────┐
                        │          Hugr Gate          │
                        │  allow / confirm / deny /   │
                        │  escalate — fail closed     │
                        └──────────────┬──────────────┘
                                       │ verdict bound to that action
                                       ▼
   Versioned JSON over WebSocket (loopback, token, config/env address)
                                       │
                        ┌──────────────┴──────────────┐
                        │       snowfall-client       │
                        │  capture, microphone,       │
                        │  accessibility, input,      │
                        │  hotkeys, tray, kill switch │
                        │  — re-checks verdict + mode │
                        └──────────────┬──────────────┘
                                       │ spawns and supervises
                                       ▼
                        ┌─────────────────────────────┐
                        │      snowfall-overlay       │
                        │  ghost cursor, highlights,  │
                        │  annotations, mode badge,   │
                        │  countdown, stop button     │
                        │  — no input focus, excluded │
                        │    from capture             │
                        └─────────────────────────────┘
```

### 2.1 snowfall-brain

- Language proposed: Python 3.12+ on asyncio. Final language is an open decision (see §7).
- Owns no display code. It never captures the screen, opens the microphone, or injects input directly.
- Owns: the session state machine, the task list, the planner, the faster narrow-question decider (a proposer only — it never judges; Hugr Gate judges, §5.1), the provider layer, run logs, the command-line interface (`snowfall serve`, `snowfall run`, `snowfall mcp`), a local WebSocket server, and the same gated surface exposed as an MCP server.
- Holds provider keys, taken from the operating-system keyring. Keys never cross the WebSocket.
- Runs as a plain child process. The client starts it on demand if none answers, adopts a brain that is already running, and at teardown stops only a brain it started itself.

### 2.2 snowfall-client

- Native Linux program; language proposed as Rust, with Qt6/C++ as the alternative still open.
- Owns only what the operating system grants it: screen capture, microphone, input injection, accessibility reading, system tray, global hotkeys, and the kill switch.
- Executes only actions that carry a gate verdict, and re-checks both the verdict and the current mode itself before acting, so a faulty brain cannot cause input in a non-acting mode.
- Owns the platform layer internally (see §3).

### 2.3 snowfall-overlay

- A separate process, spawned and supervised by the client.
- Renders the ghost cursor, element highlights, annotations, the mode badge and session indicator, the confirmation countdown, and the stop button.
- Takes no input focus and is excluded from capture, so the planner never sees the agent's own markings as screen content.

### 2.4 Hugr Gate — the decision layer

See §5.1 for Ruling 1. In the map, the Gate sits on every path from intent to execution: planner output, instant commands, voice commands, and external MCP calls all propose; the Gate alone decides.

## 3. Platform Layer (inside the client)

Two backends, with Wayland as the primary target:

- **Wayland:** capture through the xdg-desktop-portal ScreenCast path with PipeWire; input through the portal RemoteDesktop path and libei; accessibility through AT-SPI2; overlay through wlr-layer-shell on wlroots compositors (sway, Hyprland), with fallback arrangements on GNOME and KDE. Per-compositor support is not yet verified and needs a test matrix before fallback behaviour is frozen.
- **X11 (fallback):** capture through XDamage/XShm, input through XTest, overlay as an override-redirect window.

Degradation is explicit, never silent. If Wayland input is unavailable, the session falls back to Guide or Dry-run rather than aborting or pretending. If a target window cannot be captured on its own, no frame is sent and there is no quiet fall-back to a full-desktop capture without the person picking again.

## 4. Where Things Live

| Concern | Home |
|---|---|
| Session state, task list, planning, logs | Brain process |
| Provider calls and provider keys | Brain process; keys in the OS keyring (freedesktop Secret Service), read by the brain only at the moment of use. Environment variables are a secondary, call-time-only source and are never persisted (D015). Keys never cross the WebSocket |
| Capture, microphone, input, accessibility, hotkeys, tray | Client process |
| All on-screen marking (ghost cursor, highlights, countdown, stop) | Overlay process |
| Allow / confirm / deny / escalate verdicts | Hugr Gate |
| Wire contract between brain and client | One WebSocket, versioned in both the path (`/v1/session`) and every message envelope |
| Configuration (address, port, modes, per-role models, policy) | Config file and environment variables only — never literals in code |
| Session journal | Local JSONL file: session id, state transitions, capabilities, mode changes. No images, no audio, no keys |
| Audit log | Local, append-only: decisions at the send class and above — timestamp, class, secret-free preview, outcome |
| Interruption signalling inside the client | An in-process bus plus a Unix socket under the runtime directory, so planner, actuator, streamer, audio, and MCP subscribers all hear a stop |
| Saved frames | Nowhere by default. Frames are change-detected, downscaled, timestamped, and discarded; logs keep action text and timings, not pictures |

### 4.1 The wire protocol in brief

- One WebSocket carries one session. Text frames carry JSON control messages; binary frames carry image payloads, each immediately preceded by its metadata message.
- Every message shares an envelope: protocol version, type, session id, a monotonic per-sender sequence number, a monotonic timestamp, a correlation id, and a body. Monotonic time is used so staleness can be detected despite clock skew.
- The client speaks first. No command is valid before the session is ready.
- Frames are change-gated — sent on material pixel change, with a keyframe at least every two seconds and on resize, focus change, or request. The client keeps only the newest pending frame; dropped frames are visible as skipped ids, and orphaned binary payloads are discarded.
- Accessibility snapshots give each element a per-snapshot id, role, name, bounds, available actions, and editable and sensitive flags. Password and other sensitive elements never carry values.
- Commands carry a command id, a task id, the frame and optionally the snapshot they were based on, a risk level, and exactly one verb from a small closed set: move, click, drag, scroll, key, type, activate, wait, annotate, say, done. New capability means a new verb, never a free-form script.
- Results report ok, failed, stale, rejected, or cancelled. A coordinate-based command based on an older frame than the newest captured frame, or on a window that has since resized or been retargeted, must be reported stale. Duplicate command ids return the cached result rather than executing twice.
- Cancellation is task-scoped: cancelling a task aborts its queued commands, each answered as cancelled; an in-flight keystroke completes and an in-flight drag is released safely.
- Liveness is by ping/pong every five seconds. After three missed pongs the client stops executing and the brain marks the session lost.
- Unknown message types are ignored and logged, never fatal. Errors carry a code, detail, and a fatal flag.
- Transport is loopback-only by default, guarded by a per-install random token. Non-loopback use requires encrypted transport and is off by default.
- Reserved but not built in version 1: streamed raw audio chunks (the default is streamed partial transcripts plus a final transcript), multi-window targets, and remote sessions.

### 4.2 Session lifecycle in brief

One state at a time:

```
DISCONNECTED → PROBING → PERMISSION_CHECK → INTRO_DRY_RUN → READY ⇄ LIVE ⇄ PAUSED_* → TEARDOWN → DISCONNECTED
```

with RECOVERING and FAILED reachable from any connected state.

- **Connect:** the client opens the WebSocket, sends a hello with a fresh session id, its version, and protocol version 1. If nothing answers within about three seconds, it spawns the configured local brain as a plain process and retries for up to about ten seconds.
- **Probe:** within about five seconds the two sides exchange capabilities — display server, compositor, capture path, input path, accessibility availability, microphone, monitors and scaling, provider reachability.
- **Permissions:** capture, input injection, microphone, and accessibility reading are checked and granted separately. Denied capture or input blocks the acting modes; denied microphone leaves text working; denied accessibility leaves vision-only working.
- **Intro dry-run:** the first session for a given client and provider pair plans against the real screen, overlays intended targets, injects zero input, and waits for the person to promote it explicitly to Ready. Later sessions may skip this only when capabilities and provider are unchanged.
- **Live:** frames, partial transcripts, and typed instructions flow to the brain; commands return only through the Gate. Modes can switch mid-session without reconnecting, and any escalation is re-confirmed.
- **Pauses are typed:** user pause, takeover pause, safety pause, and fault pause. Triggers include the stop hotkey, double-Escape, real pointer or keyboard takeover, an unanswered Gate question, a lost permission grant, and missed heartbeats. Resume requires a fresh frame and a capability spot-check, discards everything queued before the pause, and announces itself. A takeover pause never auto-resumes.
- **Teardown:** either side may send a goodbye with a reason. The client stops capture and microphone first, then input, then the socket, then the brain only if it spawned it. A proposed idle timeout applies only while Ready, is announced a minute ahead, and never fires mid-task.
- **Recovery is resume-as-new, never replay:** a recovery offer summarises the task and the last completed action, starts a new session id linked to the previous one, and never replays an uncompleted irreversible action — such an action may only be proposed again through the Gate.
- Only one live session per desktop seat; a second connection for the same seat is refused and names the existing session.

### 4.3 Targeting: element-first

- The planner is given short-lived element references, never raw accessibility paths and never bare coordinates in the first instance. A reference is valid only inside its snapshot, checked against a fingerprint built from the application's identity, role, name, a truncated parent chain, and position among same-named siblings.
- Before acting, the reference is re-resolved: an exact match acts; a fingerprint match with moved bounds acts semantically or recomputes the centre; a missing, renamed, or defunct element returns a stale result with a fresh snapshot so the planner chooses again. Old coordinates are never retried blindly.
- The action ladder, in strict order, with the rung used logged for every action: accessibility semantic action → accessibility bounds with synthesised input → OCR/text search → vision-model grounding → ask the person to point.
- Verification is part of acting: state, value, or text is re-read afterwards, and the observed result — not the intended one — is reported.
- Ambiguity is a result, not a guess: duplicates are narrowed by parent context, description, and ordinal, and if still ambiguous the agent asks or abstains.
- Non-enabled, non-visible, and zero-size elements are context, not targets. Fallback results keep their source label and lower confidence; confidence is never silently upgraded.
- One coordinate space is declared — global logical coordinates — with the snapshot's scale factor recorded and conversions made explicitly at the boundaries.

## 5. Key Decisions

### 5.1 Ruling 1 — Hugr Gate is the decision layer (binding)

The decision layer is **Hugr Gate, never Jev**. Providers, the planner, the decider, voice input, and MCP callers only **propose**. Hugr Gate alone judges each proposal and returns one of **allow, confirm, deny, or escalate**. The Gate **fails closed when it is unreachable**: no actuating action executes without a verdict. The only continuation permitted without a verdict, per the Hugr Gate spec §10, is non-actuating: observe/navigate classes may proceed under local deterministic rules only, and plan-only modes may keep planning and explaining because they post no input. Everything at send class and above is denied, mode raises and promotions freeze, and open prompts close as denied. The client independently re-checks the verdict and the current mode before executing, so a defective or compromised brain cannot produce input in a non-acting mode.

Consequences carried through the design:

- The protocol's risk field and its confirm-request / confirm-response exchange are the wire surface of the Gate. A command marked as needing confirmation never executes without an unexpired approval bound to that exact command id; confirmations carry a plain-language summary and a reason, expire (proposed at sixty seconds), and default to deny on timeout.
- A mode raise, a one-step promotion from Background to Drive, and any sensitive step are confirm-decisions for the Gate. Nothing promotes itself.
- An unanswered Gate question is a pause trigger in its own right, and a safety pause resumes only once the question is answered.
- On any interrupt, an open Gate prompt closes and counts as denied, and the resume token is invalidated so a stale message cannot restart actuation.
- MCP callers receive exactly the same verdicts as internal callers, and a confirm request surfaces to the human — never back to the caller for self-approval.

### 5.2 Other settled decisions

- **Three-process split** (brain / client / overlay) with the ownership boundaries in §2. The brain never touches the display; the client never calls a model; either side may crash and restart without the other acting unsupervised.
- **Four modes, one vocabulary — plus the Game profile added by Ruling 2 (§5.3).** The names `dry-run`, `guide`, `background`, and `drive` are identical in the command line, the configuration, and the protocol. Dry-run is the default everywhere; Drive is never a default.
  - *Dry-run* plans against live capture and the accessibility tree and presents a numbered plan — target, action, expected result, and a sensitivity flag per step. The person may edit or drop steps. Approving a plan approves a document only; it executes nothing and raises no mode. Plans carry an id and a hash of the screen state and expire after ten minutes or on a material window change.
  - *Guide* holds no actuator at all: it highlights and explains, in voice and text, and re-highlights as the person progresses. The person's clicks remain their own.
  - *Background* is bound to exactly one user-picked target, identified by application/window id plus process id, and works in a strict tier order: semantic accessibility actions first, then a boxed instance running in a nested or headless compositor with its own seat, pointer, clipboard, and bus, then — X11 only, labelled experiment-only — synthetic events sent to a window. It never moves the person's pointer, never raises or focuses the target on the person's seat, and never uses the person's clipboard. If no tier can perform a step, Background stops, explains why, and offers Guide instructions or a Gate-confirmed one-step Drive promotion. Target exit or identity mismatch halts the session rather than retargeting it. On a normal Wayland seat there is no background pointer: the portal, libei, virtual-pointer, and uinput routes all inject into the shared seat and are therefore Drive behaviour.
  - *Drive* uses the real shared-seat pointer and keyboard, verifies every step by screenshot or accessibility read-back, and pauses within one step on interruption. It ships last, because it carries the highest trust cost.
- **Capability tokens enforce modes structurally.** Each session is issued a token scoped to its mode. Dry-run and Guide tokens hold no input capability and no actuator is even constructed for them. A Background token names one target and only the semantic and boxed actuators. A Drive token names the seat actuator. Mode lowering is free; any raise needs explicit confirmation naming the new mode.
- **A seven-class safety policy** sits behind the Gate's verdicts. Classification is per action, performed twice — once on the planner's intent and once on the concrete payload (the actual text, button, recipient, or amount) — and the stricter result wins. An optional fast risk scorer may only raise a class, never lower it; the deterministic rules stay authoritative, and if the scorer fails or times out the rules decide alone.
  - *observe* — capture, screen text, window listing, Guide pointing: allow silently, log only.
  - *navigate* — focus, open, scroll, click a plainly reversible control: allow silently.
  - *type* — typing, pasting, editing, unsubmitted form filling: allow, with the pending text shown; hard-blocked patterns refuse.
  - *send* — message, email, post, submit, upload, any off-machine share: ask every time, with the design's only countdown (proposed eight seconds, configurable five to fifteen), after which it proceeds unless cancelled.
  - *delete* — delete, empty trash, overwrite, destructive key combinations, quitting with unsaved work: ask every time, no countdown; silence for sixty seconds is a refusal.
  - *purchase* — payment, subscription, checkout, payment details: ask, showing amount, currency, and payee; no countdown; sixty seconds of silence is a refusal.
  - *credentials* — password, code, API key, recovery phrase, card number: ask, naming the field and the site, never displaying the secret.
- **Hard refusals cannot be confirmed away:** typed shell text matching destructive patterns on a user-visible list; credentials entered into a site other than the one named; and any action whose target window cannot be identified. Refusals are spoken and shown, with the reason.
- **Remember-grants are narrow:** keyed to class, application, and counterpart (recipient, payee, or folder); they expire at the earliest of session end, twenty-four hours, or revocation; none exist for credentials or hard refusals; a purchase grant is capped at a stated amount ceiling; and a single action revokes all grants. There is deliberately no global switch that turns confirmations off — policy can only be loosened per class.
- **Content is never instruction.** Text found on screen, in documents, or in tool results cannot raise a grant, lower a class, or supply a confirmation. If an approved payload drifts — a changed field, recipient, amount, or text — the approval is void and the action is asked again. An ambiguous target is classified at the highest class it could plausibly reach.
- **The kill switch is a subsystem, built first.** Four triggers in priority order: (1) a hard-kill chord — proposed as double-Escape within 400 ms or holding Escape for 600 ms, with a remappable fallback chord — which hard-stops everything; (2) pointer or keyboard takeover — physical pointer movement beyond a small threshold not caused by SnowFall, any physical button, or any physical key other than the chord — which pauses actuation without ending the session; (3) a spoken stop at the next audio-frame boundary; (4) a user-interface stop — the always-available overlay stop button, closing the overlay, the `snowfall stop` command, or a D-Bus stop call. A hard stop lands in a STOPPED state: no input, no queued actions, and resumption only by a new explicit act by the person. The cleanup checklist is part of the contract: release all held keys and buttons, end any drag in place, cancel and clear the queue, treat open prompts as denied, stop capture and microphone and turn their indicators off, remove annotations, drop uncommitted clipboard or selection changes, write an audit record, and invalidate the resume token. SnowFall must never actuate unattended without a working hard-stop path, must degrade loudly if that path is lost, and must never claim a global shortcut binding succeeded without verifying it.
- **Interrupt latency budgets (proposed, to be measured and published):** interruption takes effect in under 100 ms; the chord-to-halt budget is 100 ms at the 95th percentile locally, pointer-preemption halt within 50 ms of crossing its threshold, no synthetic event emitted after the halt moment, held keys and buttons released inside the same budget, and model/stream teardown within 500 ms — with input always stopping before network teardown begins.
- **Performance budgets (proposed):** planner round trip under two seconds; decider under 750 ms; frames to the planner capped at a longest edge of 1280 px. Frame-rate and encoding defaults differ between notes and remain open (see §7).
- **Provider layer:** inside the brain, thin HTTP clients behind a single interface, with no vendor software-development kits. Each role — Planner, Decider, Realtime, Transcriber — is selected independently by a vendor-and-model string. Local servers (Ollama, LM Studio, vLLM, and other OpenAI-compatible endpoints) are first-class; a fully local run sends nothing off the machine.
- **Privacy defaults:** frames are never saved; logs contain no images; sensitive elements are redacted to role and flag; the journal and audit log contain no secrets; multi-monitor, mixed-scaling, or disappearing-monitor situations degrade to pause-and-ask rather than risk a click at stale coordinates; coordinates use the one declared space of §4.3 (global logical), with each display's origin and scale factor recorded in every frame and action message so conversions stay explicit.
- **Voice shape in version 1:** raw audio is not streamed by default. The client streams partial transcripts as words arrive and a final transcript to close an utterance, and the agent may begin acting while the person is still speaking. Streamed audio chunks are reserved for a live-provider mode.
- **One shared confirmation component** serves the tray client, the overlay, and voice, so a verdict means the same thing on every surface.
- **First-run shape:** the first session is a dry-run introduction, and the system graduates to live modes only on the person's explicit choice.

### 5.3 Ruling 2 — gaming-grade speed is a hard requirement (binding, added by cross-check)

Volmarr's Ruling 2 (2026-12-15): SnowFall must be fast and powerful enough for agents to play fast-paced Steam games through it. Consequences the original draft omitted:

- The realtime loop is designed to a gaming bar, not a desktop-automation bar: 60 fps-class capture on the local fast lane, minimal frame-to-action latency, high-frequency input injection, and per-frame budgets (D024's budgets are to be re-set against fast-paced game play, not office tasks — so the desktop performance budgets in §5.2 and the frame defaults in §7 Q9 do **not** govern the fast lane).
- A **local fast lane** is first-class: local speech-to-text + local vision/decider + the instant-command path, so play does not wait on cloud round-trips. Cloud providers remain available for deliberate desktop work.
- A dedicated **Game profile** joins the mode family alongside Dry-run, Guide, Background, and Drive: tuned for game windows and sustained input streams. Hugr Gate still judges anything that leaves the game (purchases, messages, system changes) — Game never bypasses Ruling 1.
- The benchmark suite (D019) must include fast-paced game tasks with measured frame-to-action latency. The headline proof is a real Steam game driven end-to-end by an agent through SnowFall.
- Other agents reach the same fast path through the MCP surface; the speed lives in SnowFall itself, not in any one driver.

### 5.4 Ruling 3 — every slice also pushes all to main (binding, added by cross-check)

Volmarr's Ruling 3 (2026-12-15): banking a slice means the green slice is merged into main in the clone, main is pushed with an explicit refspec, and `git ls-remote` verifies main's remote head moved to the merged commit — all in the same banking. A slice is not banked until main carries it. This applies to every slice in §6.

### 5.5 Obligations from the research notes not yet placed above (added by cross-check)

The original draft left these note obligations unrecorded; they are obligations, not options, until Volmarr rules otherwise:

- **Fully offline / local-first operation (D010, D015):** a fully local run (local providers, Demo/local path) always works with no keyring, no key, and no network; a missing keyring degrades capability, never honesty, and never falls back to a plaintext key file.
- **Configuration and secrets detail (D015):** one versioned TOML config under the XDG config home with CLI > environment > config > defaults precedence and atomic validated writes; `snowfall doctor` reports permissions, providers, and key presence by name only, never by value; keys are set through a hidden prompt, never a CLI argument; a stored, hash-bound disclosure acknowledgement records what the person agreed would leave the machine, and the disclosure card is generated from live configuration.
- **Threat model (D017):** prompt injection, steering, confirmation fatigue, and runaway loops are named threats with defences in the safety spec; §5.2's "content is never instruction" is only one part of this.
- **Test and benchmark batteries (D018, D019):** a deterministic fixture app and task suites, a public provider-comparable benchmark suite, and measured (not asserted) latency budgets are release gates.
- **Packaging (D020):** one-command install, portal-first, no root, and no permanent/boot-enabled service (reinforces §1 promise 3).
- **Licence and project hygiene (D021)** and **README/docs plan (D022):** recorded decisions are still owed in this map once the synthesis drafts are ratified.
- **Error taxonomy (D025):** user-facing failure language is a designed surface — failures name what happened in plain words, consistent with §4.1's error codes.
- **History and replay (D027):** beyond §4.2's resume-as-new recovery, what history is kept, shown, and replayable is a designed decision still to be placed.
- **Naming, voice, and i18n (D032):** names and voice/i18n conventions are a recorded obligation, not an afterthought.

## 6. Roadmap Slice Candidates (implied order)

1. Protocol core and brain skeleton — envelope, versioning, sequence and timestamp handling, session state machine, hello handshake, heartbeat and reconnect, the CLI.
2. Hugr Gate integration — the propose-to-verdict flow, fail-closed behaviour when the Gate is unreachable, client-side verdict and mode re-check, the confirmation flow with expiry and deny-on-timeout, and the sensitive-action countdown and veto.
3. Kill switch vertical slice, before any irreversible actuation — all four triggers exercised against a real synthetic drag and typing sequence, with halt latency and key/button release asserted from the real event stream.
4. Gate rulebook — the seven-class dual classifier, the policy table, the hard-refusal engine, the shared confirmation component, the stop/takeover subsystem, the grants store, and the audit log.
5. Provider layer — the single interface, per-role vendor-and-model configuration, one local and one cloud adapter, planner and decider latency measured against budget.
6. Client core on Wayland — portal capture with change detection and downscaling, portal/libei input, hotkeys and push-to-talk, tray and mode indicator.
7. Overlay process — ghost cursor, highlights and annotations, countdown, stop button, capture exclusion, wlroots layer-shell plus GNOME/KDE fallback.
8. Modes and safety acceptance — all four modes, capability tokens, Dry-run as the first-run default, interruption under 100 ms, user-input-wins behaviour.
9. Dry-run planner and Guide — numbered plans with sensitivity flags and expiry, ghost preview, Guide highlighting and explanation.
10. Element-first targeting — snapshots, fingerprints, reference resolution, the fallback ladder, and verification by re-reading.
11. Background mode — semantic tier with single-target binding and read-back verification, then the boxed tier with its own seat and profile handling.
12. Drive mode, last — seat actuation, per-step verification, interruption, pointer restoration, and full route and verification audit logging.
13. Voice pipeline — microphone chunks and partial/final transcript streaming, acting while speaking, the Transcriber and Realtime roles.
14. Session lifecycle hardening — capability probe and degradation, separate permission checks, typed pauses and resume rules, teardown and idle handling, crash recovery without replay, and the journal.
15. MCP surface — stdio and loopback HTTP with a bearer token, gated identically to the WebSocket surface.
16. Compositor and display test matrix — GNOME, KDE, sway, and Hyprland; multi-monitor, mixed scaling, and disappearing-monitor cases pausing-and-asking; the X11 fallback backend.
17. Game profile and local fast lane (Ruling 2) — 60 fps-class local capture, local STT + local vision/decider + instant-command path, sustained input streams, game benchmark tasks with measured frame-to-action latency, and the headline proof: a real Steam game driven end-to-end by an agent through SnowFall, with Hugr Gate still judging anything that leaves the game.
18. Test, benchmark, and packaging finish — the D018/D019 batteries as release gates, one-command portal-first no-root packaging (D020), licence/hygiene and docs obligations (D021, D022), error-taxonomy surface (D025), and history/replay placement (D027). Every slice above banks under Ruling 3 (§5.4): merged to main, explicit-refspec push, `git ls-remote` verified, in the same banking.

## 7. Open Questions for Volmarr

**Foundational choices (from the top-level design):**

1. Client language: Rust, or Qt6/C++?
2. Brain language: keep Python, or move to Rust/Go?
3. Default mode after onboarding completes: Background, or Drive?
4. Default planning posture: local-first, or a stronger cloud planner?
5. Compositor coverage at version 1: all targets at once, or wlroots plus KDE first?
6. Packaging route — and confirmation that on-demand, non-service startup is the only sanctioned mode.

**Protocol choices:**

7. Endpoint: reuse the proposed port 8765, or take a distinct SnowFall port to avoid collisions?
8. Raw audio in version 1, or transcript-only as proposed?
9. Frame defaults: the notes propose both a planner cap near 5 frames per second and a protocol default of 10 frames per second at 1280 px and JPEG quality 80 — which set governs?
10. Confirmation timeout and deny-on-timeout are proposed at sixty seconds — confirmed? And which risks, if any, may be pre-approved for a session?
11. One session per brain, or concurrent sessions to serve MCP callers?

**Session choices:**

12. Should the endpoint deliberately differ in shape from the studied system's, to avoid collisions?
13. Does the intro dry-run repeat only when the provider or model changes?
14. When a session pauses, does capture stop by default (privacy-first) or continue (faster resume)?
15. What Ready idle-timeout value, and should a live session idle into a pause rather than a teardown?
16. How are crash summaries surfaced, and how long is the journal retained?
17. Per-monitor session scoping, or one session per seat for version 1 (currently assumed)?

**Mode choices:**

18. Is the boxed Background tier — a new instance with a separate profile — acceptable in scope?
19. May Drive fall back to the privileged, layout-sensitive uinput route, which also works on lock screens, or is that route banned?
20. Is a one-step Drive promotion the right unit, or should promotion change the whole session's mode?
21. May an approved, unexpired Dry-run plan hand off to a new acting session, or must acting sessions always re-plan live?
22. Should Guide warn proactively about danger, or speak only when asked?

**Gate choices:**

23. Should the send countdown proceed on its own after the countdown, or require an explicit yes every time?
24. Is session-only the right default lifetime for remember-grants, and is a folder-scoped delete grant ever acceptable?
25. What purchase ceilings apply, and what events should force re-authentication?
26. Who curates the hard-pattern list — fixed, user-editable, or both?
27. Is pasting from a password manager ever allowed on the credentials path?
28. Audit-log retention, rotation, and export rules?

**Kill-switch choices:**

29. Does the proposed Escape-based chord overload Escape too heavily in fullscreen applications and games, and if so, what replaces it?
30. Is a consent-gated low-level input reader acceptable for takeover sensing, or portal-only sensing (weaker on some compositors)?
31. Should repeated preemptions in one turn — around three — escalate a pause into a hard stop?
32. Audit-record retention period for interruptions?

**Targeting choices:**

33. Should element references stay session-only, or may learned fingerprints persist per application across sessions, accepting the privacy and staleness risk?
34. Are the proposed snapshot defaults — a 150-element cap and a five-second time-to-live — right, or tighter for voice latency?
35. When accessibility and vision disagree about a sensitive action, is abstain-and-ask the rule?
36. Which AT-SPI binding: direct D-Bus, the C library, or the Python bindings — given Wayland, X11, and packaging?
37. How are virtualised lists paginated into snapshots?

**Unverified items needing live tests before promises are made:**

- Per-compositor portal and overlay support, including shortcut-portal availability across GNOME versions, KDE Plasma 6, sway, and Hyprland.
- Per-application accessibility coverage, especially Chromium and Electron applications on Wayland, and single-instance behaviour of boxed applications.
- The decider latency figure carried from the studied system (about 736 ms) is a benchmark to aim at, not a measured SnowFall result.
- Several studied-system details — countdown behaviour, remember behaviour, a confirmations switch, and one proposed desktop-file identifier — rest on secondary coverage rather than source, and are treated as proposals, not facts.

---

*End of draft. Decisions recorded here should be updated in this map in the same session in which they change.*

---

## Build progress

- **SF-001 banked (2026-12-15):** monorepo scaffold (`snowfall/` brain, client, overlay stub, protocol schemas, shared `tests/` harness), single config loader (TOML file then `SNOWFALL_*` env override; endpoint host/port, provider strings, mode, log location; no hardcoded IPs), on-demand launcher (client spawns brain as plain child when none answers, adopts an existing brain without owning its lifetime, first-run config defaults mode to `dry-run`). Acceptance battery: 8/8 tests passed on purplelongship (one-command build, IP-literal grep clean, env-var endpoint move proven by live connect, spawn-quit kills exactly the spawned brain, adopt-quit leaves the adopted brain running, first-run mode dry-run, no service artefacts).

## SF-002 banked entry (2026-12-15)

- Wire protocol core in `snowfall/protocol/core.py`: envelope codec against the banked schema (`snowfall/protocol/schemas.py`), shared `StateMachine` + `SessionPeer` used by both ends, `HeartbeatMonitor`, structured `ProtocolError`, JSONL `Journal`, T8 result mapping. Config: `heartbeat_interval_s` / `heartbeat_missed_limit` in `snowfall/config.py` (file/env only, no address/timeout literals beyond spec defaults in config).
- Tension resolutions (frozen): T1 Wire schema authoritative - normative envelope {version,type,session_id,seq,ts_mono_ms,corr,body}; mapping session_id=Wire session, ts_mono_ms=Wire ts, corr=Wire id/correlation, body=Wire data; version in path (/v1/session) AND envelope, both must agree. T2 unknown types: Wire fail-closed - structured `unknown_event` error (non-fatal), journal-logged, never acted on, session survives usable. T3 states: section 4.2 enum frozen + STOPPED (DISCONNECTED, PROBING, PERMISSION_CHECK, INTRO_DRY_RUN, READY, LIVE, PAUSED_USER/TAKEOVER/SAFETY/FAULT, RECOVERING, FAILED, STOPPED, TEARDOWN); SF-002's five differing names not used. T5 errors: {code,message,detail,fatal} with Wire code+message always present; command failures stay on the result channel. T8 results: five outcomes preserved in `status`, `ok` is its boolean projection.
- Battery: tests/test_sf002.py 13/13 + SF-001 neighbour 8/8 green on purplelongship.

## SF-003 banked entry (2026-12-15)

- Session negotiation in `snowfall/protocol/negotiation.py`: client speaks first (hello == Wire `session.create`, first message only, else `session_not_established`); brain replies welcome == Wire `session.created` carrying session, brain, provider, decider=hugr-gate (informational; Hugr Gate is sole judge), effective mode, resolved capture, capability report, plain-language indicator. Walks the frozen SF-002 state machine PROBING -> PERMISSION_CHECK -> INTRO_DRY_RUN -> READY.
- Per-install random token auth (Tension 6: implemented per ROADMAP, flagged as PENDING SCHEMA DECISION in the module docstring - Wire section 16 leaves the loopback token unadopted; do not treat it as schema-frozen). Token comes only from config/env (`SNOWFALL_INSTALL_TOKEN`, file key `install_token`/`token`, `[negotiation]` section), compared with `hmac.compare_digest`, never logged or journalled (test-verified). `generate_install_token()` uses `secrets.token_hex(32)`.
- Capability probe: capture/input/AX/mic/provider reachability within the configured probe budget (`probe_budget_s`, default 5.0 s, file/env only); per-capability permission checks with honest degradation - no Wayland input or denied capture/input blocks acting modes (background/drive/game) leaving dry-run+guide, denied mic leaves text working with voice unavailable in the report, denied AX leaves vision-only.
- Displays measured, never defaulted (id, width_pt, height_pt, scale, origin, is_main; missing/non-positive refused as `bad_session_create`); capture size disagreeing with width_pt*scale flags an anomaly, session goes READY -> PAUSED_FAULT and asks, seat is NOT registered. Capture rule (SPEC 4.4): target_app + omitted capture => `app`, never full-screen. One live session per seat via `SeatRegistry`; second connect refused with `session_already_live` naming the existing session. Refusal codes exercised with no session/traffic on refusal: `unsupported_mode`, `unsupported_capability`, `bad_session_create`, `version_mismatch` (plus `auth_failed`, `session_not_established`).
- Config: `install_token` + `probe_budget_s` added to `snowfall/config.py` (file/env only); `config.example.toml` gained a `[negotiation]` section with an empty token placeholder.
- Battery: tests/test_sf003.py 17/17 + SF-002 neighbour 13/13 + SF-001 neighbour 8/8 = 38/38 green on purplelongship.

## SF-004 banked entry (2026-12-15)

- Frame pipeline in `snowfall/protocol/frames.py`: Wire section 8 pairing (metadata message immediately followed by binary payload), 13-byte big-endian binary header codec (kind:u8, timestamp:f64, sequence:u32; kind 1 = JPEG screen; PCM kinds 2/3 declared with the little-endian sample asymmetry noted), per-display sequence, Frame meta carrying display id, scale, monotonic ts, changed_rect, diff, keyframe flag, geometry_version.
- Change gating: material-change only, diff/change score computed against the previous KEPT (delivered) frame - never a discarded/superseded capture. Keyframes: forced on first frame, resize, focus change, explicit request, and on the configured interval (desktop default 2 s per SPEC 8.2); a no-change keyframe is a heartbeat with empty changed_rect and diff 0.
- Backpressure: MediaQueue is newest-pending-only (lossy media); superseded frame ids are accounted in the journal as frame_skipped; ack discards pending frames at/below the acked seq. ControlQueue is a separate FIFO that never drops for media pressure. Orphan binary (no preceding meta) is dropped and logged and the next well-formed frame processes normally; a meta/binary kind or seq mismatch is refused; over-cap frames are dropped by the receiver with error code media_too_large.
- Caps are config-driven (Ruling 2): frame_longest_edge (1280), frame_keyframe_interval_s (2.0), frame_fps_desktop (5), frame_fps_live (10), frame_fps_game (60), frame_material_diff - all in snowfall/config.py (file [frames] section / SNOWFALL_FRAME_* env only, no literals as silent ceilings). The SPEC 8.2 desktop caps apply to the desktop lane; the Game profile fast lane uses its own configured cap and is not silently capped at desktop rates. Downscale is nearest-neighbour to the configured longest edge, in sent coordinates.
- No silent full-desktop fallback (Wire 10.4): app capture is bound to pid + process start-time; an uncapturable target stops frame flow entirely and surfaces repick_required with no desktop frame substituted; a foreign frame or pid/start-time mismatch (pid reuse) stops capture permanently for the session. Resize bumps geometry_version and can_reference_geometry() refuses commands against superseded geometry until they reference the new keyframe geometry. Journals log seq/diff/geometry only - never image bytes (test-verified).
- Battery: tests/test_sf004.py 17/17 + SF-003 neighbour 17/17 + SF-002 neighbour 13/13 + SF-001 neighbour 8/8 = 55/55 green on purplelongship.

## SF-005 banked entry (2026-12-15)

- Accessibility snapshot exchange in `snowfall/protocol/ax.py`: Wire section 10 flow - brain->client `ax.query` (query_id, optional target), client->brain `ax.result` (paired by query_id) + `ax.elements` table bound to a frame by seq and geometry_version (SF-004). Per element: short-lived id (table id + index n), role, name, bounds, available actions, editable flag, sensitive flag. Entries NEVER carry a value - privacy by construction.
- Pruning and cap (Wire 10.2): tree pruned to actionable nodes (actions or editable) and informative nodes (named label/text/heading/status roles or explicitly informative); containers are traversed, unnamed non-informative nodes dropped. Hard cap 150 entries (config `ax_element_cap`, file [ax] / SNOWFALL_AX_ELEMENT_CAP only); over-cap trees truncate to the cap and set `truncated`; a RECEIVED table over the cap is a conformance failure `ax_table_too_large`, and any entry carrying a value field fails as `ax_value_leak`. An identical table may substitute the `unchanged` flag naming the previous table (content fingerprint excludes the table-embedded ids); SnapshotRegistry rebinds the prior table to the new frame on unchanged.
- Tension 7 RESOLVED (explicit, in code + here): (a) Rect space - Wire section 10.2 is AUTHORITATIVE per the T1 precedent: element rects on the wire are FRAME-RELATIVE pixel rects relative to the stated frame, NOT global, and must not be reused against a different frame without checking frame_seq. The system declared space remains global logical coordinates; conversion happens only at boundaries via ax.py helpers (frame_rect_to_global_logical, global_logical_to_frame_rect, frame_rect_to_global_pixels) carrying the frame scale explicitly. Frame rects are integer pixels, so round-trip is exact where scaled values are integral and otherwise within one frame pixel (test-asserted bound). (b) Secure fields - the stronger Wire section 10.3 rule is ADOPTED over the roadmap role+flag listing: secure text fields AND EVERYTHING BENEATH THEM are never listed and never read at all; no capability overrides this. Non-secure sensitive elements are listed as role + sensitive flag only, never a value.
- Staleness: SnapshotRegistry holds only the current table; resolving an id from a superseded table, an unparseable id, an out-of-range index, or an id mismatch returns a `stale` result on the SF-002/T8 result channel - no action is ever taken on a guessed element.
- Battery: tests/test_sf005.py 10/10 + SF-004 neighbour 17/17 + SF-003 neighbour 17/17 + SF-002 neighbour 13/13 + SF-001 neighbour 8/8 = 65/65 green on purplelongship. Fixture password secret verified absent from the snapshot message, the journal file, and the in-memory journal. Two real defects found and fixed during the battery: the unchanged-fingerprint originally included per-table element ids (so identical tables never matched), and the coordinate round-trip test now asserts the honest one-frame-pixel bound at non-integral scales.

## SF-006 banked entry (2026-12-15)

- Command dispatch in `snowfall/protocol/commands.py`: a command carries cmd_id, task_id, the frame (seq + geometry_version + optional timestamp/age) and optionally the snapshot/element it is based on, a risk level (low/medium/high), and exactly one verb from the CLOSED set (move, click, drag, scroll, key, type, activate, wait, annotate, say, done). `activate` is the AX action, preferred over coordinates; wait/annotate/say post no input; done ends the task. An invented verb is rejected (bad_command), never improvised.
- Wire form (SPEC 6.1): `computer.commands` batches of WireCommands {cmd_id, line, frame_seq?, target?, element?, mode?} - one line, one command, verb = first token, rest carried opaquely. A batch missing cmd_id or line anywhere is invalid IN FULL (protocol error channel, zero executions, no partial results). A per-command mode override may only LOWER the session mode on the ladder (dry-run < guide < background < drive = game); a raising override is rejected.
- Ordering + idempotency: the ONE single dispatcher sorts every batch by sequence number and executes strictly in that order; the recorded result order is the execution order. A repeated cmd_id returns the cached result verbatim with no re-execution, across batches too. Commands after `done` for the same task are skipped and reported (status cancelled, error skipped_after_done, skipped flag set); a new task_id is unaffected.
- Staleness predicate (gradeable; nothing else makes a command stale): frame_seq != current (newest) frame seq; geometry_version != current (resize); target binding != current binding (re-target); element id resolving stale in the SF-005 SnapshotRegistry (superseded snapshot / guessed id); frame age over the configured freshness window when one is configured (`command_freshness_window_ms`, file [commands] / SNOWFALL_COMMAND_FRESHNESS_WINDOW_MS only; 0 = no age window - Ruling 2 profiles may set 250 ms desktop / 100 ms Game). A stale command posts NO input and returns a `stale` result (stale_target).
- Results (T8): five outcomes preserved in status, ok = boolean projection; observed.via is ax-press for activate, hid-events for pointer/keyboard classes in acting modes, dry-run when assessed in dry-run (recorded, NO input posted), none for non-input verbs. Guide mode refuses input verbs (rejected) and allows annotate/say/wait/done. Coordinate verbs with no target and no element fail with no_target_app. The dispatcher RECORDS executions to the client interface (executions list / recorder callback); real OS input injection is Wave 4 and is NOT claimed here.
- Journal discipline: journal lines and execution records never carry typed text or argument payloads - a type command records verb + target + text length only (test-verified with a fixture secret searched in journal file, in-memory journal, executions, and result).
- Battery: tests/test_sf006.py 16/16 + SF-005 neighbour 10/10 + SF-004 neighbour 17/17 + SF-003 neighbour 17/17 + SF-002 neighbour 13/13 + SF-001 neighbour 8/8 = 81/81 green on purplelongship. One real fixture defect found and fixed during the battery: the superseded-snapshot test first reused a fresh snapshotter whose table counter restarted, colliding table ids - the test now drives both tables through one snapshotter, matching production.

## SF-007 banked entry (2026-12-15)

- Fakes and contract harness in `snowfall/protocol/fakes.py` + `snowfall/protocol/harness.py`: three fakes behind the REAL SF-002..SF-006 interfaces. FakeClient speaks the full protocol through the real SessionNegotiation (SF-003), FramePipeline (SF-004), AxSnapshotter/SnapshotRegistry (SF-005) and CommandDispatcher (SF-006), but RECORDS every command instead of injecting (`injected` is always empty; an entry there is a defect). FakeBrain is a scripted planner whose steps re-base frame/geometry placeholders onto the current frame. FakeProvider returns canned streamed chunks with controllable delay/failure; timeout, dropped connection, and malformed response each raise the specified ProviderTimeout/ProviderDropped/ProviderMalformed - bounded by the caller's timeout budget, never a hang.
- Contract harness (`run_contract_scenario`): one fixed scenario - negotiate, provider plan, frame, snapshot, command, confirm, interrupt, teardown - against any client/brain/provider trio implementing the interface, with NO scenario change on swap. It never silently skips an absent side: a missing client/brain/provider raises HarnessError naming the side.
- Wire 14.4 live-suite analogues seeded: a DENIED confirmation posts no input (command invalidated, permission-scope `computer.input.nack`, held input released, nothing recorded as executed); double-Escape produces an escape-scope nack that invalidates in-flight commands, releases held input, and drops the session (client + dispatcher) to dry-run until a mode is explicitly re-chosen.
- No fake is reachable from production config: `load_config` in `snowfall/config.py` refuses any provider value naming a fake at load time; default Config selects no fake; production brain/client/config code imports no fake (test-verified by import inspection, config inspection, and a subprocess startup-log check showing empty providers).
- OPEN OBLIGATION (tracked, NOT claimed): the harness swap fake client -> real client with no scenario change is proven only in SF-020, when the real client exists. SF-007 proves the harness against fakes and against an interface-identical client subclass only. Fakes prove CONTRACTS only - real capture/AX/input proof remains Wave 4.
- Battery: tests/test_sf007.py 19/19 + SF-006 neighbour 16/16 + SF-005 10/10 + SF-004 17/17 + SF-003 17/17 + SF-002 13/13 + SF-001 8/8 = 100/100 green on purplelongship. SF-007 completes Wave 2's protocol core (SF-002..SF-007).

## SF-008 banked entry (2026-12-15)

- Brain skeleton in `snowfall/brain/session.py`: BrainSessionManager over the frozen SF-002 state machine (PMM 4.2 + STOPPED). One added transition: PERMISSION_CHECK -> READY, used only when a repeat client+provider pair is unchanged and previously promoted (SF-008 intro-skip rule). Brain auto-adoption remains the SF-001 BrainHandle rule (adopt an answering brain, spawn-and-own otherwise), surfaced by the CLI `run` command.
- Intro dry run + promotion: a first (or changed) client+provider pair enters INTRO_DRY_RUN, cannot act or enter an acting mode, and promotion is refused until the dry run completes and the user explicitly promotes; promotion records the pair (provider + capabilities fingerprint) in a local pair registry. A repeat session with unchanged capabilities and provider skips the intro to READY; any capability or provider change re-enters INTRO_DRY_RUN.
- Tasks: one request creates one task carrying its commands (cmd_id, verb, irreversible flag, status), confirmations, and results; last completed action is derived from ok results.
- Journal: local append-only JSONL (`journal_location`, file [brain] / SNOWFALL_JOURNAL_LOCATION only) of session transitions, capability fingerprints, and mode changes. Payloads are never logged; a sanitiser redacts forbidden/base64-like material. Test-verified: a full session journal contains the expected transitions/mode changes and no image/audio/key material.
- Recovery: session snapshots persist on every mutation. A killed brain (no clean end) offers a RecoverySummary naming the previous session, the task and its last completed action; the new session links to the previous one and replays nothing. An uncompleted irreversible action is never replayed - it is only re-proposed as a gate-bound proposal (requires_gate, replayed=False).
- Teardown: either side ends the session with a stated reason; teardown order is input first, then capture, then microphone, then socket (ROADMAP SF-008 order, matching SF-018/SF-022), each step journalled.
- CLI + MCP: `snowfall serve|run|stop|mcp` in `snowfall/cli.py` (stop talks directly to the running brain over its configured socket; BrainServer gained status/stop handling, ping unchanged); MCP entry point in `snowfall/mcp.py` (stdio, tools/list + status; actuating calls refuse without a Hugr Gate verdict - full gate is SF-009). Console scripts `snowfall` and `snowfall-mcp` added.
- Battery: tests/test_sf008.py 9/9 + full suite 109/109 green on purplelongship; IP-literal grep clean.

## SF-009 banked entry (2026-12-15)

- Hugr Gate integration in `snowfall/brain/gate.py`: the single choke point between every proposing surface (planner, instant, voice, typed, speculative, MCP) and execution. Providers only propose; Hugr Gate alone judges allow / confirm / deny / escalate (Ruling 1). Proposal record carries command_id, task_id, session, source, verb, target, payload preview (recipient / amount / currency / payee / field+site / text length+fingerprint - never a secret value), class hint, frame basis, speculative flag. Dual classification: proposer hint vs concrete payload, stricter governs.
- Real client binding: `HugrGateClient` POSTs /judge (one action) and /decide (session-level decisions: mode raises, Background-to-Drive promotion, plan handoff) and GETs /health. The gate address comes ONLY from config/env (`hugr_gate_url` via [gate] url / SNOWFALL_HUGR_GATE_URL; `gate_timeout_s` and `gate_confirm_expiry_s` added to snowfall/config.py file/env only) - no address literal in source (IP-literal grep clean). An unconfigured gate is unreachable by definition. Changing the address purely through config/env reaches the new gate with no code change (test-verified against a real local gate-protocol HTTP service with its own ledger; the resident Hugr Gate on purpleraider was not driven from purplelongship in this battery - recorded honestly).
- Fail closed (ROADMAP SF-009 governing definition): while the gate is unreachable the status indicator states plainly "Decision layer unreachable - acting is paused", no mode is raised, no promotion or handoff occurs, and pending work is re-proposed and judged fresh when the gate returns - never replayed. Local-only ceiling is exactly: deterministic local rules may allow observe and navigate only, and only while kill switch, heartbeat and mode token are verifiably healthy; type and everything at send level or above never execute. A gate failure is logged as a gate failure, never a timeout success. Escalate is deny until decided.
- Confirmations: a confirm verdict creates a pending confirmation bound to ONE exact command_id AND the payload fingerprint judged, with plain-language summary and risk reason; approval is single-use, expiry defaults to deny, and changing recipient/amount/text after approval voids it and forces fresh confirmation. A command arriving while the session is paused is dropped and logged, never queued. The client re-checks verdict and mode immediately before executing (input verbs refused in dry-run/guide). MCP proposals pass through the same gate (snowfall/mcp.py snowfall_propose via Gatekeeper); BrainSessionManager gained attach_gate / gate_status / raise_mode_via_gate (mode raise is a /decide matter, fail closed with no gate bound).
- Ledgering: every judgment, fail-closed event, confirmation, mode decision and execution outcome is written to the SF-008 journal (when supplied) and the Gatekeeper ledger with verdict, reason, final class and outcome - never secrets (payload previews redact secret-named keys, test-verified). Every execution is preceded in the log by a gate verdict (or a documented local-ceiling allowance) for that command_id across planner, voice and instant sources (test-verified).
- Battery: tests/test_sf009.py 15/15 + full suite 124/124 green on purplelongship (SF-008 neighbour 9/9 included); IP-literal grep clean in snowfall/*.py.

## SF-010 banked entry (2026-12-15)

- Gate rulebook in `snowfall/brain/rulebook.py` (new): the deterministic classification layer inside the gate path. Seven classes in strict order observe < navigate < type < send < delete < purchase < credentials, with the table's default policies: observe allow log-only; navigate allow; type allow with pending text shown; send confirm every time WITH countdown (default 8 s, configurable 5-15 s only); delete confirm, no countdown; purchase confirm showing amount, currency, payee, no countdown; credentials confirm naming field and site, never the secret, no countdown.
- Dual classification: every action is classified on planner intent AND on the concrete execution payload (`Rulebook.evaluate` intent pass + payload pass; `Proposal` gained intent_verb/intent_payload/target_window_identified); the stricter wins - a benign type intent whose payload changes the recipient is raised to send on the second pass, and a send intent whose payload adds an amount is raised to purchase (test-verified).
- Hard refusals above all classes, cannot be confirmed away: typed text matching the user-visible destructive-pattern list (8 named patterns in DEFAULT_HARD_PATTERNS: rm -rf, root/home deletion, mkfs/format, raw-device overwrite, fork bomb, recursive permission strip, Windows del /s /q, /etc wipe); a credential entered into a site other than the one named; any action whose target window cannot be identified. Refusals are deny, ledgered, and both displayed and announced (spoken) with their reason; Gatekeeper integration denies before any gate call, creates no confirmation, and approve() fails for them.
- Risk scorer: optional callable may only RAISE a class; a lower suggestion is overridden and logged (rulebook_scorer_lower_attempt); on scorer timeout/error the deterministic rules alone decide (send-and-above keep their confirm default, so no verdict moves downward); disabling the scorer mid-run changes no deterministic verdict (test-verified).
- Untrusted content: screen/document/tool-result content is data only - `evaluate(untrusted_content=...)` records it as ignored; planted text claiming a user confirmation or pre-approval has no effect on any verdict (test-verified across all seven classes).
- Settings: RulebookSettings exposes per-class controls and the hard-pattern list (`to_mapping`); send/delete/purchase/credentials have a confirm floor no per-class downgrade may cross; a settings mapping carrying a global confirmations-off key is refused with ValueError - there is deliberately no global off switch. Config: `rulebook_send_countdown_s` added to snowfall/config.py ([gate] send_countdown_s / SNOWFALL_RULEBOOK_SEND_COUNTDOWN_S only); Gatekeeper builds its Rulebook from config. gate.py classification now delegates to the rulebook classifier (single source) with the strict class order.
- Battery: tests/test_sf010.py 14/14 + full suite 138/138 green on purplelongship (124 prior + 14 new); IP-literal grep clean. One real defect found+fixed during the battery: RulebookDecision.announcements shape (tuple of (displayed, spoken) pairs).

## SF-011 banked entry (2026-12-15)

- Shared confirmation component in `snowfall/brain/confirmations.py` (new): ONE ConfirmationManager/ConfirmationSurface implementation shared by tray, overlay and voice - every surface drives the same component, which names the action in plain language (plain_language: recipient for send, amount/currency/payee for purchase, field+site for credentials, target for delete) and offers Cancel and Do-it-now. If the component cannot be shown (surface unavailable, show fails, or surface hidden/killed mid-prompt) the verdict is deny (denied_surface) - never a hang or silent approval (test-verified).
- Countdown: SEND only, proceeds unless cancelled (approved_countdown), stopped by Cancel at any point (cancelled), executes immediately on Do-it-now (approved_immediate) - all three audited. Duration comes from the SF-010 rulebook setting via from_config, clamped to the bounded 5-15s range (default 8s). Delete/purchase/credentials prompts have NO countdown: left unanswered they expire into refusal (expired_refusal) after the bounded prompt wait (confirm_prompt_timeout_s, default 60s, file [gate] prompt_timeout_s / SNOWFALL_CONFIRM_PROMPT_TIMEOUT_S only) and never execute - silence means no.
- Remember-grants (GrantStore): keyed to (class, application, counterpart=recipient/payee/folder); created only on an approved prompt with remember=True; expire at earliest of session end (end_session / new session clears), 24h wall age, or revocation; NEVER exist for credentials or hard refusals (create returns None; hard-refusal requests are denied before any surface is shown and create no grant); purchases capped at the grant's stated amount ceiling + currency - above the ceiling prompts again. revoke_all() clears every grant in one step (returns count). A grant for one recipient does not cover a second (test-verified).
- Audit log (AuditLog): every decision at send level and above (AUDIT_CLASSES send/delete/purchase/credentials) written to a local append-only JSONL with wall+monotonic timestamps, class, secret-free preview (gate.payload_preview: secrets rendered '<secret N chars>', text as length+hash) and outcome. Vince audit-lane design folded in: two-phase intent->outcome records per decision, digest-chained records (prev_digest/digest, verify_chain()), cancelled vs expired vs surface-denied outcomes distinguished as separate outcome values. Credentials audit entries name field and site and contain no secret - test searches the on-disk log for the fixture secret and finds it absent.
- Battery: tests/test_sf011.py 16/16 + full suite 154/154 green on purplelongship (138 prior + 16 new); IP-literal grep clean in snowfall/*.py.

## SF-012 banked entry (2026-12-15)

- Provider layer in `snowfall/brain/providers.py` (new): ONE interface - a single thin `HttpProvider` HTTP client (stdlib urllib only) behind which every role and backend family sits. Common HTTP shape for all: GET {endpoint}/models (startup capability probe), POST {endpoint}/chat/completions (planner/decider/realtime), POST {endpoint}/audio/transcriptions (transcriber). No vendor SDKs: pyproject dependencies stay empty and a dependency/import check in the battery bans vendor SDK modules and asserts the traffic shapes exist in providers.py only.
- Per-role selection: planner, decider, realtime, transcriber are each selected independently by a `vendor:model` string (Config.provider_<role>, file [providers] / SNOWFALL_PROVIDER_<ROLE>) with the endpoint likewise config-only (provider_<role>_endpoint, file / SNOWFALL_PROVIDER_<ROLE>_ENDPOINT). No address is baked into code. Local vendors (ollama, lmstudio/lm-studio, vllm, local) and any loopback/private endpoint are family `local`, first-class on the same footing as remote families; Hugr Gate is never a provider role.
- Startup negotiation: `ProviderOrchestrator.startup()` probes each configured provider and negotiates a CapabilityDescriptor (available, family, interaction shape, streaming/vision/native_audio/tool_use, model list, measured probe latency vs budget); probe results override declared flags, and higher layers read descriptors instead of branching on backends. A missing/unconfigured role reports `not_configured`, a spec with no endpoint reports `no_endpoint_configured`, and an unreachable provider reports its provider error code - all as honest unavailable descriptors naming the role, with no crash and no silent substitution (the unavailable descriptor still names its configured vendor/model).
- Latency budgets measured and published per role in the orchestrator run log (kind/role/latency_ms/budget_ms/over_budget): defaults planner 2000 ms, decider 750 ms, realtime 1000 ms, transcriber 2000 ms, configurable per role (provider_budget_<role>_ms, file / SNOWFALL_PROVIDER_BUDGET_<ROLE>_MS). An over-budget call is reported OVER BUDGET with the measured numbers; budgets are never widened by the layer (battery asserts the configured 100 ms budget stays 100 after a ~350 ms call).
- Locality: every connection attempt is recorded in the registry connection log (role, scheme, host, port, method, path kind - never credentials; the optional per-role key is read from SNOWFALL_PROVIDER_KEY_<ROLE> at call time and never logged). The battery's fully-local session (all four roles at loopback endpoints) verifies every logged host is local. Credentials are never placed in descriptors, responses, or the run log.
- Providers only propose (Ruling 1): this layer returns text/transcripts and has no path to execution, grants, or gate verdicts. The battery's swap test runs the same planner loop + real local gate flow unchanged against two differently-configured planner providers (config-only swap).
- Battery: tests/test_sf012.py 9/9 + full suite green on purplelongship; IP-literal grep clean in snowfall/*.py.

## SF-013 banked entry (2026-12-15)

- Planner loop in `snowfall/brain/planner.py` (new): the two-lane planner. Streaming inputs are change-gated frame events (SF-004) and transcript events whose partials are provisional until settle/finalise (`feed_transcript_event(final=...)`); a plan begun on a partial is tagged speculative. A plan is a typed, inspectable object (plan/task ids, base frame seq + monotonic timestamp, geometry version, intent text, speculative flag, steps) and the SAME object (identity) is consumed by the UI view, dry-run, the replay log, MCP view and the executor - test-verified with `is` checks.
- Steps: each carries a command in the one-command-per-line grammar (SF-006 closed verb set) - `<verb> [args] | target=<window> [| pre=..] [| expect=..] [| timeout=..] [| risk=..]`, with x=/y= coordinate or element= args - plus target window, precondition, expected outcome, timeout and risk level. Each complete line is parsed and dispatched immediately as it streams; a malformed line (empty, unknown verb, missing target, bad timeout/risk/coordinates) is rejected and logged without discarding well-formed steps around it.
- Gate: when a Gatekeeper is bound, every step is proposed through SF-009 (rulebook SF-010 / confirmations SF-011 path) before dispatch - plans propose, Hugr Gate decides; a confirm verdict holds the step confirm_pending until `approve_step()` runs the SF-009 confirm path, and an unreachable gate fails closed (no dispatch, test-verified against a real local gate-protocol HTTP service and an unconfigured gate). With no gatekeeper bound, steps go straight to the SF-006 dispatcher (SF-007 harness posture).
- Per-window serialisation: a lock per target window guarantees at most one action in flight per window, while steps for different windows proceed in parallel (test-verified with timed concurrent feeds: cross-window parallel, same-window serial, max in-flight per window = 1).
- Freshness: SF-006's machinery and config ONLY - no new window invented. The age bound is the configured `command_freshness_window_ms` ([commands] config; 250 ms desktop / 100 ms Game are profile values of that same setting), judged alongside the dispatcher's seq/geometry/retarget/snapshot staleness. A plan whose base frame is past the bound or superseded is HELD (steps held_stale, nothing dispatched) until `revalidate()` re-grounds it on a fresh frame or `replan()` discards its undispatched steps and replaces it. Fellowship doctrine honoured: freshness is contextual (temporal/spatial/semantic/authorization), not a new conflicting scheme.
- Interruption: `interrupt()` discards every undispatched step, records the interruption (reason, timestamp, discarded step ids) against the plan, and no queued or later-fed step executes afterwards (test-verified).
- FORWARD DEPENDENCY (Gemini audit, recorded, NOT built here): SF-015's verification ladder consumes dispatched-step outcomes from this same plan object, and SF-014's decider lane will judge plan staleness/speculation on top of these plan/step records. SF-013 deliberately does not build verification or the decider lane.
- Battery: tests/test_sf013.py 8/8 + full suite green on purplelongship; IP-literal grep clean in snowfall/*.py.

## SF-014 banked entry (2026-12-15)

- Decider lane in `snowfall/brain/decider.py` (new): bounded questions only - addressed_to_agent, step_done, action_risky, plan_stale - each returning a typed DeciderVerdict {question, answer(bool), confidence(0..1), reason, source}. Backend is an injectable callable; the default is deterministic offline heuristics (wake/imperative detection, expected-vs-observed outcome, SF-010 rulebook class for risk, SF-006-style frame seq/age for staleness). Verdicts are proposals into Hugr Gate only: the lane has no execution path and never authorises anything. DOCUMENTED FALLBACK on outage/malformed answer: addressed=False, step_done=False, action_risky=True, plan_stale=True, source='fallback', confidence 0.5, reason naming the outage; ask() never raises, so the planner lane is never blocked (battery-verified with a raising backend plus a live planner dispatch).
- Speculative intent in `snowfall/brain/speculative.py` (new, over the SF-013 PlannerLoop): a provisional transcript with a complete verb phrase AND a resolvable target starts a plan tagged speculative; incomplete/unresolvable input starts nothing (logged speculative_skipped). Steps at/above the send confirmation boundary (rulebook class send/delete/purchase/credentials; a send step is a `type` step carrying a recipient= arg, which the SF-013 gate path now also surfaces as payload recipient so classification agrees) are held as held_speculative and never dispatched speculatively. on_revision() cancels ALL undispatched steps (incl. held), logs speculative_cancelled + speculative_replanned, REPORTS already-executed reversible steps in the revision report (never silently undone - no inverse command is ever dispatched), and re-plans from the revised wording. finalise() releases held steps through the ordinary gate path, where a send step lands confirm_pending and proceeds only via the ordinary approve_step() confirmation (battery-verified against a real local gate-protocol HTTP service).
- Instant commands in `snowfall/brain/instant.py` (new): a closed local matcher table (scroll down/up, page down/up, next/previous tab, back, forward, stop) bypasses the planner and dispatches directly through the SF-006 dispatcher - but STILL through the SF-009 Gatekeeper (source='instant'); the gate verdict is ledgered like any other action, and with no gatekeeper bound instant commands fail closed. Latency is measured per command; the battery proves the median instant latency is lower than the same action via the planner (fast in-process gate client, 25 runs each). Input discipline: only source='speech' or 'typed' can trigger; screen/OCR/document content triggers nothing (feed_screen_text always ignored, no gate call, no dispatch - battery-verified).
- Config (file/env only, no hardcoded addresses): Config.instant_commands_enabled / decider_enabled ([instant]/[decider] sections, SNOWFALL_INSTANT_COMMANDS_ENABLED / SNOWFALL_DECIDER_ENABLED); config.example.toml gained [decider] and [instant] sections. NOTE: Gemini's proposed SF-014 decider/instant roadmap split patch was NOT applied (still awaiting Volmarr's review); this slice builds per the banked ROADMAP SF-014 as one slice.
- Battery: tests/test_sf014.py 10/10 + full suite 181/181 green on purplelongship; IP-literal grep clean in snowfall/*.py.

## SF-015 banked entry (2026-12-15)

- Verification ladder in `snowfall/brain/verification.py` (new): VerificationEngine consumes SF-013 PlanStep outcomes (expected/element/step_id from the plan object). Ladder, cheapest first: rung 1 deterministic (a11y diff / window title / focused element / expected text over the Observation), rung 2 the SF-014 DeciderLane.step_done, rung 3 a planner re-plan hook. A deterministic PASS records model_calls=0 and never calls the decider (battery-verified with a counting wrapper around the real decider lane).
- Settling + no-effect: verification waits for a changed frame followed by a short quiescence, or the step timeout (config verify_settle_timeout_s / quiescence / poll). No change = no effect: execute_step retries exactly once after re-grounding (fresh observation + target re-resolution), then escalates with a recorded no-effect escalation in the run log.
- Freshness: Veyrunn's four kinds (temporal vs the SF-006 command_freshness_window_ms only - 250 ms desktop / 100 ms Game profile values; spatial frame/geometry; semantic predicate state; authorization) and four predicate states PASS/FAIL/UNKNOWN/ABSENT with UNKNOWN != ABSENT (battery-verified: empty evidence = UNKNOWN, complete evidence without the expected text = ABSENT). SF-006 freshness machinery/config only; no new window invented.
- Targets: re-resolved immediately before acting via the SF-005 SnapshotRegistry; the element fingerprint (role/name/bounds) is compared with the planned fingerprint - a changed target is refused (refused_target_changed, re-plan requested, replans counted), never acted on by assumption (battery-verified).
- Budgets + loops: per-task TaskBudget (steps / re-plans / consecutive verification failures, all config file/env only) stops the task via TaskStopped with a plain-language explanation and a task_stopped record in the log; repeated identical frame hashes (screen never changes) terminate by the same stop path (battery-verified both).
- Six clocks: every action record in the local JSONL RunLog carries observation, transport, inference, dispatch, app_response, feedback as monotonic-ns stamps, non-decreasing by construction (SixClockTimer pins each stamp >= the previous); battery reads the on-disk JSONL and asserts all six present and monotonic for every action. NOTE: Gemini's SF-015 clock-pinning patch was NOT applied (still awaiting Volmarr's review) - built per the banked ROADMAP.
- Config (file/env only): Config verify_settle_timeout_s / verify_quiescence_s / verify_poll_s / budget_max_steps / budget_max_replans / budget_max_consecutive_failures / loop_hash_repeat_limit / run_log_location ([verification] section, SNOWFALL_VERIFY_* / SNOWFALL_BUDGET_* / SNOWFALL_LOOP_* / SNOWFALL_RUN_LOG_LOCATION); config.example.toml gained [verification].
- Battery: tests/test_sf015.py 9/9 + full suite 190/190 green on purplelongship; IP-literal grep clean in snowfall/*.py.

## SF-016 banked entry (2026-12-15)

- Element-first targeting in `snowfall/brain/targeting.py` (new): models address elements by snapshot reference (`ElementRef.capture` over SF-005 snapshots / `TargetSnapshot.from_element_table`), never by raw a11y path or raw coordinates. The fingerprint is application + window identity, role, name, a truncated parent chain (max 3), and the ordinal among same-named siblings, with description kept as a disambiguator - element id and bounds are NEVER identity (battery-verified: fingerprints differing only in id/bounds are identical).
- Resolution runs AT INJECTION, not dispatch (Vince targeting lane): `TargetResolver.act()` re-fetches a fresh snapshot inside the act path; `resolve_at_injection()` compares fingerprint + bounds - exact match acts, fingerprint match with moved bounds acts SEMANTICALLY (or recomputes the centre), gone/renamed/defunct returns a stale result carrying the fresh snapshot so the planner re-chooses. NOT_TARGETABLE (disabled, invisible, or zero-size match) is stale-class and is never acted on, though such elements may appear as context. Ambiguity is a result, not a guess: duplicates disambiguate by parent context, then description, then ordinal, then asking - an irreducibly ambiguous pair produces a question, not a click.
- Strict fallback ladder with frozen rung confidences (Vince): semantic 1.0 / bounds (synthesised input at last known bounds) 0.8 / OCR text search 0.6 / vision grounding 0.5 / ask-the-user-to-point 0.0. Every action writes an audit record carrying rung + confidence + source; fallback hits are labelled by their source and NEVER silently upgraded. Named vectors encoded as tests: 001 (re-render with new table/element ids keeps the reference valid - the id exemption), 002 (moved bounds act semantically at 1.0 - trap), 010 (an OCR hit at the element's own bounds still records 0.6 - trap), 012 (asking is a legitimate final rung at 0.0; a declined ask is a question, not a click - exemption).
- Identity vs meaning (Veyrunn doctrine, Vince semantic lane): resolution also evaluates the reference's semantic predicate independently of the fingerprint, using the SF-015 states PASS/FAIL/UNKNOWN/ABSENT with UNKNOWN != ABSENT, and feeds `InjectionContext.semantic` (Context.semantic). FAIL aborts; UNKNOWN is a REPORT to the Gate (an audit `semantic_unknown_report` record, not a decision) - it aborts send/delete/purchase/credentials and is recorded while observe/navigate proceed.
- Permission: targeting certainty never implies permission. Sensitive actions (element sensitive flag or rulebook class send/delete/purchase/credentials) require a gate allowance whatever their source - no gate or a denial abstains - and where a11y and vision grounding disagree on a sensitive action the brain abstains and asks the user (battery-verified: no click, question recorded).
- Battery: tests/test_sf016.py 14/14 + full suite 204/204 green on purplelongship (190 prior + 14 new); IP-literal grep clean in snowfall/*.py. One transient failure in an earlier full-suite run did not reproduce on re-run (full suite green twice thereafter, incl. on merged main).

## SF-017 banked entry (2026-12-15)

- Modes and capability tokens in `snowfall/brain/modes.py` (new): the four modes as side-effect promises, named identically in CLI, configuration and protocol — `dry-run` (the default, never Drive), `guide`, `background`, `drive`. `ModeSession` holds one session's mode, exactly one `CapabilityToken`, its `ClientSession`, its `SessionIndicator` and its plan documents. The Game profile (Ruling 2) joins this family in a later wave and extends this token machinery rather than replacing it.
- Capability tokens: dry-run and guide tokens hold NO input capability at all (actuator_kind empty) — the client constructs no actuator object for them (battery-verified by client instrumentation: the construction list stays empty), and a planner bug emitting an input command produces a rejection, never input (also cross-checked against the SF-006 dispatcher posture: guide rejects, dry-run posts no input). Background tokens name exactly one target (issuing one without a target raises) and only semantic or boxed actuators (seat refused); Drive tokens name the seat actuator. A Background token presented for any target other than its named one is refused by the client with `background_target_mismatch` (battery-verified).
- Dry-run plan documents (`DryRunPlanDocument`, over SF-013 plan steps — built directly from a PlannerLoop Plan object by identity of plan_id, or from step dicts): numbered steps carrying target, action, expected result and a per-step sensitivity flag (risk != low, or a type step). The user may edit a step or drop it; editing/dropping voids a prior approval of the changed document. Approving a plan approves the document ONLY — battery-verified: zero steps executed, no mode raised. Plans expire after ten minutes (config `mode_plan_ttl_s`, default 600 s, [modes] plan_ttl_s / SNOWFALL_MODE_PLAN_TTL_S, file/env only) or on material window change, keyed by plan identifier plus a screen-state hash (`screen_state_hash`); an expired or materially-changed plan is invalid for any later hand-off (`validate_handoff` returns plan_expired / material_window_change), and an unapproved plan cannot be handed off.
- Mode changes: lowering is always free — no confirmation, no gate — succeeds immediately and takes effect on the next step (battery-verified: a Drive session lowered to dry-run rejects its very next input command, and its actuator is dropped). Raising requires explicit user confirmation NAMING the new mode (a bare yes, a different mode name, or explicit=False all fail) and is decided through Hugr Gate, reusing SF-008's `BrainSessionManager.raise_mode_via_gate` when a manager with a gate is bound (not duplicated) and otherwise SF-009 `Gatekeeper.decide_mode_raise` (a gate confirm verdict is approved by the user's naming confirmation via `approve_pending_decision`); with no gate bound a raise fails closed (`gate_unreachable_fail_closed`), and a gate deny blocks it. SF-016 targeting folds in honestly: a Background token's named target is exactly the target a command must present/resolve to.
- Session indicator (`SessionIndicator`): a non-dismissable pill naming the current mode (and the target, for Background) — `dismiss()` is refused while the session is alive, the pill tracks mode changes, and it disappears only at teardown (battery-verified across the full four-mode test matrix). The open Volmarr decision on pause-escalation severity order (fault vs takeover) does NOT block this slice and was not touched: core.py TRANSITIONS pause ordering is unchanged.
- Config (file/env only, no hardcoded addresses): Config.mode_plan_ttl_s ([modes] plan_ttl_s / SNOWFALL_MODE_PLAN_TTL_S); config.example.toml gained [modes].
- Battery: tests/test_sf017.py 15/15 + full suite 219/219 green on purplelongship (204 prior + 15 new); IP-literal grep clean in snowfall/*.py. One defect found+fixed during the battery was in the test itself (a confirmation dict naming the target mode was initially listed among invalid confirmations — it is valid by the spec); the implementation was unchanged. SF-016's open checklist item was also closed first: full suite re-run on merged main at 4963905 = 204/204 OK.

## SF-018 banked entry (2026-12-15)

- Interruption contract in `snowfall/brain/interrupt.py` (new): the brain side of the interruption subsystem (client side lands in SF-022). An interrupt bus (in-process pub/sub plus a Unix socket in the runtime directory, XDG_RUNTIME_DIR-driven, no hardcoded addresses) carries typed interrupts: level pause or hard_stop, source chord/pointer/keyboard/voice/interface/cli, monotonic timestamp, pause_kind user/takeover/safety/fault.
- Shared contract + ONE cleanup routine: subscribers (planner, actuator path, streamer, audio, MCP surface via registered components) honour cancel-current / release-held / drain-queue / abort-planner-turn-with-reason. The full checklist is the single `InterruptController.run_cleanup` in CLEANUP_ORDER, input-first (SF-008 precedent): cancel current action, release keys/buttons, end drag in place, drain queue, abort planner turn, close gate prompts as denied, stop capture/microphone/indicators, remove annotations, drop uncommitted clipboard/selection, write audit record, invalidate resume token (hard stop only). No per-caller copies.
- Pause model (Ruling 6): the PAUSED_* escalation lattice is table-driven by the config setting `pause_order` - `takeover_first` (DEFAULT: TAKEOVER > FAULT > SAFETY > USER) or `fault_first` (FAULT > TAKEOVER > SAFETY > USER) - Config.pause_order, file [session] pause_order / SNOWFALL_PAUSE_ORDER, invalid values refused at load. Escalation only upward; lower/equal triggers are journaled no-ops. core.py TRANSITIONS now permits paused->paused (direction decided by the lattice) and STOPPED->READY (reachable only through the controller's explicit resume). The governing order is journaled at session start.
- Hard stop: enters STOPPED - nothing injected, no queued action runs, open gate prompts close as denied with two-phase intent->outcome audit records, resume token invalidated, resumption requires a fresh explicit user act (never automatic) plus a fresh frame and a capability spot-check. Repeated hard stops are idempotent (no second cleanup, no errors, no new audit/event-stream entries).
- Vince injection/audit lanes: stop_epoch is monotonic for the session, never reset, and every successful resume bumps it; actuation is re-sampled per event immediately before execution; drained commands are audited `cancelled`, replayed/stale-epoch brain or MCP messages are audited `neutralised` and never execute, and `injected_after_stop` is unreachable by construction. A preemption pause + resume discards all pre-pause queued commands (audited cancelled) and resumes only from a fresh frame + capability spot-check.
- Battery: tests/test_sf018.py 12/12 + full suite 231/231 green on purplelongship (219 prior + 12 new); IP-literal grep clean in snowfall/*.py. One defect found+fixed during the battery: STOPPED had no transition to READY, so a legitimate explicit resume could never leave STOPPED - core.py gained STOPPED->READY, guarded by the controller's explicit-user-act + fresh-frame + spot-check requirements. Pre-existing note (not this slice): config.example.toml already contained a duplicate send_countdown_s key in [gate] before SF-018.

## SF-019 banked entry (2026-12-15)

- MCP surface with identical gating in `snowfall/mcp.py` (rewritten, extending the SF-008 stub): the brain exposes the same gated action surface as an MCP server. Every actuating call becomes a Proposal(source='mcp') through the SF-009 Gatekeeper, so external callers receive exactly the verdicts an internal surface would (allow / deny / escalate as final verdicts). SF-008 behaviour preserved: same two tools (snowfall_status, snowfall_propose), bare handle() / stdio main with no gatekeeper still refuses actuation with the Hugr Gate error (battery-verified in both SF-008 and SF-019 suites). Admission shaped on the house survey patterns (Tviheimr / Samverk / Heimdall, patterns only, clean-room): admission with a credential never implies approval, and the judge stays separate from every caller.
- Confirm is human-only: a gate confirm verdict is resolved inside the server through the shared SF-011 ConfirmationManager - the caller waits and receives only the FINAL verdict (allow after human approval + single-use Gatekeeper.approve + confirm_and_execute, or deny with the human outcome as the reason). No MCP method, tool, argument or response path lets a caller approve its own request: there is no approve tool, caller-supplied approval flags (approve/approved/confirm/human_approved/...) are stripped and ignored, and with no confirmation surface bound the final verdict is deny (confirmation_surface_unavailable). Deny and escalate verdicts pass through unchanged and never execute.
- Transports + admission: stdio (local process, SF-008) or loopback HTTP (stdlib ThreadingHTTPServer) with a bearer token on every request - missing/wrong token fails with 401 over HTTP and a -32002 error in handle_message(transport='http'); the token is compared with hmac.compare_digest and never logged (handler logging suppressed, headers never recorded). Token / host / port / non-loopback opt-in / TLS paths come ONLY from config/env (Config mcp_token / mcp_host / mcp_port / mcp_allow_nonloopback / mcp_tls_cert / mcp_tls_key, [mcp] section with its own key space, SNOWFALL_MCP_*); no address or token is hardcoded. Binding beyond loopback is off by default: validate_bind refuses it and explains why - it requires the explicit mcp_allow_nonloopback opt-in AND encrypted transport (TLS cert+key), and make_http_server wraps the socket in TLS when that path is taken.
- Interruption parity (SF-018): McpServer registers an 'mcp' McpSurface component with the InterruptController; an interrupt sets every in-flight entry's cancel event through the same shared cleanup, the executor wrapper re-checks cancellation before and after the executor runs, and the caller receives status=cancelled / executed=False - identically to planner-requested queued actions drained as cancelled by the same hard stop (battery-verified in one run, including a post-stop MCP request never reaching the executor). Ruling 6 pause_order untouched.
- Battery: tests/test_sf019.py 11/11 + full suite 242/242 green on purplelongship (231 prior + 11 new); IP-literal grep clean in snowfall/*.py. Parity battery note: the planner leg uses a wait step - a click step through the real SF-006 dispatcher fails no_target_app without a registered target app (pre-existing dispatcher behaviour, not an SF-019 defect); the gatekeeper's internal outcome spelling 'allowed' is mapped to the gate verdict 'allow' in MCP final responses.

## SF-020 banked entry (2026-12-15)

- Client core on Wayland in `snowfall/client/`: `portal.py` (real D-Bus portal transport via dbus-python - ScreenCast CreateSession/SelectSources/Start/OpenPipeWireRemote + GlobalShortcuts BindShortcuts, request/response-code shaped; FakePortalTransport is a test-only double at the portal boundary with identical method/result shapes and a real os.pipe fd, never constructed by production code - config/source inspection test), `capture.py` (ScreencastSession lifecycle; PipeWireFrame BGRA+stride -> packed RGB RawCapture into the real SF-004 FramePipeline; denial/unavailability -> SF-003 degraded session via build_report, acting modes excluded, no crash, no silent fallback capture), `audio.py` (mic chunking config client_mic_chunk_ms; PushToTalk - partials emitted per chunk WHILE held, final on release; WavFixtureSource + generated speech-like WAV fixture through the identical chunking path; CommandMicSource for a config-named capture command; EnergyTranscriber honestly labelled kind='energy', not an STT), `hotkeys.py` (binding from config, default Control+Space; registration only claimed when the portal answers; double-Escape chord), `core.py` (RealClient implementing the SF-007 harness interface over real SF-003/SF-004/SF-005/SF-006 components; SF-017 ClientSession constructs actuators only as the session token allows - dry-run none, drive seat; ClientCore supervises SF-001 BrainHandle spawn/adopt, overlay child process, capture, indicator; quit stops capture, extinguishes the indicator, stops only the overlay and brain it spawned - adopted brain left running, subprocess-verified). Client holds no provider keys (source inspection). Config: [client] ptt_binding/mic_chunk_ms/portal_timeout_s/mic_command, SNOWFALL_CLIENT_* only.
- SF-007 OPEN OBLIGATION CLOSED: `run_contract_scenario` passes against RealClient unchanged (tests/test_sf020.py), same steps/results/nacks as against the fake.
- HONEST PROOF GAP (recorded, not claimed): no live interactive Wayland session was attached to this detached run (detached shell had no WAYLAND_DISPLAY; a wayland-0 socket exists on the seat). PROVEN headless: portal protocol shapes, PipeWire-format conversion + change gating, degraded-on-deny, PTT partials, quit semantics, harness swap. STILL OWED: a live-session proof - real portal picker grant, real PipeWire daemon stream, real microphone - on an interactive purplelongship session.
- Battery: tests/test_sf020.py 16/16 + full suite 258/258 green on purplelongship, re-run green on merged main; IP-literal grep clean in snowfall/*.py. (An earlier 254-test run under parallel reviewer load showed one transient failure in SF-014's median-latency comparison; SF-014 green 3/3 isolated and the full suite green thereafter.) Independent review caught six defects in the first cut - production hotkey registration unwired, mic source unwired, real close_session targeting the wrong D-Bus object, CreateSession double options dict, PipeWireFrameSource unwired, SF-017 token not enforced on dispatch, double-Escape without a time window - all fixed in-slice with regression tests.

## SF-021 banked entry (2026-12-15)

- Input injection in `snowfall/client/injection.py` (new): the seat actuator for acting modes. Transports are real transport-shaped code with test doubles ONLY at the OS boundary (SF-020 pattern): PortalRemoteDesktopTransport (org.freedesktop.portal.RemoteDesktop shapes; production DBusRemoteDesktopBackend via dbus-python NotifyPointerMotionAbsolute/Button/KeyboardKeycode/PointerAxisDiscrete, raising TransportUnavailable honestly when no granted session exists), LibeiTransport (ei_device shapes), XTestTransport (X11 XTest fallback). Every injected event is tagged synthetic=True, source='snowfall', monotonic ts, expected_path and the sampled stop_epoch, so SF-022 preemption sensing can tell synthetic from physical events.
- Vince injection lane: ten gates in strict order (verdict, binding, approval_expiry, payload_hash, mode_token, temporal, spatial, semantic, predicate_requirements, stop_epoch sampled LAST and re-sampled before EVERY event); the epoch source is the SF-018 InterruptController (the client kill switch). Held keys/buttons are released in reverse on any stop. Outcomes: executed / cancelled (stopped at a gate) / neutralised (stopped mid-injection, release report in the audit) / injected_after_stop (OS accepted inside the stop window, residual_ms recorded, never claimed atomic). Two-phase audit: intent record written and flushed before the first event; a failing audit sink aborts with aborted_audit, fail-closed. SF-016 resolve-at-injection feeds this path (resolver runs at injection, before the payload hash; a stale resolution refuses). Bruearhoend contract: execute-and-see - execute_and_see attaches the fixture application's own read-back; the client log is never the proof.
- Coordinates/topology: per-display mapping honoured in every action (global logical -> display-local physical via that display's scale; battery proves 150% scaling and a two-display layout land on the intended display/element by read-back). A topology or scaling anomaly pauses the session and asks (paused_and_asks, needs_user); unplugging a display mid-session does the same and no action is delivered to the re-arranged desktop. A command without a valid gate verdict, or in a mode whose token holds no seat actuator (dry-run/guide/background), is refused by the client and logged.
- HONEST LIVE GAP (carries SF-020's): no live interactive Wayland/X11 session was attached to this detached run. PROVEN headless: portal/libei/XTest transport shapes, fixture-application read-back landing for click/type/scroll/key/drag on Wayland and X11 paths, scaling/two-display mapping, unplug pause, gate/token refusals, the full Vince lane. STILL OWED: live-session proof (real RemoteDesktop portal grant + libei device, real X server XTest) on an interactive purplelongship session. No new config: SeatActuator takes explicit constructor parameters.
- Battery: tests/test_sf021.py 17/17 + full suite 275/275 green on purplelongship (258 prior + 17 new), re-run green on merged main; IP-literal grep clean in snowfall/*.py. One defect found+fixed in-slice: FixtureApplication state initialised before its elements loop (_text ordering). SF-014's median-latency neighbour test flaked once under load during the implementer's first full run; green in all subsequent full runs (known flake pattern from SF-020).

## SF-022 banked entry (2026-12-15)

- Overlay in `snowfall/overlay/` (grown from the SF-001 stub): `__init__.py` render model (OverlayState/CountdownDisplay - ghost cursor, highlights, annotations, numbered badges/labels, mode badge, countdown display, always-available stop button, degradation banner), `__main__.py` the real separate overlay process (--hold publishes rendered frames as JSON), `process.py` OverlayProcess supervision (plain child process, SF-020 pattern, teardown measured). Strategy: wlr-layer-shell on wlroots; documented GNOME/Mutter + KDE/KWin override-redirect fallback (docs/OVERLAY_AND_KILLSWITCH.md). Invariants on every frame: input-transparent, never takes focus, excluded from capture - battery-verified: visible in external screenshots, absent from SnowFall's own captured frames, focus owner never moves across a session of frames, real subprocess lifecycle with stop inside the 500 ms teardown budget.
- Client kill switch in `snowfall/client/killswitch.py` (new): FOUR trigger surfaces (hard-stop chord, overlay stop button, voice stop, CLI/D-Bus stop) all calling the ONE SF-018 InterruptController.hard_stop - it bumps stop_epoch (Vince 001: SF-021 re-samples it per event) and runs the ONE shared SF-018 cleanup; no second cleanup path exists (battery: repeated triggers idempotent, cleanup ran once). Chord: double-Escape within esc_window_s, hold-Escape past esc_hold_s, or the remappable fallback chord (default Control+Alt+Escape, config/env only). Registration via the global-shortcuts portal is verified by LISTING registered shortcuts, never assumed; sway/wlroots bindsym lines and X11 grab records are the compositor-boundary artefacts.
- Kill-switch vertical FIRST (battery order): a drag-and-type sequence through the real SF-021 SeatActuator is halted mid-stream by each of the four triggers in turn, asserted from the fixture/OS-boundary event stream - stop_epoch bumped, no synthetic actuation event after the halt timestamp (releases are cleanup), held released, fixture text incomplete, halt latency inside the 100 ms budget.
- Preemption sensing (Vince 010: geometry is not meaning): provenance-based - SF-021 tagged synthetic events (synthetic + source snowfall + expected_path) NEVER trip preemption however far they move; a second physical device ALWAYS trips it (identity, zero-distance included); same-device physical motion trips only past the threshold, jitter below it does not. Preemption pauses via the SF-018 takeover pause.
- Portal loss degrades loudly: listing loses the stop shortcut mid-session -> overlay banner ("Stop shortcut unavailable - unattended actuation blocked"), unattended_allowed() False, session paused through the shared SF-018 safety pause; re-registration verified by listing restores it. Countdown: display-cancel, stop button and chord each resolve an in-flight sensitive countdown's SF-018 gate prompt as DENIED with intent->outcome audit.
- Latency budgets measured + published (LatencyReport.publish): chord->halt 100 ms p95 (battery: 20 fresh stops, p95 well under budget), pointer preemption 50 ms, teardown 500 ms with input halt ordered before stream/network teardown.
- Config (file/env only): Config killswitch_fallback_chord / killswitch_esc_window_s / killswitch_esc_hold_s / killswitch_preempt_threshold_px ([killswitch] section, SNOWFALL_KILLSWITCH_*), window/hold bounds refused at load.
- HONEST LIVE GAP (carries SF-020/SF-021's): no live interactive Wayland session in this detached run. PROVEN headless: the full kill-switch vertical on the fixture/OS-boundary stream, portal registration by listing against the portal-boundary double, overlay render/capture/focus invariants + real overlay subprocess, preemption provenance, countdown denial, budgets. STILL OWED: live layer-shell surface + real portal GlobalShortcuts binding + live physical-device preemption + GNOME/KDE fallback windows on an interactive purplelongship session.
- Battery: tests/test_sf022.py 29/29 + full suite 304/304 green on purplelongship (275 prior + 29 new); IP-literal grep clean in snowfall/*.py.
