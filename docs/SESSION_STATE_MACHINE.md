# SnowFall — Canonical Session State Machine & Wire-Trigger Mapping (SF-002 Reconciliation)

**Status:** Reconciled canonical specification for Volmarr, Yrsa, Vince (conformance corpus), and the SF-002 crew (incorporating the Jarl's ruling on `pause_order`)

**Author:** Gemini (Auditor Seat) · 2026-12-15

**Banking note (Yrsa, 2026-12-15):** Banked verbatim from the author's text with ONE adjustment, applied under Ruling 6's addendum and logged here openly: `PAUSED_SAFETY` sits at the **top of both pause ladders** (priority 4 in both orders), because a safety pause is an open Hugr Gate question and neither a takeover nor a fault may outrank an unanswered judgment. The ruled axis is unchanged — `takeover_first` ranks takeover above fault, `fault_first` the reverse. The adjustment (raised by Vince, conformance seat; convergent with §1's shared resume guard and §4's all-latches resume row) touches §1 priorities and ladder lines, two §4 escalation rows (replaced by the two safety-escalation rows), and §7's `PAUSE_ORDERS` values. Everything else is the author's text untouched.

**Reconciles:** `PROJECT_MEMORY_MAP.md` §4.2, `docs/SPEC.md` (Lifecycle §3, Wire Protocol §5 & §7.2, Brain Core §2.4, Test Battery §2.2 & §3), `docs/veyrunn-handbook/12_PROOF_CARRYING_ACTUATION.md`, and `snowfall/protocol/core.py`.

## 1. Frozen Canonical State Enum (13 States)

`PROJECT_MEMORY_MAP.md` §4.2 is frozen as the sole state vocabulary, with `STOPPED` added and `RECOVERING` folded into a `READY` crash-summary payload (`prev_session_summary` linked to `prev_session_id`). The five alternate state names from the earlier SF-002 draft are deleted.

| # | State | Connected? | Actuation Allowed? | Role |
|---|---|---|---|---|
| 1 | `DISCONNECTED` | No | No | No active session; starting and ending state of every session lifecycle. |
| 2 | `PROBING` | Yes | No | Session opened; exchanging client/brain capabilities, display geometry, and provider reachability. |
| 3 | `PERMISSION_CHECK` | Yes | No | Verifying per-capability OS grants (capture, input, mic, accessibility) and honest degradation. |
| 4 | `INTRO_DRY_RUN` | Yes | No | Mandatory first-run dry run for a new client+provider pair (frames, AX, and `ink.draw` allowed; zero input). |
| 5 | `READY` | Yes | No | Session negotiated and idle; carries optional `prev_session_summary` on post-crash reconnect. Idle timeout runs here only. |
| 6 | `LIVE` | Yes | **Yes** (mode/token gated) | Sole state in which `computer.commands` may execute (subject to mode token + Hugr Gate). |
| 7 | `PAUSED_USER` | Yes | No | Paused by explicit user request (hotkey, voice pause, UI pause). Priority **1**. |
| 8 | `PAUSED_SAFETY` | Yes | No | Paused awaiting an unanswered Hugr Gate `confirm`, unresolved `escalate`, or gate outage blocking action. Priority **4** in both orders. |
| 9 | `PAUSED_TAKEOVER` | Yes | No | Pre-empted by physical pointer/keyboard takeover (`user-input`). Never auto-resumes. Priority **3** (`takeover_first`, default) or **2** (`fault_first`). |
| 10 | `PAUSED_FAULT` | Yes | No | Paused by heartbeat loss, portal/permission revocation, display topology/scale anomaly, or frozen capture. Priority **2** (`takeover_first`, default) or **3** (`fault_first`). |
| 11 | `STOPPED` | Yes (halted) | No | Hard-stop state (Level 2). Execution epoch & resume token permanently invalidated; exits **only** via `TEARDOWN → DISCONNECTED`. |
| 12 | `FAILED` | Yes (halted) | No | Unrecoverable protocol, auth, or internal fault; exits **only** via `TEARDOWN → DISCONNECTED`. |
| 13 | `TEARDOWN` | Yes (closing) | No | Ordered input-first cleanup: halt/release input → stop capture & mic → close socket → stop spawned brain → `DISCONNECTED`. |

**Invariants across all 13 states:**

1. **No input outside `LIVE`:** Any `computer.commands` arriving in any state other than `LIVE` is refused/dropped and logged, never queued. (In `INTRO_DRY_RUN`, preview plans/overlays use `ink.draw` / `say` / `task.updated`, never actuating commands.)
2. **No session recycling across disconnect or `STOPPED`:** A disconnect or hard stop closes the session's `session_id` permanently. Reconnection starts a brand-new `session_id` from `DISCONNECTED → PROBING`, optionally carrying `prev_session_id` so `READY` presents `prev_session_summary` without replaying uncompleted irreversible actions.
3. **Setting-driven pause-priority lattice (`pause_order`):** `pause_order` is a session configuration setting (config file / environment override, never hardcoded) with exactly **two legal values**:
   - `"takeover_first"` (shipped default): `PAUSED_SAFETY (4) > PAUSED_TAKEOVER (3) > PAUSED_FAULT (2) > PAUSED_USER (1)` — an open Gate question outranks all; below it, the human's hands on the mouse/keyboard outrank a machine fault.
   - `"fault_first"` (legal alternative): `PAUSED_SAFETY (4) > PAUSED_FAULT (3) > PAUSED_TAKEOVER (2) > PAUSED_USER (1)` — an open Gate question outranks all; below it, a faulted session outranks a takeover.

   Rules governing both orders:
   - The transition table for a session is generated deterministically from `pause_order` at session start, and the **session journal records the governing `pause_order` on session open** so every audit record shows which order governed that seat.
   - While in `PAUSED_X`, a trigger for `PAUSED_Y` with `priority(Y) > priority(X)` **escalates** `PAUSED_X → PAUSED_Y`.
   - A trigger with `priority(Y) <= priority(X)` is logged as a no-op (never downgrades a higher-priority pause).
   - **Shared resume guard:** Regardless of which `pause_order` is active, resuming from pause whenever both a fault and a takeover occurred requires **both** `fault_cleared` (heartbeat + grants healthy) **and** `takeover_acknowledged` (explicit human act).

## 2. `STOPPED` Definition & Honesty Rider (Véyrúnn Doc 12)

`STOPPED` remains **one single enum state** (never split into `STOPPED_CLEAN` / `STOPPED_UNCERTAIN`). It enforces two provable invariants and carries structured residual-uncertainty metadata on the transition and audit record:

1. **Submission boundary:** Once `stop_received_ns` trips the local stop latch before the serialized commit region, zero *new* normal input events are submitted.
2. **Cleanup & dead epoch:** All queued commands are cancelled/drained, open confirmation prompts close as `deny`, all owned synthetic keys/buttons are released (or the backend session is revoked if release fails), the execution epoch and resume token are invalidated, and the session exits strictly via `TEARDOWN → DISCONNECTED`.
3. **Required transition/audit metadata on entry to `STOPPED`:**
   - `stop_source`: `"chord"` | `"cli_dbus"` | `"overlay_stop"` | `"stop_path_lost"` | `"brain_hard_stop"`
   - `stop_received_ns`: `int` (`CLOCK_MONOTONIC` nanoseconds when the local latch tripped)
   - `last_commit_ns`: `int | null` (`CLOCK_MONOTONIC` nanoseconds of last event handed to OS/compositor backend)
   - `commit_outcome`: `"no_event_committed"` | `"committed_before_stop"` | `"race_window_uncertain"` (when `stop_received_ns` fell inside the non-atomic check-to-submit interval or an earlier event may still be buffered in compositor/kernel queues)
   - `cleanup_status`: `"neutral_verified"` | `"session_revoked"` | `"neutrality_unverified"` (if unverified, acting stays disabled until neutrality is established)

**Canonical wording (replaces impossible atomic claims in SF-021, SF-022, SF-040):**

> *"No new normal input event is submitted after the stop latch trips; any check-to-commit or compositor-buffered residual is measured, bounded within the 100 ms p95 / 200 ms hard ceiling, and logged honestly as `race_window_uncertain` rather than claimed atomic."*

## 3. Kill-Path Separation (`SPEC.md` §7.2 Reconciled to §3.6)

| Trigger / Path | Wire Signal | Target State | Session Survives? | Notes |
|---|---|---|---|---|
| **Client hard kill** (double-Escape, hold-Escape, fallback chord, hard CLI/D-Bus stop, lost stop-shortcut path) | `computer.input.nack(scope="escape")` | **`STOPPED`** | **No** (`→ TEARDOWN → DISCONNECTED`) | Reconciles `SPEC.md` §7.2 L656 to §3.6: `escape` enters `STOPPED`, **not** a mode drop to `dry-run`. |
| **Physical takeover** (real mouse >8 px/100 ms or physical key/button) | `computer.input.nack(scope="user-input")` | **`PAUSED_TAKEOVER`** | Yes | Never auto-resumes; discards pre-pause queue; requires explicit user resume + fresh frame. |
| **User / voice soft pause** | `live.activity` / `client.state` | **`PAUSED_USER`** | Yes | Discards pre-pause queue; resumes on explicit user act + fresh frame. |
| **Clean live exit** (task done / leave live mode) | `live.stop` (C→B) + `live.state` (B→C) | **`READY`** | Yes | Releases held input; does **not** tear down session (`core.py` bug fix). |
| **Hugr Gate `deny`** (hard refusal, user Cancel, countdown veto) | `computer.safety.finished(deny)` + `computer.input.nack(scope="permission")` | **Stays in `LIVE`** | Yes | **Command-scoped only.** Invalidates denied `cmd_id` and releases input held for it; planner adapts. |
| **Hugr Gate `confirm` pending / unresolved `escalate`** | `confirm.request` / `computer.safety.finished(escalate)` | **`PAUSED_SAFETY`** | Yes | Resumes only on valid `confirm.reply` / `/decide` resolution; timeout defaults to `deny`. |
| **Heartbeat loss / portal grant revoked / display unplug** | `WS Ping/Pong` timeout / `client.state` / `error` | **`PAUSED_FAULT`** | Yes | Escalates over lower `PAUSED_*` per `pause_order`; requires re-probe + fresh frame or tears down on fatal loss. |
| **Fatal protocol / auth / version error** | `error(fatal=true)` | **`FAILED`** | **No** (`→ TEARDOWN → DISCONNECTED`) | Always routes through `TEARDOWN` for input-first cleanup. |

## 4. Declarative State Transition Table (Closed Graph)

Every legal transition in SnowFall v1 is listed below. Any `(from, to)` pair absent from the session's generated transition table **must be rejected** (`refused_transition` in journal, non-fatal `error(code="bad_state")` on wire).

| From | To | Trigger Class | Exact Trigger | Guard / Side Effects |
|---|---|---|---|---|
| `DISCONNECTED` | `PROBING` | Wire (C→B) | `session.create` (on `/v1/session`) | Valid v1 path+version, valid per-install token, seat unlocked. Fresh `session_id` bound; journal records governing `pause_order`. |
| `PROBING` | `PERMISSION_CHECK` | Internal→Wire | Capability probe complete (`client.state` + `session.created`) | Within probe timeout (proposed 5 s); display geometry & capabilities recorded. |
| `PROBING` | `FAILED` | Wire / Internal | `error(fatal=true)` / probe timeout / bad token / seat busy | Record fatal reason. |
| `PROBING` | `TEARDOWN` | Transport | `WS Close` (graceful) / user quit | Begin input-first teardown. |
| `PERMISSION_CHECK` | `INTRO_DRY_RUN` | Internal | First session for `(client, provider)` pair, or capabilities/provider changed | Mandatory dry run; zero actuators constructed. |
| `PERMISSION_CHECK` | `READY` | Internal | Repeat session with unchanged capabilities & provider | Skips `INTRO_DRY_RUN` (§3.5). If `prev_session_id` crashed, attach `prev_session_summary`. |
| `PERMISSION_CHECK` | `FAILED` | Wire / Internal | `error(fatal=true)` / unrecoverable portal absence | Record fatal reason. |
| `PERMISSION_CHECK` | `TEARDOWN` | Transport | `WS Close` / user quit | Begin input-first teardown. |
| `INTRO_DRY_RUN` | `READY` | Wire (C→B) | User explicit promotion (`mode.set` / `task.finish`) | Never automatic. Attaches `prev_session_summary` if applicable. |
| `INTRO_DRY_RUN` | `STOPPED` | Local→Wire | Hard kill (`computer.input.nack(scope="escape")`) | Run cleanup checklist; record `STOPPED` honesty metadata. |
| `INTRO_DRY_RUN` | `FAILED` | Wire / Internal | `error(fatal=true)` | Record fatal reason. |
| `INTRO_DRY_RUN` | `TEARDOWN` | Transport | `WS Close` / user quit | Begin input-first teardown. |
| `READY` | `LIVE` | Wire (C→B) | `live.start` (confirmed by `live.state`) | Stop listener verified active; mode token valid. |
| `READY` | `PAUSED_USER` | Local→Wire | User pause | — |
| `READY` | `PAUSED_SAFETY` | Wire (B→C) | Pending `/decide` (e.g., mode raise confirmation) | — |
| `READY` | `PAUSED_TAKEOVER` | Local→Wire | `computer.input.nack(scope="user-input")` | — |
| `READY` | `PAUSED_FAULT` | Transport / Local | Heartbeat loss (`WS Ping/Pong`), grant loss, display anomaly | Halt/release any held input. |
| `READY` | `STOPPED` | Local→Wire | Hard kill (`computer.input.nack(scope="escape")` / CLI stop) | Run cleanup checklist; record `STOPPED` honesty metadata. |
| `READY` | `FAILED` | Wire / Internal | `error(fatal=true)` | Record fatal reason. |
| `READY` | `TEARDOWN` | Transport / Internal | `WS Close` / user quit / `READY` idle timeout (10 min, 60 s warning) | Begin input-first teardown. |
| `LIVE` | `READY` | Wire (C→B) | `live.stop` (confirmed by `live.state`) | Release held input; drain queued commands. |
| `LIVE` | `PAUSED_USER` | Local→Wire | User/voice soft pause (`live.activity` / `client.state`) | Halt actuation; drain queue. |
| `LIVE` | `PAUSED_SAFETY` | Wire (B→C) | `confirm.request` / `computer.safety.finished(escalate)` / gate outage blocking action | Halt actuation; hold awaiting human answer. |
| `LIVE` | `PAUSED_TAKEOVER` | Local→Wire | `computer.input.nack(scope="user-input")` | Halt actuation (<50 ms); release owned controls; drain queue; never auto-resume. |
| `LIVE` | `PAUSED_FAULT` | Transport / Local | 3 missed heartbeats, grant revoked, display unplug, frozen stream | Halt actuation; release owned controls; drain queue. |
| `LIVE` | `STOPPED` | Local→Wire | `computer.input.nack(scope="escape")` / hard CLI/D-Bus stop / stop-path lost | Full hard-stop cleanup; invalidate epoch/resume token; log honesty metadata. |
| `LIVE` | `FAILED` | Wire / Internal | `error(fatal=true)` | Halt actuation; release owned controls. |
| `LIVE` | `TEARDOWN` | Transport | `WS Close` / user quit | Begin input-first teardown. |
| `PAUSED_USER` | `PAUSED_SAFETY` | Wire (B→C) | Escalation (`priority 4 > 1`, both orders) | — |
| `PAUSED_USER` | `PAUSED_TAKEOVER` | Local→Wire | Escalation (`priority > 1`, both orders) | — |
| `PAUSED_USER` | `PAUSED_FAULT` | Transport / Local | Escalation (`priority > 1`, both orders) | — |
| `PAUSED_TAKEOVER` | `PAUSED_SAFETY` | Wire (B→C) | Escalation (`priority 4 > 3`, both orders) | Takeover latch stays in the reason set; resume must satisfy every latched reason (union). |
| `PAUSED_FAULT` | `PAUSED_SAFETY` | Wire (B→C) | Escalation (safety is priority 4, both orders) | Fault latch stays in the reason set; resume must satisfy every latched reason (union). |
| `PAUSED_FAULT` | `PAUSED_TAKEOVER` | Local→Wire | Escalation when `pause_order == "takeover_first"` (default: `3 > 2`) | Records takeover latch; resume requires both fault cleared and explicit user act. |
| `PAUSED_TAKEOVER` | `PAUSED_FAULT` | Transport / Local | Escalation when `pause_order == "fault_first"` (`3 > 2`) | Records fault latch; resume requires both fault cleared and explicit user act. |
| `PAUSED_*` (all 4) | `READY` | Wire / Local | Explicit resume to non-acting / `live.stop` / mode drop to `dry-run` | Fresh frame + capability spot-check; pre-pause queue discarded. |
| `PAUSED_*` (all 4) | `LIVE` | Wire / Local | Explicit resume (requires all active latches cleared: `SAFETY` answered, `FAULT` cleared, `TAKEOVER` explicit user act) | Fresh frame + capability & grant spot-check; pre-pause queue discarded; indicator announces resume. |
| `PAUSED_*` (all 4) | `STOPPED` | Local→Wire | Hard kill (`computer.input.nack(scope="escape")`) | Full hard-stop cleanup; close open prompts as `deny`; log honesty metadata. |
| `PAUSED_*` (all 4) | `FAILED` | Wire / Internal | `error(fatal=true)` | — |
| `PAUSED_*` (all 4) | `TEARDOWN` | Transport | `WS Close` / user quit | Begin input-first teardown. |
| `STOPPED` | `TEARDOWN` | Transport / Local | User quit, teardown timeout, or explicit "new session" act (which closes this `session_id` before opening a fresh one) | **Only legal exit from `STOPPED`.** |
| `FAILED` | `TEARDOWN` | Transport / Local | Mandatory cleanup entry after fatal error | **Only legal exit from `FAILED`.** |
| `TEARDOWN` | `DISCONNECTED` | Internal | Input-first cleanup complete | Order: (1) halt & release input, (2) stop capture & mic, (3) close WS socket, (4) stop brain only if spawned by this client, (5) release seat lock. |

> **Abrupt socket drop rule:** If the WebSocket drops unexpectedly in any connected state (`PROBING` through `FAILED`), the local peer immediately runs input-first cleanup and transitions through `TEARDOWN → DISCONNECTED` locally (`reason="abrupt_disconnect"`), logging the crash link so the *next* fresh session's `READY` state can offer `prev_session_summary`.

## 5. Wire-Trigger Mapping & Vocabulary Reconciliation

To keep the v1 JSON schema closed at **exactly 31 events** (`SPEC.md` §5: 16 client→brain + 15 brain→client) while making every state transition 100% driveable by the standalone conformance runner:

1. **Authoritative JSON vocabulary:** The 31 events in `SPEC.md` §5 are the sole v1 envelope `type` enum.
2. **Transport-level triggers (RFC 6455):**
   - **Heartbeat (`PAUSED_FAULT` on 3 missed replies):** RFC 6455 WebSocket `Ping` / `Pong` control frames (interval and missed-limit from config only). No extra JSON event needed.
   - **Graceful teardown (`→ TEARDOWN`):** RFC 6455 WebSocket `Close` frame carrying close code + structured reason (`user_quit`, `task_done`, `idle_timeout`, `error`).
3. **Deprecated aliases to remove from `snowfall/protocol/core.py`:** `hello` (use `session.create`), `welcome` (use `session.created`), `command` (use `computer.commands`), `result` (use `computer.command.results`), `ping`/`pong`/`heartbeat` JSON types (use RFC 6455 Ping/Pong), `session.stop`/`goodbye` (use `WS Close` or `computer.input.nack(scope="escape")` for hard stop).
4. **Handshake progression (`PROBING → PERMISSION_CHECK → INTRO_DRY_RUN | READY`):**
   - `session.create` (C→B) opens `PROBING` with declared capabilities & display geometry.
   - `client.state` (C→B) reports verified OS permission grants, advancing `PROBING → PERMISSION_CHECK`.
   - `session.created` (B→C) returns negotiated config (including governing `pause_order`) + `intro_required: bool` + optional `prev_session_summary`, advancing `PERMISSION_CHECK → INTRO_DRY_RUN` (if `intro_required=true`) or `PERMISSION_CHECK → READY` (if `intro_required=false`).

---


## 6. Conformance Matrix (13 States × 31 Wire Events = 403 Cells)

The conformance matrix below holds identically under both `pause_order="takeover_first"` and `pause_order="fault_first"`. Action codes for every `(state, message_type)` cell:

- `ALLOW` — legal and processed normally in this state.
- `DROP_LOG` — dropped without execution and journal-logged (no crash, session survives).
- `ERR_NOT_READY` — rejected with non-fatal `error(code="not_ready")` (pre-ready or non-LIVE command refusal).
- `ERR_STATE` — rejected with non-fatal `error(code="bad_state")` (illegal in current lifecycle state).
- `ERR_DIR` — rejected with non-fatal `error(code="bad_direction")` (wrong peer sent it; direction sets are disjoint).

### 6.1 Client → Brain (16 Events)

| Event | `DISC` | `PROB` | `PERM` | `INTRO` | `READY` | `LIVE` | `P_USR` | `P_SAF` | `P_TKO` | `P_FLT` | `STOP` | `FAIL` | `TEAR` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `session.create` | **ALLOW** | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | DROP_LOG |
| `client.state` | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG |
| `media.frame.meta` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW*** | **ALLOW*** | **ALLOW*** | **ALLOW*** | DROP_LOG | DROP_LOG | DROP_LOG |
| `ax.elements` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `ax.result` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `input.text.append` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `input.audio.end` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `computer.command.results` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | DROP_LOG | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | **ALLOW†** | DROP_LOG | **ALLOW†** |
| `computer.input.nack` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW†** | DROP_LOG | **ALLOW†** |
| `confirm.reply` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_STATE | **ALLOW** | **ALLOW** | ERR_STATE | **ALLOW** | ERR_STATE | ERR_STATE | DROP_LOG | DROP_LOG | DROP_LOG |
| `task.activate` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | DROP_LOG | DROP_LOG |
| `task.dismiss` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG |
| `task.finish` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG |
| `live.start` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | ERR_STATE | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | ERR_STATE | ERR_STATE | DROP_LOG |
| `live.stop` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_STATE | DROP_LOG | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG |
| `mode.set` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | ERR_STATE | ERR_STATE | DROP_LOG |

*\*`media.frame.meta` in `PAUSED_*`: allowed for fresh-frame resume check (or dropped if pause-capture-off setting is active); never triggers planning until resumed.*
*†`computer.command.results` / `computer.input.nack` in `STOPPED`/`TEARDOWN`: allowed strictly for draining in-flight cancellation/cleanup acknowledgements and residual commit reports.*

### 6.2 Brain → Client (15 Events)

| Event | `DISC` | `PROB` | `PERM` | `INTRO` | `READY` | `LIVE` | `P_USR` | `P_SAF` | `P_TKO` | `P_FLT` | `STOP` | `FAIL` | `TEAR` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `session.created` | ERR_STATE | ERR_STATE | **ALLOW** | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | ERR_STATE | DROP_LOG |
| `computer.commands` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `computer.safety.started` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `computer.safety.finished` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `confirm.request` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_STATE | **ALLOW** | **ALLOW** | ERR_STATE | **ALLOW** | ERR_STATE | ERR_STATE | DROP_LOG | DROP_LOG | DROP_LOG |
| `computer.label.updated` | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| `ink.draw` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW‡** | **ALLOW‡** | **ALLOW‡** | **ALLOW‡** | **ALLOW‡** | **ALLOW‡** | **ALLOW‡** |
| `say` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG |
| `task.updated` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG |
| `clock.report` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| `error` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| `live.state` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| `live.transcript` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |
| `live.activity` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG |
| `ax.query` | ERR_NOT_READY | ERR_NOT_READY | ERR_NOT_READY | **ALLOW** | **ALLOW** | **ALLOW** | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG | DROP_LOG |

*‡`ink.draw` in `PAUSED_*`/`STOPPED`/`FAILED`/`TEARDOWN`: `shape="clear"` only (annotation cleanup); non-clear shapes are `DROP_LOG`.*

## 7. Machine-Checkable Reference Definition (Setting-Driven, For Vince & SF-002 Crew)

```python
from enum import Enum
from typing import Literal

PauseOrder = Literal["takeover_first", "fault_first"]
DEFAULT_PAUSE_ORDER: PauseOrder = "takeover_first"

class State(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    PROBING = "PROBING"
    PERMISSION_CHECK = "PERMISSION_CHECK"
    INTRO_DRY_RUN = "INTRO_DRY_RUN"
    READY = "READY"
    LIVE = "LIVE"
    PAUSED_USER = "PAUSED_USER"
    PAUSED_SAFETY = "PAUSED_SAFETY"
    PAUSED_TAKEOVER = "PAUSED_TAKEOVER"
    PAUSED_FAULT = "PAUSED_FAULT"
    STOPPED = "STOPPED"
    FAILED = "FAILED"
    TEARDOWN = "TEARDOWN"

PAUSE_ORDERS: dict[PauseOrder, dict[State, int]] = {
    "takeover_first": {
        State.PAUSED_USER: 1,
        State.PAUSED_FAULT: 2,
        State.PAUSED_TAKEOVER: 3,
        State.PAUSED_SAFETY: 4,
    },
    "fault_first": {
        State.PAUSED_USER: 1,
        State.PAUSED_TAKEOVER: 2,
        State.PAUSED_FAULT: 3,
        State.PAUSED_SAFETY: 4,
    },
}

PAUSED_STATES: frozenset[State] = frozenset(PAUSE_ORDERS[DEFAULT_PAUSE_ORDER])

def build_transitions(
    pause_order: PauseOrder = DEFAULT_PAUSE_ORDER,
) -> dict[State, frozenset[State]]:
    if pause_order not in PAUSE_ORDERS:
        raise ValueError(f"unsupported pause_order: {pause_order!r}")
    prio = PAUSE_ORDERS[pause_order]
    base: dict[State, frozenset[State]] = {
        State.DISCONNECTED: frozenset({State.PROBING}),
        State.PROBING: frozenset({State.PERMISSION_CHECK, State.FAILED, State.TEARDOWN}),
        State.PERMISSION_CHECK: frozenset({State.INTRO_DRY_RUN, State.READY, State.FAILED, State.TEARDOWN}),
        State.INTRO_DRY_RUN: frozenset({State.READY, State.STOPPED, State.FAILED, State.TEARDOWN}),
        State.READY: frozenset({State.LIVE, State.STOPPED, State.FAILED, State.TEARDOWN} | PAUSED_STATES),
        State.LIVE: frozenset({State.READY, State.STOPPED, State.FAILED, State.TEARDOWN} | PAUSED_STATES),
        State.STOPPED: frozenset({State.TEARDOWN}),
        State.FAILED: frozenset({State.TEARDOWN}),
        State.TEARDOWN: frozenset({State.DISCONNECTED}),
    }
    for s in PAUSED_STATES:
        higher = {t for t in PAUSED_STATES if prio[t] > prio[s]}
        base[s] = frozenset({State.READY, State.LIVE, State.STOPPED, State.FAILED, State.TEARDOWN} | higher)
    return base
```

## 8. Banked `snowfall/protocol/core.py` Defect List (For the SF-002 Fix Slice)

Six concrete defects observed on `main` (`snowfall/protocol/core.py`):

1. **Remove `State.RECOVERING`** (fold crash summary into `READY` payload; eliminate `RECOVERING → PROBING` session recycling at L139/L147/L288).
2. **Close `STOPPED` / `FAILED` exits** (L140–141): allow `→ TEARDOWN` only; never skip `TEARDOWN` to `DISCONNECTED`.
3. **Add setting-driven pause-priority escalation** (L144–145): generate `TRANSITIONS` via `build_transitions(config.pause_order)` (default `"takeover_first"`, legal alternative `"fault_first"`; `PAUSED_SAFETY` is priority 4 in both orders per Ruling 6 addendum) and record `pause_order` in the session journal on start.
4. **Fix `READY` command acceptance bug** (L273): `computer.commands` must be accepted in **`State.LIVE` ONLY** (currently accepts in `State.READY`, violating `SPEC.md` §3.1 and Test Battery §2.2).
5. **Fix `live.stop` teardown bug** (L278–280): `live.stop` must transition `LIVE → READY`, not `→ TEARDOWN → DISCONNECTED`.
6. **Fix `check_heartbeat` pause-escalation bug** (L295): heartbeat loss must escalate to `PAUSED_FAULT` from any lower-priority `PAUSED_*` state (per the governing `pause_order`), not only from `LIVE` and `READY`.
