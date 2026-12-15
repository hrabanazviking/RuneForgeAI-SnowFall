# SnowFall — README Extension Draft

> **Status of this file:** This is a hand-edit plan for the existing README stub,
> not a replacement for it. Apply it by hand, section by section, extending what
> is already there. Do not overwrite the stub, do not delete any existing line
> without Volmarr's word, and do not publish this draft as the README until the
> open decisions in §10 are settled.
>
> **Clean-room note:** SnowFall is an original, Linux-only implementation
> written from studied behaviour and documented interfaces. No code and no
> extended text has been copied from any studied system. Where a behaviour from
> a studied system is used as an acceptance test, the README should say so in
> plain language and name no copied material.

---

## 1. How to apply this draft (hand-edit plan)

1. Keep the existing stub's title, badges, and any contributor text exactly
   as they are. Insert new sections in the order given in §2.
2. Add one section at a time, in its own commit, so each addition can be
   reviewed and reverted on its own.
3. Where this draft offers two wordings, pick the shorter one that still
   carries every MUST-level fact. Do not merge sections together to save
   space — a missing section is a missing promise to the reader.
4. Fill the placeholders marked `OPEN DECISION` only after Volmarr rules.
   Until then, leave the placeholder visible in the README so a reader can
   see the choice is still open rather than silently decided.
5. After each hand edit, re-read the README from disk and check it against
   §2–§9 of this draft before moving to the next section.

## 2. Proposed README section order

1. What SnowFall is (one paragraph, §3)
2. Demo (§4)
3. How it works — three processes (§5)
4. The four modes and the Game profile (§6)
5. Install (§7)
6. Quick start / first run (§7.4)
7. Configuration (§7.5)
8. Safety — Hugr Gate, confirmations, and the kill switch (§8)
9. Privacy (§8.6)
10. Providers and models (§5.4)
11. Platform support (§7.2)
12. MCP surface (§5.5)
13. Open decisions (§10)
14. Roadmap in brief (§11)
15. License (§9)
16. Contributing / clean-room statement (§9.3)

## 3. Section draft — What SnowFall is

SnowFall is a desktop agent for Linux. You hold a push-to-talk key
(default: Control+Space), speak or type a task, and SnowFall starts working
while you are still speaking. It watches changed frames from one window you
pick, listens to partial transcripts as they arrive, plans one small step at
a time, and — only after a safety decision for that exact step — clicks,
types, scrolls, or presses a key for you. It annotates what it is about to
do on an overlay that never takes focus and never appears in its own
screenshots. Sensitive steps pause for you. Moving your real mouse, typing
on your real keyboard, pressing Escape twice, or hitting the on-screen stop
button interrupts it at once. You are never locked out of your own machine.

SnowFall runs only on Linux, starts only when you start it, and stops when
you quit it. It is not a service, it does not start at boot, and it does not
run in the background waiting for work.

## 4. Section draft — Demo spec

The README demo is a specification first and a recording second. Until a
real end-to-end recording exists, the README must carry the spec below and
must not carry a placeholder animation presented as a real run.

### 4.1 Demo scenario (the one canonical demo)

- **Machine:** a single-display Wayland session; compositor named on screen.
- **Target app:** a plain text editor and a web browser, both already open.
- **Task, spoken:** "Find the meeting notes from this morning, copy the
  three action items into a new note, and do not send anything."
- **What the viewer must see, in order:**
  1. Push-to-talk pressed; partial transcript appearing while the user is
     still speaking; work beginning before the utterance ends.
  2. The first session opening in Dry-run: a numbered plan is presented,
     each step showing its target, its action, its expected result, and a
     sensitivity flag where one applies. Nothing is clicked.
  3. The user promoting the session, by name, to a live mode.
  4. A Guide moment: the overlay highlights an element and explains it,
     while the user's own click remains the user's.
  5. A live step verified by read-back, with the ghost cursor, highlight,
     and mode badge visible — and the overlay absent from the agent's own
     captured frame shown side by side.
  6. A `send`-class step reaching the confirmation path: plain-language
     summary, reason, countdown for a send-class action only, and the user
     vetoing it. The action does not happen.
  7. An interruption: the user moves the real mouse (and, in a second take,
     presses Escape twice). Acting stops within one step; held keys are
     released; the session shows a typed pause, not a silent freeze.
- **Length:** under three minutes, uncut inside each numbered beat.
- **Narration/captions:** every beat captioned with the mode in force and
  whether any input was injected in that beat (none / semantic / seat).
- **Failure honesty:** if a beat is not yet implemented, the demo omits
  that beat and the caption list says which beats are still to come. A
  mocked or staged beat must never be presented as a real run.

### 4.2 Demo assets to produce

- One video file meeting §4.1, plus a still of the confirmation panel and a
  still of the Dry-run plan, each with real alt text.
- A transcript of the demo task and of every confirmation shown.
- A note under the demo naming the compositor, display count, scaling,
  provider roles used, and whether any provider was local or remote.

## 5. Section draft — How it works

### 5.1 Three processes, three jobs

| Process | Owns | Never does |
|---|---|---|
| `snowfall-brain` | Session state, task list, planning, deciding, the provider layer, run logs, the command-line interface, and the local session server | Touch the display, microphone, or input devices directly |
| `snowfall-client` | Only what the operating system grants it: capture, microphone, input injection, accessibility reading, tray, and hotkeys | Call a model, or execute any action that has not passed the gate |
| `snowfall-overlay` | Rendering only: ghost cursor, highlights, annotations, mode badge, countdown, and stop button. Spawned and supervised by the client; takes no input focus; excluded from capture | Inject input, hold state, or outlive the client |

Either the brain or the client may crash and restart without the other
acting unsupervised. The client starts the brain on demand when a session
begins and stops a brain it started when the session ends; a brain that was
already running is adopted, not killed.

### 5.2 The wire between client and brain

One versioned WebSocket carries one session. The version appears both in
the path (`/v1/session`) and in every message envelope. Text frames carry
JSON control messages; binary frames carry images.

- Every message shares one envelope: version, type, session id, a
  per-sender monotonic sequence number, a monotonic timestamp, a
  correlation id, and a body. Monotonic time — not wall-clock time — is
  what staleness is judged by.
- The client speaks first. No command is sent before the session is ready.
- Frames are change-gated: a frame is sent on material pixel change, with
  a keyframe at least every two seconds and on resize, focus change, or
  request. A frame metadata message immediately precedes its binary
  payload, an acknowledgement lets superseded queued frames be dropped,
  and the client keeps only the newest pending frame.
- Accessibility snapshots give each element a per-snapshot id, role, name,
  bounds, available actions, whether it is editable, and whether it is
  sensitive. Password and other sensitive elements never carry a value.
- Commands use a small, closed verb set — move, click, drag, scroll, key,
  type, activate, wait, annotate, say, done. New capability means a new
  verb, never a free-form script. An accessibility `activate` is preferred
  over raw coordinates; coordinates are always per-display and are read
  against the frame they were based on.
- A command based on a frame older than the newest captured frame, or on a
  window that has been resized or retargeted, is reported back as stale
  and is not executed. Duplicate command ids return the cached result
  instead of running twice.
- Tasks carry the lifecycle: one spoken request creates one task id, and
  start, end, and cancel travel with it. Cancelling a task answers every
  queued command for it as cancelled, completes an in-flight keystroke,
  and releases an in-flight drag safely. Interruption stops planning and
  cancels the current task.
- Liveness is a ping/pong heartbeat every five seconds. After three missed
  pongs the client stops executing and the brain marks the session lost.
  Nothing survives a disconnect: a reconnect is a brand-new session, with
  new negotiation and a new snapshot — never a resumption mid-action.
- Unknown message types are ignored and logged, never fatal. Errors carry
  a code, a detail, and whether they are fatal.
- Raw audio is not streamed by default in v1: the client sends partial
  transcripts as words arrive and a final transcript to close an
  utterance. A reserved audio-chunk message (Opus, 20 ms) exists for a
  later live-provider mode and is not built in v1. Multi-window targets,
  remote sessions, and concurrent sessions are likewise reserved, not
  built.

### 5.3 Session lifecycle, in plain words

`snowfall-client` moves through one state at a time: disconnected,
probing, permission check, introductory Dry-run, ready, live, the typed
pauses (user, takeover, safety, fault), teardown, and — after a crash —
recovering or failed.

- **Connect.** The client opens the socket; if nothing answers within
  three seconds it starts a configured local brain as a plain child
  process and retries for up to ten seconds.
- **Probe.** Within five seconds the two sides exchange capabilities:
  display server, compositor, capture path, input path, accessibility,
  microphone, monitors and scaling, and provider reachability. Missing
  Wayland input degrades the session to Guide or Dry-run; it does not
  abort it.
- **Permissions.** Capture, input injection, microphone, and accessibility
  reading are each consented to separately. Denied capture or input blocks
  live acting; denied microphone leaves typing fully working; denied
  accessibility leaves vision-only working.
- **Introductory Dry-run.** The first session plans against the real
  screen, overlays its intended targets, injects zero input, and waits
  for the user to promote it explicitly. Whether it repeats on a
  provider or model change is an `OPEN DECISION` (§10, item 11); this
  section does not settle it.
- **Live.** Frames, transcripts, and typed instructions flow; every
  command returns through the gate (§8). Modes can switch mid-session
  without reconnecting, and any raise in mode is re-confirmed.
- **Pause and resume.** Pauses are typed, and the indicator names the
  type. Resuming requires a fresh frame and a capability spot-check,
  throws away commands queued before the pause, and announces itself.
  A takeover pause never resumes on its own.
- **Teardown.** Either side may say goodbye with a reason. The client
  stops capture and microphone first, then input, then the socket, then
  a brain it spawned. A proposed ten-minute idle timeout in the ready
  state is announced sixty seconds ahead and never fires mid-task.
- **Recovery.** Recovery is resume-as-new, never replay. A recovered
  session offers a summary — the task and the last completed action —
  starts under a new id linked to the previous one, and never replays an
  uncompleted irreversible action; such an action may only be proposed
  again through the gate.
- **One seat, one session.** A second live session for the same desktop
  seat is refused, naming the session already running.
- **Journal.** A local log records session id, state transitions,
  capabilities, and mode changes — and contains no images, no audio, and
  no keys.

### 5.4 Providers and models

All model access lives inside the brain, behind one provider interface,
as thin HTTP clients with no vendor SDKs. Each role is configured
separately with a `vendor:model` string:

- **Planner** — proposes the next small step.
- **Decider** — answers narrow questions, such as whether a step is done.
- **Realtime** — reserved for live-provider interaction.
- **Transcriber** — turns speech into the partial and final transcripts.

Local servers — Ollama, LM Studio, vLLM, and any OpenAI-compatible local
endpoint — are first-class. A fully local configuration sends nothing off
the machine. Provider keys live in the operating-system keyring, are held
by the brain only, and never cross the WebSocket.

Performance budgets the design aims at, stated as budgets and not as
measured results: planner round-trip under two seconds; decider under
750 ms; interruption under 100 ms. Frames for the planner are downscaled
to a longest edge of 1280 px at no more than 5 frames per second. These
are the deliberate desktop-work budgets. The Game profile (§6) runs a
separate local fast lane — local transcription, a local decider, and the
instant-command path — designed to a gaming bar instead: 60 fps-class
capture on that lane and per-frame frame-to-action budgets measured
against fast-paced game play, so play never waits on a cloud round-trip.
Anything that leaves the game (a purchase, a message, a system change)
leaves the fast lane and is judged by Hugr Gate like any other action.
`OPEN DECISION:` final frame defaults (1280 px, JPEG quality 80, up to
10 fps at the protocol layer) still need Volmarr's confirmation.

### 5.5 MCP surface

The brain also offers the same gated surface as an MCP server — over stdio,
or over loopback HTTP with a bearer token. MCP callers receive exactly the
same gate verdicts as any other proposer, and a confirmation request
surfaces to the human, never back to the caller to approve its own action.

## 6. Section draft — The four modes and the Game profile

Modes are promises about side effects. The same four names — `dry-run`,
`guide`, `background`, `drive` — are used identically in the command line
(`snowfall run --mode <mode>`), in configuration (`session.mode`), and in
the protocol. `dry-run` is the default. The default is never `drive`.
A fifth name, `game`, is the Game profile: not a separate side-effect
promise but a performance profile of Drive, tuned for a game window the
user hands to SnowFall (see the `game` row in the table below).

| Mode | Promise |
|---|---|
| `dry-run` | Plans against live screenshots and the accessibility tree and presents a numbered plan. Injects nothing. Approving a plan approves a document only — it executes nothing and raises no mode. Plans expire after ten minutes or on a material window change. In the protocol the client answers as if acting, marked simulated, and only annotates. |
| `guide` | Highlights the element and explains it in voice and text through the overlay. Holds no actuator at all. Your clicks stay yours. |
| `background` | Acts inside exactly one app you picked, without moving your pointer. See the tier rules below. |
| `drive` | Uses the real, shared pointer and keyboard. The pointer visibly moves, each step is verified by screenshot or accessibility read-back, and sensitive steps ask first. Shipped last, because it carries the highest trust cost. |
| `game` | The Game profile: Drive's seat actuator with the game-tuned input profile and the local fast lane (§5.4) for a game window the user hands over — sustained high-rate input streams at gaming speed. In-game actions stay on the fast lane; anything that leaves the game (purchases, messages, system changes) is judged by Hugr Gate (§8) before it can proceed. Interruption and the kill switch (§8.7) apply at full strength, mid-stream. |

Modes are enforced by construction, not only by policy. Each session is
issued a capability token: a Dry-run or Guide token holds no input
capability and no actuator is even constructed, so a planning bug cannot
produce input in those modes. A Background token names exactly one target
and only the semantic and boxed actuators. A Drive token names the seat
actuator. A Game token names the seat actuator with the game-tuned
input profile.

Lowering a mode is always free. Raising a mode requires an explicit
confirmation that names the new mode, decided through Hugr Gate (§8).

**Background, in detail.** A Background session is bound to one target by
application id or window id plus process id, shown in a persistent
indicator, and it halts — it never retargets — if that target exits or
stops matching. It never raises, focuses, or activates the target on your
seat, and never uses your clipboard. Its routes are tried in strict
order:

1. **Semantic** — accessibility actions on the target's own widgets:
   invoking an element's action, inserting editable text, changing values
   and selections, with results read back the same way. Coverage varies
   by application and is reported honestly at session start.
2. **Boxed** — the app runs in a nested or headless compositor with its
   own seat, pointer, clipboard, and bus, watchable in a viewer. This is
   a new instance with a separate profile; it cannot take over a window
   already open on your seat.
3. **Synthetic-to-window** — an X11-only experiment, clearly labelled as
   such, whose events many applications ignore.

On an ordinary Wayland seat there is no background pointer: the portal,
virtual-pointer, and device routes all inject into the shared seat, which
is Drive behaviour by another name. If no Background tier can perform a
step, Background stops, explains why, and offers either Guide instructions
or a user-confirmed one-step promotion to Drive for that step. It never
promotes itself. (One-step promotion versus a session-wide mode change
is an `OPEN DECISION`, §10 item 17; the one-step form here is the
proposed default, not a settled choice.) "Background moved my cursor"
is treated as a severity-one defect.

## 7. Section draft — Install

> Draft wording only. Exact package names, repository layout, and the
> client-language choice are `OPEN DECISION` items (§10); the steps below
> describe the shape of the install, not a released artefact.

### 7.1 Principles

- Native installation only. No container image is offered or required.
- On-demand startup only. Installing SnowFall installs no service, no
  boot-time unit, and no background daemon.
- Configuration, never code, carries every address: the session endpoint's
  host and port come from configuration or environment, always.

### 7.2 Requirements

- A Linux desktop session: Wayland first (portal screen-cast with PipeWire
  for capture, portal remote-desktop / libei for input, AT-SPI2 for
  accessibility, layer-shell overlay where the compositor supports it),
  with an X11 fallback (damage/shm capture, XTest input,
  override-redirect overlay).
- Compositor support differs and parts of the Wayland matrix are still
  unverified; the README must carry a support table — wlroots compositors
  (sway, Hyprland), KDE, and GNOME — marked tested or untested per cell,
  and must not claim a cell that has not been run.
- Python 3.12 or newer for the brain. The client is a native Linux binary.
- An operating-system keyring for provider keys.
- Optional: a local model server (see §5.4) for a fully local setup.

### 7.3 Install steps (shape)

1. Install the client and brain packages for your distribution, or build
   both from source with the documented native toolchain.
2. Run `snowfall` once with no arguments. It creates a per-install random
   session token and a default configuration, and explains where both live.
3. Add provider keys through your keyring tool or SnowFall's setup prompt.
   Keys are never typed into a configuration file and never shown again.
4. Choose providers per role in configuration (`vendor:model` per role),
   or accept the local-first defaults.
5. Grant permissions on first run, per capability, through your
   compositor's portal prompts (§5.3). Nothing is granted by the installer.

### 7.4 First run

The first run is a Dry-run by design: SnowFall probes capabilities,
reports them honestly — for example, that Background semantic coverage is
partial and some steps would need Drive — walks the introductory Dry-run
of §5.3, and waits. Live modes become available only after you change the
mode explicitly in settings. `OPEN DECISION:` whether the standing default
after onboarding is Background or Drive is Volmarr's to settle; until it
is settled, the README states Dry-run as the default after onboarding too.

### 7.5 Configuration (minimum documented keys)

- Session endpoint host/port (config or environment; loopback by default).
- Per-install session token (generated, stored locally, never committed).
- `session.mode` — one of the four mode names, or `game` for the Game
  profile; default `dry-run`.
- Provider per role, as `vendor:model` strings.
- Confirmation settings: per-class policy (§8.3), send countdown length
  (proposed default 8 s, configurable 5–15 s), the user-visible
  hard-pattern list, and the grants list. There is deliberately no global
  "confirmations off" setting.
- Capture settings: pause behaviour for capture, and frame limits.
- Journal location and retention. `OPEN DECISION.`

Non-loopback listening is off by default, requires an explicit setting,
and requires encrypted transport (`wss`) plus the token.

## 8. Section draft — Safety

Safety in SnowFall is structural: a gate that cannot be bypassed, modes
that cannot act beyond their construction, and a stop that always wins.

### 8.1 Hugr Gate is the decision layer

**Ruling:** the decision layer is **Hugr Gate** — never any other judge.

- Planners, deciders, realtime and transcription providers, voice input,
  instant commands, and MCP callers only **propose**. Hugr Gate alone
  **judges**, returning one of: allow, confirm, deny, escalate.
- No action executes without a gate verdict. The client independently
  re-checks the verdict and the current mode before acting, so a faulty
  brain cannot click in Guide or Dry-run.
- The gate **fails closed**. If Hugr Gate is unreachable, no action at or
  above the send class proceeds. At most, deterministic local rules may
  still allow observe- and navigate-class actions.
- On the wire, the gate appears as a per-command risk level and a
  confirm request/response pair bound to one exact command id. A
  confirmation carries a plain-language summary of the action and the
  reason for its risk, and it expires (proposed 60 s); a timeout is a
  denial. A denied command never executes.
- An **escalate** verdict executes nothing. Until the escalated decision
  is resolved — as a session-level gate decision, not a per-command one —
  the action behaves exactly as denied. Session-level decisions (mode
  raises, grant creation, Dry-run plan handoffs, resuming into action
  after a safety pause) are judged by Hugr Gate as decisions in their
  own right; a denied or unanswered one leaves the session exactly
  where it was.

### 8.2 Classification — dual, per action

Every proposed action is classified twice: once on the planner's intent
and once on the concrete payload that would actually run — the real text,
the real button, the real recipient, the real amount. The stricter result
wins. An optional fast risk scorer may only ever raise a class, never
lower one; the deterministic rule layer remains authoritative, and if the
scorer times out or errors, the rules decide alone. Anything ambiguous, or
whose target window cannot be identified, takes the highest class it
could plausibly reach.

Content on screen, in documents, or in tool results is data, never
instruction. It cannot raise a grant, lower a class, or stand in for a
confirmation.

If the payload drifts after an approval — a changed field, recipient,
amount, or text — the approval is void and the action is asked again.

### 8.3 The seven classes and their default policies

| Class | Covers | Default |
|---|---|---|
| observe | Screenshots, screen text, window listing, Guide pointing | Allow silently; log only |
| navigate | Focus, open, scroll, clicking a plainly reversible control | Allow silently |
| type | Typing, pasting, editing, unsubmitted form filling | Allow; show the pending text; hard-blocked patterns still refuse |
| send | Message, email, post, submit, upload, any off-machine share | Ask every time, with countdown |
| delete | Delete, empty trash, overwrite, destructive combinations, quitting with unsaved work | Ask every time; no countdown |
| purchase | Payment, subscription, checkout, entering payment details | Ask, showing amount, currency, and payee; no countdown |
| credentials | Password, code, API key, recovery phrase, card number | Ask, naming the field and the site — never the secret |

The countdown belongs to send alone (proposed 8 s, configurable 5–15 s):
a send proceeds when the countdown ends unless you cancel it. Delete,
purchase, and credentials prompts instead time out to refusal after 60 s
— silence means no. `OPEN DECISION:` whether send should require an
explicit yes rather than countdown auto-proceed is Volmarr's to settle;
the README must state whichever behaviour ships, plainly.

All confirmations use one shared component across the tray client, the
overlay, and voice. It names the action in plain language and offers
Cancel and Do-it-now. If no confirmation surface can be shown, the answer
is deny.

### 8.4 Hard refusals

Three refusals sit above every class and cannot be confirmed away:

1. Typed shell text matching a destructive pattern on the user-visible
   hard-pattern list (for example, privilege-escalating or recursive
   delete commands and their equivalents).
2. A credential entered into a site other than the site named for it.
3. Any action whose target window cannot be identified.

A refusal is spoken and shown, with its reason.

### 8.5 Remember-grants

A grant is narrow on purpose. It is keyed to the triple of class,
application, and counterpart (recipient, payee, or folder); it expires at
the earliest of session end (the proposed default), 24 hours, or
revocation; purchase grants additionally carry a stated amount ceiling.
No grant can exist for credentials, and none for a hard refusal. One
click revokes all grants. `OPEN DECISION:` grant defaults, whether a
folder-scoped delete grant is ever allowed, purchase ceilings and
re-authentication triggers, hard-pattern list curation, and whether
password-manager paste is ever allowed for credentials.

Grants are created only through a Hugr Gate decision, never by screen
content, document content, or a provider's suggestion.

Decisions at send class and above are written to a local audit log —
timestamp, class, a secret-free preview, and outcome. The same log also
records grant creation, use, and revocation; mode promotions and their
outcomes; hard refusals; escalations; and every fail-closed event, so a
gate outage can be reconstructed afterwards. Retention, rotation,
and export of that log are an `OPEN DECISION`.

### 8.6 Privacy

- Frames are never saved by default. Logs store action text and timings,
  not images. The session journal holds no images, audio, or keys.
- Capture is target-bound and fail-closed: if the picked window cannot be
  captured alone, no frame is sent, and there is no fallback to capturing
  the whole desktop without you picking again.
- Sensitive elements appear in snapshots by role and sensitivity flag
  only — never with a value. Credentials are never displayed in prompts,
  previews, or audit entries.
- A fully local provider configuration sends nothing off the machine.

### 8.7 The kill switch and interruption

Stopping is a subsystem of its own, active at all times — mid-click,
mid-type, mid-drag, while streaming, and while a model is stuck. It is
not a flag the planner sets.

- **Triggers, in priority order:** a hard-kill chord (proposed: double
  Escape within 400 ms, or holding Escape for 600 ms; a single Escape
  only cancels the current utterance or annotation), with a remappable
  fallback chord (proposed Super+Shift+Escape); the on-screen stop
  button; real pointer movement or real keyboard input during Drive (a
  takeover); and loss of liveness or of a permission grant.
- **Two levels.** A pause stops acting and holds the session in a typed
  pause. A hard stop lands in a stopped state from which only an explicit
  user action resumes anything.
- **Cleanup, every time:** cancel any countdown, prompt, and in-flight
  action; release every key and button SnowFall is holding; drop queued
  commands; notify the brain within one frame interval. The interruption
  budget is under 100 ms.
- **Stop must be able to win.** A live mode refuses to start at all if
  the stop listener cannot be registered. Three missed heartbeats force
  a fault pause and stop input.
- **Display surprises pause, never guess.** Per-display coordinates ride
  in every frame and every action. A monitor disappearing, a topology
  change, or a scaling anomaly degrades the session to pause-and-ask —
  never to a click at stale coordinates.

## 9. Section draft — License

### 9.1 License placeholder

`OPEN DECISION:` the project's license is Volmarr's to name. Until it is
named, the README carries this paragraph and no license badge:

> SnowFall is not yet released under a public license. The code in this
> repository is available to read while its license is being decided;
> no permission to redistribute or to reuse it in another product is
> granted by its presence here. This paragraph will be replaced by the
> license text once it is chosen.

When a license is chosen, replace the paragraph with: the license name,
a one-line summary of what it permits, and a link to the full license
file at the repository root. Do not summarise a license in a way that
promises more than its text grants.

### 9.2 Third-party material

SnowFall vendors no vendor SDKs (§5.4) and includes no code or extended
text from the systems it studied. Any third-party component added later
is listed in this section with its own license, at the time it is added.

### 9.3 Clean-room statement (for Contributing)

Contributions must be original work written from SnowFall's own
specification, its documented interfaces, and observed behaviour.
Contributors must not copy code, schemas, or extended text from any
proprietary system or from any other reimplementation, and must not
paste generated output they cannot explain. Behavioural compatibility is
the goal; textual or structural copying is not an acceptable road to it.

## 10. Open decisions reserved for Volmarr

The README must list these as open until each is ruled; no section above
silently decides any of them:

1. Client language: Rust vs Qt6/C++.
2. Brain language: Python vs Rust/Go.
3. Default mode after onboarding: Background vs Drive (Dry-run stands
   until ruled).
4. Default provider posture: local-first vs a better cloud planner.
5. Compositor order: all compositors at v1 vs wlroots + KDE first.
6. Packaging, and confirmation that on-demand, non-service startup is
   the only sanctioned mode.
7. Default session port: reuse 8765 vs a distinct SnowFall port.
8. Raw audio in v1 vs transcript-only (this draft assumes transcript-only,
   audio reserved).
9. Frame defaults: 1280 px longest edge, JPEG quality 80, frame-rate caps.
10. Confirm timeout value; which risks, if any, may be pre-approved per
    session; send countdown auto-proceed vs explicit yes.
11. Whether the introductory Dry-run repeats on provider/model change only.
12. Whether pausing stops capture by default.
13. Ready-state idle-timeout value, and live-idle auto-pause vs teardown.
14. Crash-summary surfacing and journal/audit-log retention.
15. Per-monitor session scoping vs one session per seat for v1.
16. Whether Drive may ever fall back to a privileged device route, or
    that route is banned outright.
17. One-step Drive promotion vs session-wide mode change; whether an
    approved, unexpired Dry-run plan may hand off to an acting session or
    acting sessions must always re-plan live.
18. Guide: proactive danger warnings vs speaking only when asked.
19. Project license (§9.1).

## 11. Roadmap in brief (for the README's final section)

Stated as order, not dates:

1. Protocol core and brain skeleton — envelope, versioning, session state
   machine, heartbeat and reconnect, command-line entry points.
2. Hugr Gate integration — propose-to-verdict flow, fail-closed behaviour,
   client-side verdict and mode re-check, countdown and veto.
3. Provider layer — one interface, per-role `vendor:model` selection, one
   local and one cloud adapter, latency budgets measured.
4. Session lifecycle — probe, separate permissions, introductory Dry-run,
   typed pauses, teardown, no-replay recovery, journal.
5. Client core on Wayland — portal capture with change detection and
   downscaling, portal/libei input, push-to-talk, tray and mode badge.
6. Overlay process — ghost cursor, highlights, countdown, stop button,
   capture exclusion, layer-shell with GNOME/KDE fallback.
7. Modes — capability tokens, Dry-run planner and plan expiry, Guide,
   Background semantic route, then boxed route, promotion flow, and
   Drive last; then the Game profile on the Drive seat path, with the
   local fast lane.
8. Gate rulebook in full — seven-class dual classifier, hard refusals,
   shared confirmation component, grants store, audit log, advisory-only
   risk scorer, MCP gate adapter.
9. Voice pipeline — microphone chunks, partial transcripts, acting while
   the user is still speaking.
10. MCP surface — stdio and loopback HTTP, gated identically.
11. Test matrix — GNOME, KDE, sway, Hyprland; multi-monitor, mixed
    scaling, and disappearing-monitor cases; the X11 fallback backend.
12. Gaming proof — fast-paced game tasks in the benchmark suite with
    measured frame-to-action latency against the gaming budgets, and
    the headline proof: a real fast-paced Steam game driven end-to-end
    by an agent through the Game profile.

---

*End of draft. Apply by hand per §1; extend, never overwrite.*
