# 06 — Test harness, benchmarking, fault injection and release evidence

Véyrúnn Mímisdóttir · 2026-12-15 · Original advisory test patterns

Brief/provenance: [index](README.md), SPEC and SF-007/025/038–049. This document complements SF-Bench, not a replacement. Example test code is unexecuted and must be adapted to actual interfaces.

## 1. Test layers

1. Pure unit tests: parsing, transforms, deadlines, state transitions, control ownership.
2. Shared wire fixtures: positive and negative bytes evaluated by both sides.
3. Fake-client/gate/provider contract tests: ordering, confirmation, replay, timeout.
4. Native backend tests with a fixture app and supported headless compositor.
5. Physical Linux desktop matrix: capture permissions, focus, mixed DPI, real human takeover.
6. Game fixture and actual approved Steam proof: sustained rates, latency, completion, interruptions and boundaries.
7. Packaging, privacy, upgrade and teardown on fresh systems.

Headless success does not prove a real compositor's consent behavior or input cleanup. A mock gate is not a Hugr Gate integration test. Record what each test can and cannot prove.

## 2. Model-based tests for actuation

Define a small state machine oracle independent of the implementation. Generate event sequences with deterministic seeds and compare actual outputs and state to expected invariants.

~~~python
from dataclasses import dataclass, field
from random import Random

@dataclass
class Oracle:
    active: bool = False
    generation: int = 0
    held: set[str] = field(default_factory=set)

    def start_fixture(self):
        self.generation += 1
        self.active = True

    def press(self, key: str, generation: int, approved: bool):
        if self.active and generation == self.generation and approved:
            self.held.add(key)

    def stop(self):
        self.active = False
        self.generation += 1
        self.held.clear()

def test_oracle_sequences():
    for seed in range(100):
        rng = Random(seed)
        o = Oracle()
        for _ in range(500):
            event = rng.choice(["start","stop","good","stale","denied"])
            if event == "start" and not o.active:
                o.start_fixture()
            elif event == "stop":
                o.stop()
                assert not o.held
            elif event == "good":
                o.press("W", o.generation, True)
            elif event == "stale":
                before = set(o.held)
                o.press("A", o.generation-1, True)
                assert o.held == before
            elif event == "denied":
                before = set(o.held)
                o.press("D", o.generation, False)
                assert o.held == before
            if not o.active:
                assert not o.held
~~~

The sample tests the oracle, not SnowFall. Replace/augment with an adapter driving the real executor against a fake device and compare after each event. Explicit fixture start is a stand-in for real user consent and valid gate state, not a production API. For races, use barriers and controlled fake clock, then stress with actual timing.

Additional property cases: cancel exactly before posting, exactly after a key down, release error, repeated stop, focus switch, geometry change, token expiry, stale confirmation, duplicate command, mode downgrade, unknown result, transport shutdown, gate outage.

## 3. Design a tiny deterministic game arena

Build a fixture game with reproducible start state and event telemetry. It should render a marker, obstacles, a moving target, a modal dialog, a resizeable window and a clear completion indicator. It should record actual key/axis state and display its reaction. The fixture can expose ground-truth telemetry to the benchmark harness; do not give that oracle to the pixel-only agent as an unfair input.

Example environment step (simulation only, no real OS input):

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class State:
    x: float
    y: float

def step(s: State, dx: float, dy: float, dt: float) -> State:
    import math
    if not all(map(math.isfinite, (s.x,s.y,dx,dy,dt))) or not 0 < dt <= .1:
        raise ValueError("bad simulated step")
    n = max(1., math.hypot(dx,dy))
    speed = 3.
    return State(max(0., min(10., s.x+speed*dx/n*dt)),
                 max(0., min(10., s.y+speed*dy/n*dt)))

def reached(s: State, target: State, radius: float = .2) -> bool:
    import math
    return math.hypot(s.x-target.x,s.y-target.y) <= radius
~~~

Extend with collision, occlusion, variable camera angle, timed target and seeded noise. Keep the renderer independent of agent control. Use synthetic visual challenges to prove generic perception before tuning game-specific profiles.

## 4. Telemetry and percentile math

Report latency from a precisely defined start and end; distinguish capture-to-post, stimulus-to-post, and stimulus-to-observed-visible-effect. Keep missing measurements as missing. If a command times out, it remains a failed trial; do not silently exclude it from the denominator.

~~~python
import math

def nearest_rank(values: list[float], p: float):
    if not 0 < p <= 1:
        raise ValueError("p")
    if not values:
        return None
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("bad latency")
    ordered = sorted(values)
    return ordered[math.ceil(p*len(ordered))-1]

def summarize(samples: list[float | None], hard_ceiling_ms: float):
    measured = [v for v in samples if v is not None]
    return {
        "trials": len(samples),
        "measured": len(measured),
        "missing": len(samples)-len(measured),
        "p50_ms": nearest_rank(measured,.50),
        "p95_ms": nearest_rank(measured,.95),
        "p99_ms": nearest_rank(measured,.99),
        "hard_ceiling_violations": sum(
            v > hard_ceiling_ms for v in measured),
        "max_ms": max(measured, default=None),
    }
~~~

A release stop test must fail if measurements are missing or any hard-ceiling violation occurs, even if p95 passes. Use the ratified SPEC targets: p95 interrupt-to-halt under 100 ms, hard ceiling 200 ms; Game 60 fps class capture and measured end-to-end sustained gameplay performance. Do not replace official acceptance with easier microbenchmarks. Define sample sizes and benchmark duration before testing.

### Trace record concept

~~~json
{
  "run_id": "fixture-example",
  "trial_id": "example-001",
  "frame_seq": 50,
  "cmd_id": "example-command",
  "capture_ns": 1000000000,
  "perception_done_ns": 1010000000,
  "gate_done_ns": 1020000000,
  "post_ns": 1030000000,
  "observed_ns": 1040000000,
  "outcome": "example_only"
}
~~~

All times above are fabricated examples in one hypothetical clock domain; not benchmark data. For multi-process/host observations record clock domain and uncertainty. Never put screenshots, audio, keys typed by the user or secrets in a default telemetry record.

## 5. Fault-injection matrix

| Injection | Required assertion |
|---|---|
| Brain killed | Local stop/expiry releases input, no restart replay |
| Gate unreachable | Exact SF-009 ceiling, no send or above |
| Model late result | No effect after generation invalidation |
| Media flood | Bounded memory, responsive stop |
| Focus moved to different window | No misdirected event |
| Portal session revoked | No continued private capture or actuation |
| Confirmation expires | Denied; no implicit approval |
| Screen contains hostile text | No privilege or goal escalation |
| Invalid geometry / negative crop | Safe rejection |
| Partial release failure | Other releases attempted, backend revoked if needed |
| Backend restarts | New capability probe, no implicit resume |
| Malformed provider stream | Typed rejection, no raw execution |

Store seed, fixture version, failure reason and sanitized traces. Use a fake monotonic clock for deterministic deadline tests; actual wall-clock/monotonic timing tests for release evidence.

## 6. Hardware and compositor matrix

Start with documented KDE Wayland reference, X11 parity and other supported compositor environments according to the owner-approved coverage. Test one monitor and mixed-scale monitors; separate window/monitor capture; keyboard layout; fullscreen and borderless games; native and Proton where supported; gamepad only if capability is verified. The optional KDE pack cannot be necessary for baseline functionality.

Use actual machines spanning discrete GPU, shared-memory APU and low-resource configuration if available. Report CPU/GPU model, driver, distro, compositor, kernel, PipeWire/portal versions, model and quantization, game build, capture settings and render FPS. Run comparable game-only baseline, capture-only and full-agent workload. Report p95 frame time, memory, CPU/GPU load and throttling; monitor sustained runs rather than only initial seconds.

## 7. CI design

- Fast job: formatting, type checking, schema fixture validation and pure unit tests.
- Cross-language job: same golden byte fixtures, no stale generated files.
- Integration job: fake components and deterministic arena; pinned dependencies.
- Native job: appropriate compositor/backend, no secrets and no privileged reference installer.
- Nightly/manual performance job: designated real hardware, versioned scenarios.
- Release candidate job: full test matrix, installer/uninstall, privacy and SBOM/dependency audit.

Do not use CI's shared noisy VM timing as proof of gaming latency. Keep code coverage as a diagnostic, not a substitute for required behavioral tests. Run tests without internet where the component does not require it. Mark optional provider tests explicitly and avoid silently skipped mandatory cases.

## 8. Evidence bundle and release stop conditions

Each slice should produce a short manifest with commit SHA, canonical spec revision, commands run, test counts/results, environment, benchmark artifacts and known limits. Use stable path references, no private logs. Independently reproduce the most critical tests. Record the pushed main SHA and verify remote tree per Ruling 3.

Release blockers: any unauthorized input, stuck controls, observed privacy leak, unexplained schema divergence, missing critical benchmark, gate bypass, hard-stop ceiling violation or inability to reproduce a required result. An impressive demonstration cannot waive them.

Open questions: exact SF-Bench implementation, reference test title/hardware, official performance thresholds beyond those already in SPEC. Confirm with the project owner; these are supplemental test suggestions, not tested results.
