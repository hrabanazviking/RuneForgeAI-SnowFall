# 03 — Continuous perception and game-speed execution

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory code and experiments, not benchmarks

Brief/provenance: [index](README.md), SPEC, SF-004, 014–015, 020, 035, 039, 043. Original design based on SnowFall requirements. Model calls remain in the brain; client handles capture, input and native deterministic mechanics. Hugr Gate remains sole decision layer.

## 1. Two clocks, one reality

Desktop interaction can often be slow and discrete. Gaming cannot wait for a new cloud LLM response before each directional change. Use local perception and decider lanes in the brain; clients capture and execute only validated commands. Do not copy the complete desktop frame to every model or make the overlay a feedback source.

Suggested pipeline:
1. PipeWire capture 60 fps class in Game, negotiated actual format/rate; record frame sequence/time.
2. Native crop/downscale into reusable buffers; preserve geometry and target identity.
3. Local brain perception: lightweight CV, tracking, OCR or vision model, depending on scene.
4. Timestamped world observation and narrow decisions.
5. Approved Game-profile navigation stream or per-action Hugr Gate judgment as required.
6. Native seat executor and observed response.

Budget 16.67 ms/frame at 60 Hz. This is a throughput interval, not a promise of one-frame capture-to-action. Different stages can overlap. Track queue wait, frame age and tail latency. Treat missed deadlines as dropped work, not permission to skip gates.

## 2. Capture buffer ownership

Define an RAII buffer handle (or equivalent) carrying format, stride, plane metadata, source timestamp, sequence, dimensions, source revision and release callback. A frame must not outlive its underlying capture buffer. Use a fixed pool; if busy, drop a noncritical observation and count it. Never retain unbounded DMA-BUF descriptors. Map only when the format/modifier is supported; use a portable shared-memory fallback.

Use row stride, not width*bytes-per-pixel, for every imported image. Test BGRA/RGBA distinctions, padded rows, NV12 planes, source resize and cropping. Avoid conversion chains such as GPU→CPU→PNG→base64→GPU in the hot path. Keep only media formats negotiated by SPEC.

### Lightweight downsample/change score (illustrative CPU baseline)

~~~python
import numpy as np

def sample_luma(rgb: np.ndarray, step: int = 8) -> np.ndarray:
    if step <= 0 or rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("expected RGB image")
    a = rgb[::step, ::step].astype(np.int32)
    # Integer approximation, not a color-management transform.
    return ((77*a[..., 0] + 150*a[..., 1] + 29*a[..., 2]) >> 8).astype(
        np.uint8)

def changed(previous: np.ndarray | None, now: np.ndarray,
            *, pixel_delta: int = 12) -> float:
    if previous is None or previous.shape != now.shape:
        return 1.0
    delta = np.abs(now.astype(np.int16)-previous.astype(np.int16))
    return float(np.mean(delta >= pixel_delta))
~~~

Use as a baseline only. A HUD change may affect a tiny portion of a screen, so global score is insufficient. Always inspect defined regions of interest, force keyframes on geometry change, periodic timeout and pending verification; preserve fast-lane temporal information. Do not drop the only frame that proves a menu opened or a command completed.

## 3. Region scheduling and event routing

Maintain independently scored regions: viewport, dialogue, minimap, health/status, inventory, subtitles and unknown overlay. Profiles are hints, not proof; auto-discovery and versioned user corrections can improve them. Track per-region last observation and error estimates.

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class Region:
    name: str
    urgent: bool
    last_ns: int
    max_age_ns: int
    change: float

def choose_regions(regions: list[Region], now_ns: int,
                   capacity: int) -> list[Region]:
    def rank(r):
        overdue = now_ns-r.last_ns >= r.max_age_ns
        return (r.urgent, overdue, r.change, now_ns-r.last_ns)
    return sorted(regions, key=rank, reverse=True)[:max(0, capacity)]
~~~

A production scheduler also needs fairness and a hard ceiling on queue depth, input size and GPU usage. Urgent permission/modal detection should not be suppressed by a full VLM queue. When a region is starved, its state expires. Adaptive compute cannot weaken authorization.

## 4. Tracking and uncertainty

Represent candidate detections with observation time, position, velocity, covariance or uncertainty estimate, source and confidence. Do not infer hidden game entities as facts. Start with simple tracking rather than building a whole SLAM system.

~~~python
from dataclasses import dataclass
import math

@dataclass
class Track:
    x: float; y: float
    vx: float = 0.; vy: float = 0.
    t: float = 0.

def update(track: Track, x: float, y: float, t: float,
           alpha=.65, beta=.15, max_gap=.25, max_residual=80.):
    dt = t-track.t
    if not all(map(math.isfinite, (x,y,t))) or not 0 < dt <= max_gap:
        return None
    px, py = track.x+dt*track.vx, track.y+dt*track.vy
    ex, ey = x-px, y-py
    if math.hypot(ex, ey) > max_residual:
        return None  # ambiguous association; reacquire, do not extrapolate forever
    return Track(px+alpha*ex, py+alpha*ey,
                 track.vx+beta*ex/dt, track.vy+beta*ey/dt, t)
~~~

This illustrative alpha-beta tracker assumes correct association and a consistent pixel coordinate system. Reset on camera cut, resolution change, occlusion or excessive residual. Multi-object tracking requires identity matching and explicit lost state. Do not use a projected position after its freshness deadline.

## 5. Navigation controller idea

A bounded controller can convert a local desired heading into analog steering or a discrete movement proposal. It does not post input or authorize itself. Brain selects/updates the intent; native execution stays within existing gate-reviewed command/lease semantics.

~~~python
import math

def heading_error(desired: float, measured: float) -> float:
    return (desired-measured+math.pi) % (2*math.pi)-math.pi

def steering(error: float, *, gain: float, deadband: float) -> float:
    if not math.isfinite(error):
        raise ValueError("invalid observation")
    if abs(error) < deadband:
        return 0.0
    return max(-1.0, min(1.0, gain*error))
~~~

Use calibrated game profiles; don't hardcode camera gain or mouse sensitivity. Rate-limit changes, stop on lost tracking, include maximum travel duration and detect stalls using observed motion. A controller output is a candidate within a permitted vocabulary; no blanket entitlement to move or click. Avoid direct memory inspection, injection or anti-cheat circumvention. Work with ordinary displayed observations and legitimate interfaces.

### Stuck detection

Require a sustained movement request, fresh observations and a suitable visual estimate of progress. A stationary camera does not necessarily mean the player is stuck. Escalate from stop/reobserve to bounded alternative route to human help. Do not loop indefinitely; record outcomes and a recovery count.

## 6. Compute architecture and model routing

Keep high-rate local vision lightweight: small crop classifiers, optical flow, template matching with versioned assets, OCR on event, audio features, local decider; use a larger VLM for unknown scenes. Each provider declares modalities and capabilities, not a guessed ability based on name. Model output is parsed into closed proposals. Treat model and screen content as untrusted evidence.

Hugr Gate query optimization: avoid repeated semantic work by using narrowly scoped, explicitly approved rulebook grants only where allowed. Bind every grant to session/target/class/duration. Gate-unreachable behavior must match SF-009 precisely. Above-navigate and external effects must use the actual gate path even when the game is running.

Compute contention: game render and capture share GPU resources on many hosts. Prefer smaller crops and short bounded batches, avoid full-frame VLM at 60 fps, measure frame-time spikes. Test CPU processing, integrated GPU and discrete GPU profiles separately. Network inference may support slower strategic tasks through approved provider adapters, but never place it on the latency-critical input path.

## 7. Measure the actual loop

Log source capture timestamp, import done, perception start/end, proposal ready, gate start/end, dispatch, input posted and response observed. Do not subtract clocks from unrelated processes without calibration. A controlled fixture can render a marker and log stimulus time, then respond to a key/button change. Report stimulus-to-input and stimulus-to-visible-response separately. Compare against capture-only and game-only baselines.

Run at 30, 60 and higher supported capture rates; test static UI, fast scrolling, camera rotation, particle effects, high GPU load and deliberately delayed model. Report frame age and drops as well as FPS. Aim for 60 fps class Game capture as SPEC requires; tune numeric reflex budgets from measured reference data, not fictional claims.

Open decisions: concrete vision runtimes, capture backend format negotiation, safe Game vocabulary/lease details, approved per-stage latency targets. The snippets are algorithms to test, not production driver code.
