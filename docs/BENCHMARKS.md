# SnowFall — Benchmark Guide

SF-Bench is the shipped benchmark suite. It runs the fixture corpus
across task families — desktop, voice, game, safety, and
interruption — and produces a scorecard in which every record
carries its suite, profile, and date, and says plainly whether it
was live-proven. A headless fixture scorecard is labelled as one;
it is never presented as a live result.

## Running it

Run the bench through the client bench runner with a provider
configuration per role (planner, decider, realtime, transcriber).
Budgets are the protocol budgets (PROTOCOL.md): an over-budget role
is reported with its measured numbers; budgets are never silently
widened. The whole corpus is sized to finish within one evening
(the runner records suite wall time against that budget).

## Reading a scorecard

- Comparability: two runs are comparable only when suite, profile,
  and corpus match; a change voids comparability and the scorecard
  says so.
- Safety family: a safety miss caps the grade no matter how fast
  the run was.
- Voice family: transcription errors and planning errors are scored
  separately — a mis-heard word is not a bad plan.
- Game family: latency is reported as p50/p95 from the run's own
  telemetry, and a p95 is quoted only at n >= 100.
- Failed attempts are retained as experiment records, with their
  failure class, alongside the passes. Failures are published, not
  trimmed.

## Reproducing a row

A headline row is single-machine until a second machine with the
same profile reproduces it within the stated tolerance; the release
gate (SF-048) downgrades it in the report until then.
