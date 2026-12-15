# 09 — Finding the real bottlenecks in the Game fast lane

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory experiment plan; no measured results

Behaviour brief/provenance: [advanced briefs](ADVANCED_BRIEFS.md). SnowFall SPEC/ROADMAP, especially SF-015, 035, 039, 040, 043. Original examples. No new authority, protocol fields or runtime dependency approved.

## 1. A frame-rate target is not a response-time guarantee

A pipeline may capture 60 frames per second while acting on frames several hundred milliseconds old. Conversely, a low-throughput but fresh event-driven detector may respond faster than an overloaded VLM. Measure both throughput and age. For Game, preserve the 60 fps-class capture objective and the real fast-paced Steam proof. Preserve p95 stop-to-halt under 100 ms and 200 ms hard ceiling from SPEC.

Measure three independent paths:
- Stimulus to observed input posting.
- Stimulus to visible response in game.
- Human interrupt to final neutral input / halt.

Never hide Hugr Gate wait inside another stage or treat a timeout as approval. Record the actual permitted fast-lane route and per-action verdict where required.

## 2. Trace spans and clock domains

Use monotonic nanoseconds internally when feasible. Across processes on the same machine verify clock identity. Across hosts estimate offset and uncertainty from repeated exchanges; do not assume monotonic epochs match.

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class Span:
    name: str
    start_ns: int
    end_ns: int
    domain: str

def duration_ms(s: Span) -> float:
    if s.end_ns < s.start_ns:
        raise ValueError("negative duration")
    return (s.end_ns-s.start_ns)/1e6

def frame_age_ms(capture_ns: int, action_ns: int,
                 capture_domain: str, action_domain: str):
    if capture_domain != action_domain:
        return None  # require calibrated translation, never fake a number
    if action_ns < capture_ns:
        raise ValueError("invalid clock ordering")
    return (action_ns-capture_ns)/1e6
~~~

Overlapping spans cannot simply be summed into elapsed time. Report queue delay, active work, end-to-end wall duration and critical path separately. Sample normal traces if necessary, but retain all interruption failures and aggregate counters. Default traces must not include images, audio, sensitive text or raw model prompts.

## 3. Deadline-driven scheduling

Do not queue work indefinitely. High-rate perception may use newest-frame-wins, while reliable control events and confirmation outcomes require ordered delivery. Never drop a mandatory control event to improve benchmark numbers.

A small planning utility can determine whether a speculative perception job is likely to finish while its evidence is still useful.

~~~python
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Job:
    captured_ns: int
    deadline_ns: int
    estimated_p95_ms: float

def worth_starting(job: Job, now_ns: int, reserved_ms: float) -> bool:
    if not all(isfinite(v) and v >= 0 for v in
               (job.estimated_p95_ms, reserved_ms)):
        return False
    if now_ns < job.captured_ns or now_ns >= job.deadline_ns:
        return False
    return now_ns + (job.estimated_p95_ms+reserved_ms)*1e6 < job.deadline_ns
~~~

This is a heuristic for optional computation, not a prediction guarantee or authorization. Reserve time for required gate and execution stages, re-check evidence at dispatch, and cancel stale results. If required work cannot meet its deadline, pause/reobserve or report degraded performance rather than circumventing checks.

## 4. Resource contention experiments

Run on an explicitly documented reference machine, with consistent resolution, game settings, driver, compositor, power profile and test scenario. Use the same scene or deterministic fixture seed for comparisons.

| Run | Game | Capture | Vision | Planner | Voice |
|---|---|---|---|---|---|
| A | yes | no | no | no | no |
| B | yes | yes | no | no | no |
| C | yes | yes | lightweight | no | no |
| D | yes | yes | lightweight | local tactical | no |
| E | yes | yes | lightweight + keyframes | full local brain | no |
| F | yes | yes | same as E | same as E | yes |

A–C are isolated measurement configurations, not live acting modes. Any run that posts input must use the real negotiated Game authority and gate path. Run repeated trials, alternate order when possible, report thermal state and compare warm steady-state behavior. No synthetic input into an unauthorized game.

The paired differences can suggest where to investigate: capture overhead, conversions, perception queue, inference contention, audio processing. They do not automatically isolate cause if clocks, thermal throttling or scene complexity differ.

For shared-memory APUs, watch bandwidth contention and allocator pressure, not just advertised capacity. For discrete GPUs, monitor VRAM pressure and avoid gratuitous transfers. A separate authorized local-network inference host may help slower planning, but the reflex/stop path must not depend on an unreliable network. No remote desktop service is required.

## 5. Correct benchmark reporting

~~~python
import math

def percentile(values, p):
    if not 0 < p <= 1:
        raise ValueError("percentile")
    a = sorted(values)
    if any(not math.isfinite(x) or x < 0 for x in a):
        raise ValueError("invalid data")
    return a[math.ceil(p*len(a))-1] if a else None

def report(expected: int, measured: list[float], ceiling: float):
    if expected < len(measured):
        raise ValueError("more measurements than trials")
    p95 = percentile(measured, .95)
    return {
        "expected_trials": expected,
        "measured_trials": len(measured),
        "missing_trials": expected-len(measured),
        "p95_ms": p95,
        "p99_ms": percentile(measured,.99),
        "max_ms": max(measured, default=None),
        "ceiling_failures": sum(x > ceiling for x in measured),
    }
~~~

Use the official hard ceiling convention and include misses as failures for acceptance. For game frame times report p50/p95/p99, not merely average FPS. For capture report actual source frames, dropped frames, accepted frames and distribution of age. For inference report queue time, time to usable proposal and rate of stale results. Publish scenario duration and sample count.

## 6. Performance tuning order

1. Establish baseline and trace coverage.
2. Remove unnecessary copies and conversions.
3. Bound queues and worker concurrency.
4. Optimize frequently used lightweight perception.
5. Reduce model calls through evidence-triggered scheduling.
6. Evaluate runtime/provider alternatives with identical workload.
7. Calibrate specific controller cadence only after stop and freshness are proved.

Never begin by rewriting the entire brain in a faster language without evidence of the bottleneck. Never shrink model inputs blindly until important HUD changes are lost. Never relax the gate, target scope or stop semantics to improve latency.

If capture-to-action is fast in a fixture but poor in an actual game, inspect compositor buffering, fullscreen capture path, frame source timing, GPU contention and game-side input processing. A microbenchmark cannot replace SF-043.

## 7. Suggested output artifact

For each run publish sanitized JSON/CSV with environment, scenario revision, commit, capture backend, model versions and quantization, trace definition, outcome counts, percentile results and failures. Include raw numeric samples or sufficient histograms where privacy permits. Document instrumentation overhead and clock uncertainty. Compare actual results to SPEC and state the limitations.

Open questions: reference host(s), precise Game frame-to-action threshold, profiling stack, permitted hardware tools, authoritative timing record mapping. These notes provide a way to measure, not a claim that the system meets any target.
