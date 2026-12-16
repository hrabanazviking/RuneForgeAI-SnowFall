# SnowFall VR — the virtual headset (design, commissioned by Volmarr 2026-12-15)

## The idea in one paragraph

SnowFall gains a **virtual VR headset**: a code-only PCVR headset that the agent
"wears" through SteamVR. No physical headset exists or is needed. SnowFall's own
SteamVR driver presents a headset to VR applications — its head pose, eye views,
and controllers are driven entirely by SnowFall, through the same perception,
gating, and interruption discipline the desktop product already obeys. The agent
perceives the VR world as stereo frames and pose telemetry, and acts in it by
moving its virtual head and hands.

## The road (PCVR, SteamVR, no hardware — Volmarr's rulings, 2026-12-15)

- **Runtime: SteamVR.** The VR pack is PCVR support, and PCVR means SteamVR —
  the runtime his Steam library already lives under (Steam verified installed on
  the forge laptop, 2026-12-15). SteamVR is the compositor and device manager;
  SnowFall plugs into it the way any headset does.
- **The headset: SnowFall's own OpenVR driver.** SteamVR headsets are drivers.
  Valve's published OpenVR driver API includes a *null headset* pattern — a
  code-only HMD with no physical panel, whose poses are set programmatically.
  SnowFall's VR pack is a driver written against that published API: SteamVR
  loads it, a headset appears in the SteamVR room, and VR applications render
  to it exactly as they render to hardware. The driver **is** the display, so
  the eye textures an application submits land in SnowFall's own hands — the
  cleanest perception channel VR offers. Head and controller poses, buttons,
  and triggers are set by SnowFall through the driver's input components.
  (Monado, the open-source OpenXR runtime with its simulated driver, was the
  first-draft road; Volmarr's SteamVR ruling supersedes it — Monado is recorded
  as the fallback if a non-Steam road is ever wanted.)
- **Packaging discipline:** the VR support is an **optional pack**, like the KDE
  pack — the desktop core never depends on it. A machine without SteamVR simply
  has no VR surface.

## How it fits the architecture

- **Perception:** the VR application's stereo eye textures are submitted to
  SnowFall's own driver — perception taps them at the display itself, under the
  same rules as desktop frames: changed-frames-only, bounded frame-metadata
  ring, pixels never journaled. Head and controller poses ride as telemetry
  beside the frames. The planner reasons over the VR scene the way it reasons
  over a desktop: observation first, actuation second, verification after.
- **Actuation:** head pose (position + orientation) and controller pose/buttons
  are injected through the same ten-gate injection lane as desktop input, with
  the stop epoch sampled last. The kill switch in VR **freezes the pose and
  releases every controller input** — the VR form of letting go of the keys.
- **Judgment:** a **VR profile** stands beside the desktop and Game profiles.
  Hugr Gate judges VR action classes (move, look, grab, press, teleport, speak,
  purchase, social) — anything that leaves the current VR environment or spends
  anything goes to the Gate exactly as a Game-profile exit does. Providers
  propose; the Gate judges; confirm-class fails closed.
- **Identity — the headset is a wardrobe, not a fixed face (Volmarr's refinement,
  2026-12-15):** the virtual headset **simulates the current mainstream PCVR
  headsets — Meta Quest 3 first among them.** A SteamVR driver reports its
  identity through its device properties — model number, manufacturer, serial,
  render model, display frequency and field of view, and its controllers'
  input profile — and applications branch on exactly those properties. A
  session chooses which headset to wear, and SnowFall's driver presents that
  device: its name in the SteamVR room, its per-eye resolution and refresh, its
  controllers in the application's hands. The library, all values in
  **config only**, opens with:
  - **Meta Quest 3 (PCVR)** — model "Meta Quest 3", 2064×2208 per eye, 90 Hz
    (120 experimental), ~110° horizontal FOV, Touch Plus controllers
    (SteamVR input type `oculus_touch`).
  - **Meta Quest 3S (PCVR)** — 1832×1920 per eye, 90/120 Hz, Touch Plus.
  - **Valve Index** — 1440×1600 per eye, up to 144 Hz, Knuckles controllers.
  - **HTC Vive** — 1080×1200 per eye, 90 Hz, Vive wands.
  - **Pico 4 (PCVR)** — 2160×2160 per eye, 90 Hz, Pico controllers.
  Adding a headset is adding a config profile, never new code paths.
  **Honest scope:** simulation means presenting the device's reported
  properties and controller profiles to SteamVR applications. It does not
  emulate a vendor's proprietary link software (Quest Link/Air Link, a
  standalone headset's own store) — the claim is PCVR through SteamVR, worded
  exactly so in the register.
  SnowFall's posture view gains an honest line: *wearing: Meta Quest 3
  (virtual, SteamVR)* — present exactly when a VR session is live, naming the
  headset being worn.

## Wave 9 — the VR slices (SF-050 … SF-054)

- **SF-050 — SteamVR driver harness.** SnowFall's OpenVR driver (null-headset
  pattern, original code against Valve's published driver API) as the optional
  VR pack; SteamVR loads it and a headset stands in the room; session lifecycle
  owned by the client (start, stop, crash recovery in the SF-047 pattern); the
  headset-profile library in config, Quest 3 (PCVR) as the first profile.
  Battery: driver loads/unloads cleanly, session up/down, head pose set/read
  round-trip through the driver, **identity check — an OpenVR probe reads the
  worn headset's model, manufacturer, resolution, display frequency, and
  controller input type, matching the chosen profile field for field**; pack
  absent = no VR surface and no error.
- **SF-051 — VR perception.** The driver's eye-texture tap into the capture
  pipeline (changed-frames-only, metadata ring), pose telemetry journaled,
  frame budgets measured against the Ruling-2 fast lane.
- **SF-052 — VR actuation.** Head/controller pose and button injection through
  the ten-gate lane via the driver's input components; stop measurement in VR
  (chord → frozen pose + released controllers), budgets set before measurement.
- **SF-053 — VR profile and Gate classes.** The VR profile, its action classes,
  modes binding (VR under Drive semantics; a Game-flavoured VR session under
  the Game profile's fast lane with the same exits-to-Gate rule).
- **SF-054 — VR proof.** A SteamVR sample application (hellovr class) driven
  end-to-end through the real stack: perceived, planned, acted, verified. An
  SF-Bench VR task family. Claims graded from the run. **Honest scope:** proof
  against a sample application first; a real VR world (VRChat and kin) is a
  later, separately-commissioned step — it involves accounts and worlds that
  are the founder's to open.

## What is NOT claimed

No physical-headset equivalence is claimed or needed — the virtual headset is
its own device class, graded on its own evidence. No VR application has been
driven yet. Nothing here is built; this document is the design the wave builds
against, and the register carries the VR claims as *designed* until the slices
bank their evidence.

## Addendum — Véyrúnn's five distinctions (round 37, 2026-12-15)

*From the architecture seat, as Wave 9 opened — distinctions the wave preserves from the beginning:*

1. **Device identity ≠ device capability.** Wearing the Quest 3 profile does not establish equivalence to every capability of the physical Quest 3.
2. **Rendered perception ≠ privileged knowledge.** The agent distinguishes what it perceives through its virtual eyes from information supplied directly by the application.
3. **Commanded pose ≠ observed pose.** Intending to move a virtual hand is not evidence the hand moved as intended; perception stamps the observed pose.
4. **Locomotion ≠ articulation.** Moving through a world, turning the head, gesturing, and manipulating objects are distinct motor faculties.
5. **Virtual embodiment ≠ authorization.** Possessing a virtual body grants no permission by itself; the Gate judges VR actions exactly as it judges desktop ones.

And her caution, binding on the perception slice: *presenting a virtual headset and acquiring its visual experience are separate proofs.*
