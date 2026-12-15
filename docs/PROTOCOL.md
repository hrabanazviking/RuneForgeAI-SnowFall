# SnowFall — Protocol v1 Reference (for third-party brains)

A third-party brain speaks protocol v1 to a SnowFall client. The
wire is versioned in the path and in every envelope. The first
message must be the hello / session-create; the answer is the
welcome / session-created. Per-install token authentication uses a
constant-time compare, the token comes from config/environment only,
and it is never logged.

## Commands

Commands arrive in batches and execute in sequence order; a batch
with any invalid member is invalid in full. The verb set is closed —
an invented verb is rejected, never acted on:

<!-- GENERATED:verb-set -->
- `move`
- `click`
- `drag`
- `scroll`
- `key`
- `type`
- `activate`
- `wait`
- `annotate`
- `say`
- `done`
<!-- /GENERATED -->

Results use the five-outcome vocabulary (ok, stale, denied,
no-effect, error as applicable to the channel); a duplicate command
id returns the cached result instead of executing twice. Commands
carry the frame sequence and geometry version they were planned
against; a command whose base has moved on is stale and does not
fire. Freshness windows are profile values: 250 ms on the desktop
profile, 100 ms in the Game profile.

## Latency budgets a brain inherits

<!-- GENERATED:latency-budgets -->
- provider planner budget: 2000 ms
- provider decider budget: 750 ms
- provider realtime budget: 1000 ms
- provider transcriber budget: 2000 ms
- game frame rate (Game profile): 60 fps
- game-proof stop budget: 50 ms
- onboarding stop budget: 500 ms
- voice interruption budget: 250 ms
- heartbeat interval: 5 s, missed limit 3
<!-- /GENERATED -->

A p95 figure is only ever quoted at n >= 100 samples; below that the
honest report says so.

## Sessions, pauses, and teardown

Session states are the frozen set in docs/SESSION_STATE_MACHINE.md.
Pause reasons are kept as a set; the displayed state is the set's
maximum under the configured `pause_order` setting (default
takeover_first, safety always top), and resume must satisfy every
reason in the set, with a fresh frame and a capability spot-check.
Teardown order is input first, then capture, microphone, socket.

## The cleanup checklist any brain inherits

On any stop — chord, takeover, voice, interface, or CLI — the
client runs one shared cleanup routine, in this order:

<!-- GENERATED:cleanup-order -->
1. `cancel_current_action`
2. `release_held`
3. `end_drag`
4. `drain_queue`
5. `abort_planner_turn`
6. `close_gate_prompts_denied`
7. `stop_capture`
8. `stop_microphone`
9. `stop_indicators`
10. `remove_annotations`
11. `drop_uncommitted_clipboard`
12. `write_audit_record`
13. `invalidate_resume_token`
<!-- /GENERATED -->

Held keys and buttons are released in reverse order. An intent
record is written and flushed before the first input event can
leave; the outcome record follows it. An action stopped at a gate is
*cancelled*; one stopped mid-injection is *neutralised* and owes a
release report; one whose first event left inside the stop's OS
window is *injected_after_stop* and is reported with its measured
residual — the protocol never claims an atomicity the OS does not
provide.
