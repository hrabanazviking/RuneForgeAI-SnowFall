# 02 — Native Linux actuator, interruption and owned controls

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory reference code, untested

Brief/provenance: [index](README.md), SPEC, SF-021–023, 032, 035, 040. Original internal design examples; Rust is illustrative, not an owner decision. No upstream source consulted.

## 1. The native boundary

Only the client may drive the seat. The brain must not receive raw input device file descriptors, run privileged tools, or manipulate the compositor directly. Gate authorization and the client's current mode, verified target and operating-system grant all have to agree. Game inherits the Drive seat path. Do not use a generic shell command as an action.

Separate adapters for portal/libei, X11, accessibility semantic input and the optional authorized controller backend. Probe actual abilities per session; do not declare all Wayland compositors equivalent. An unsupported backend should give a clear reason and remain in a usable non-acting mode. The reference install remains unprivileged; no hidden setuid helper or persistent service.

## 2. Resource ownership and cancellation

The safest abstraction is an exclusive actuator actor with one serialized owner for physical side effects, plus a high-priority stop signal that never waits behind normal work. The actor's normal queue is bounded; sustained control proposals replace older equivalent proposals only where the approved contract permits.

Keep generation, current target, focus, mode, grant and stop state in native authority. Do not let a background model check and then queue an unchecked event: re-check immediately before the actual OS call. Avoid blocking backend calls on the stop path. If a backend call can block, design around bounded nonblocking calls or session revocation; test that revocation works. Merely calling an atomic flag a kill switch does not make it one.

### Internal example: session invalidation

~~~rust
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

pub struct StopLatch {
    generation: AtomicU64,
    stopped: AtomicBool,
}

impl StopLatch {
    pub fn new() -> Self {
        Self {
            generation: AtomicU64::new(1),
            stopped: AtomicBool::new(true),
        }
    }
    pub fn trip(&self) {
        self.stopped.store(true, Ordering::SeqCst);
        self.generation.fetch_add(1, Ordering::SeqCst);
    }
    pub fn valid(&self, generation: u64) -> bool {
        !self.stopped.load(Ordering::SeqCst)
            && self.generation.load(Ordering::SeqCst) == generation
    }
}
~~~

This deliberately omits rearming: only a serialized, explicitly human-authorized new state transition can rearm; use the actual session state machine. The latch does not by itself make check-plus-input atomic. The actor must prioritize stop, invalidate pending work and release controls; validate bounded time from a trip occurring just before an OS call. Avoid performing synchronous logging inside this path.

### Owned control ledger

~~~rust
use std::collections::BTreeSet;

#[derive(Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Debug)]
pub enum Held {
    Key(u16),
    MouseButton(u16),
    PadButton(u16),
}

pub trait Output {
    type Error;
    fn down(&mut self, c: Held) -> Result<(), Self::Error>;
    fn up(&mut self, c: Held) -> Result<(), Self::Error>;
    fn neutralize_axes(&mut self) -> Result<(), Self::Error>;
}

#[derive(Default)]
pub struct Ledger {
    owned: BTreeSet<Held>,
}

impl Ledger {
    // Call only from the serialized executor after all checks.
    pub fn press<B: Output>(&mut self, out: &mut B, c: Held)
        -> Result<(), B::Error>
    {
        if self.owned.insert(c) {
            // Keep the entry even on uncertain output failure.
            out.down(c)?;
        }
        Ok(())
    }

    pub fn release<B: Output>(&mut self, out: &mut B, c: Held)
        -> Result<(), B::Error>
    {
        if self.owned.contains(&c) {
            out.up(c)?;
            self.owned.remove(&c);
        }
        Ok(())
    }

    pub fn release_all<B: Output>(&mut self, out: &mut B)
        -> Vec<B::Error>
    {
        let mut errors = Vec::new();
        // Try every release, even if one fails.
        for c in self.owned.clone() {
            if let Err(e) = self.release(out, c) {
                errors.push(e);
            }
        }
        if let Err(e) = out.neutralize_axes() {
            errors.push(e);
        }
        errors
    }
}
~~~

This is a small illustration for a fake backend, not enough to guarantee that the human's own held keys are unaffected. A real backend must distinguish synthetic ownership, use device/session-specific semantics, verify release where possible and revoke/destroy the session when release fails. Test real physical keys held during takeover; never synthesize an up for a human-only press. If the backend cannot provide safe ownership, disable sustained controls. Releasing a vanished virtual device may differ from release on a shared seat.

Do not allow model-specified arbitrary numeric codes. Resolve closed, negotiated commands to a supported key/button mapping. Enforce safe bounds on repeat count, text length, axes, move delta and maximum hold duration in the native actuator.

## 3. Short leases for continuous game input

A game does not require thousands of independent LLM calls. Under the approved Game session token and exact rulebook, a bounded eligible navigation intent may drive a stream of input samples. Nothing above navigate class or outside the allowed window gains permission through a navigation token.

Proposed internal lease record (requires spec review):

- Session and generation, bound game window, geometry/focus revision.
- Approved action or grant identity, allowed controls and action class.
- Monotonic expiry on client clock; maximum continuous duration and input cadence.
- Explicit dead-man heartbeat; update source and observation evidence.
- Cancel reason and release outcome.

The lease is not independently created by the client as a new authority. It is an execution representation of permission already granted by Hugr Gate, within the existing rulebook. Confirm expiry locally and use measured clock translation rather than comparing unrelated remote monotonic timestamps.

~~~text
each local motor tick:
    if stop_latched or heartbeat_expired or grant_expired:
        cancel pending; release owned inputs; return nonacting
    if target_changed or focus_not_verified or geometry_invalid:
        cancel pending; release owned inputs; pause
    desired = latest valid approved control state
    if none or outside grant scope:
        release owned inputs; pause or wait
    else:
        recheck generation and mode
        emit only required state transitions
~~~

Avoid alternating key-down/key-up every tick if a control is intended to be held. Build desired-state diff and send only changes; preserve true pulses and their minimum timing. Neutralize analog axes on stop, focus loss and expiry. Use a monotonic timer, not wall time; do not catch up missed ticks by bursting old events.

## 4. Geometry and focus

Create a per-frame immutable transform from capture pixels to the actual backend coordinate space. Inputs: capture source ID, crop/letterbox, display origin, scale, rotation, logical/physical distinction and generation. Test left-of-primary monitors, negative coordinates, mixed scales, 90/270 degree rotation and a moving window.

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class Affine:
    a: float; b: float; c: float
    d: float; e: float; f: float
    def point(self, x: float, y: float) -> tuple[float, float]:
        return (self.a*x + self.b*y + self.c,
                self.d*x + self.e*y + self.f)
~~~

A transform does not authorize coordinates. Verify finite values and target containment before and after mapping. Derive coefficients from negotiated backend metadata, not assumed DPI. Never clamp an out-of-window target onto the nearest clickable pixel; reject it. Relative game mouse motion must use the supported relative backend, not fake absolute movement on a captured cursor.

## 5. Wayland adapter lifecycle

Use the existing portal research and specification: request session, user picks allowed source, establish stream, negotiate input devices, monitor session closure, release all resources on failure. Async DBus responses are not synchronous success. Keep request tokens unique and listen for cancellation. If an OS portal does not support a controller, advertise no controller rather than attempt to bypass it.

X11 has different security and focus properties. Warn about broader desktop access and keep application-level target and mode checks. KDE enhancements remain optional; baseline must function without the KDE pack on supported environments.

## 6. Fault tests before real applications

| Fault | Expected behavior |
|---|---|
| Key held; human moves real mouse | Stop; owned controls released; no queued motion |
| Gate verdict arrives after stop | Rejected by generation/mode checks |
| Focus changes between plan and act | Recheck, pause; no wrong-window input |
| Brain process killed during hold | Lease/watchdog expiry; release |
| Client dies mid-axis | OS/session cleanup verified, backend disabled if unsafe |
| One release fails | Attempt remaining releases, revoke and surface failure |
| Capture permission withdrawn | No capture or input continuation |
| Disconnect and reconnect | New session; no replay or automatic resume |
| Overlay crashes | Stop policy per SPEC; no invisible uncontrolled action |
| Controller unplug/replug | New capability probe, explicit reauthorization as required |

Instrument trigger, latch, final posted input, release acknowledgments, observed neutral state and mode transition. The SPEC target is p95 under 100 ms, hard ceiling 200 ms; distinguish a requested release from observed neutral controls. Every failed trial remains in the report.

Open issues: chosen native language/backend, permitted virtual controller support, exact approved lease representation, stop signal integration. Use SF-021/022 and SF-040 to resolve them before hardware tests.
