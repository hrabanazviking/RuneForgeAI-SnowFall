# SnowFall — Troubleshooting

Every failure SnowFall records carries one class from the shipped
failure taxonomy, with a confidence; a diagnosis the evidence cannot
support is recorded as UNKNOWN, never dressed up. The classes:

<!-- GENERATED:failure-classes -->
- `sensory`
- `perceptual`
- `world_model`
- `reasoning`
- `execution`
- `prediction`
- `memory`
- `metacognitive`
<!-- /GENERATED -->

## By symptom

- **SnowFall will not start; doctor stops.** Class: sensory setup,
  not a crash. No portal backend was found — install your desktop's
  portal package and run `snowfall doctor` again. SnowFall does not
  fall back to a reduced mode.
- **"Decision layer unreachable - acting is paused".** The Hugr
  Gate did not answer. Acting (send and above, and any mode raise)
  is paused, fail-closed; observe and navigate continue only while
  the kill switch, heartbeat, and mode token are verifiably healthy.
  Check the gate address in config — it is configuration only, and
  pending work is re-proposed fresh when the gate returns, never
  replayed.
- **An action came back stale.** The screen moved between planning
  and acting: frame sequence, geometry, target, snapshot, or the
  freshness window (250 ms desktop / 100 ms Game). This is the
  system working as designed; the planner re-plans on a fresh frame.
- **A confirmation expired.** Silence is a no. Confirmations are
  single-use and bound to one payload; ask again and the step is
  re-proposed fresh.
- **Held keys after a stop.** A stop that leaves input held is a
  defect, not a setting: the cleanup routine releases held input
  first, and the audit record names anything it could not verify as
  released. Keep the audit record when you report it.
- **The same frame again and again.** A repeated identical frame
  hash stops the task with a plain-language explanation and a
  complete log, rather than looping.
- **A session ended and the next one mentions the old task.** Crash
  recovery starts a *new* session linked to the old one, offers the
  task summary and last completed action, and never replays an
  uncompleted irreversible step — it is re-proposed through the
  gate instead.
- **Voice was mis-heard.** Class: sensory (transcription), scored
  separately from planning. Check the transcriber role's endpoint
  and budget in config; raw microphone audio is not streamed unless
  the live-audio setting is on (PRIVACY.md).

## What to attach to a report

The session journal and the run log: they hold action text and
timings, never images and never secrets, and every verdict, failure,
and execution is ledgered there.
