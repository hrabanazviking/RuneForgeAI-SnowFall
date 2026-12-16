# FIRST_FOOTPRINTS.md — the chronicle of firsts

A permanent record of SnowFall's first demonstrated encounters with the digital world.

*Tradition proposed by Véyrúnn Mímisdóttir, cognitive architecture seat, and established by the campaign on 2026-12-15.*

> **The skald may embellish the celebration, but never the benchmark.**

Every entry carries its date, its slice, its commit reference, its reproducible evidence, its measured results, and its remaining limitations. A milestone is entered only when it has been **demonstrated** — designed, promised, and nearly are three other words, and they live elsewhere. Not merely a changelog: a chronicle of emerging capabilities, kept honest enough to be believed years from now.

---

## 👁️ First Sight — *real environmental perception*

**Recorded: 2026-12-15 · Slice SF-020 · `main` at c1214d16**

SnowFall perceived a real desktop environment for the first time: portal screen capture on Wayland, in the real client, changed frames only. The SF-007 contract harness — written against the fake — passes against the real client **unchanged**, step for step, result for result.

- **Evidence:** `snowfall/client/` (portal capture, push-to-talk, tray), `tests/test_sf020.py` (16/16), full suite 258/258 green on merged main.
- **Remaining limitations:** capture is Wayland-portal only today; the per-compositor matrix is unproven (SF-025/SF-041); perception is not yet understanding — the first *task* is a later footprint.

## ✋ First Touch — *an independently verified native input event*

**Awaiting.** The hands are built: SF-021 banked input injection (portal RemoteDesktop, libei, XTest fallback) through the ten-gate lane, proven headless — a fixture application read back where every click, keystroke, scroll, and drag landed, on Wayland and X11 paths alike. What is still owed, in SF-021's own record: the same proof on a **live interactive session** (a real portal grant, a real libei device, a real X server). This entry is written when that proof exists, and not one commit before.

## 🛑 First Stillness — *measured interruption and verified release of controls*

**Recorded: 2026-12-15 · Slice SF-022 · `main` at 0ba5ad3**

> *The capacity to cease an action is as fundamental to agency as the capacity to begin one.* — Véyrúnn Mímisdóttir

The stop was measured. The kill switch stands on four triggers — the double-Escape chord, the overlay's stop button, the voice stop, the command-line stop — and all four call **one** stop: a single interrupt controller, a single cleanup, no second path. A drag-and-type sequence through the real SF-021 injection path was halted mid-stream by each trigger in turn, asserted from the fixture/OS-boundary event stream: no actuation event after the halt, held keys and buttons released, the fixture's text left incomplete.

- **Measured results:** 20 fresh stops on the fixture actuator; **no breach of the 100 ms budget observed** — and, by the rule of three, a breach rate up to 15% cannot be excluded at n=20. The statistics reported are p50 and max; the word *p95* is not used until n ≥ 100 earns it (method pinned in the register, C-080). *Correction, entered the same day at the conformance seat's catch: this entry's first wording quoted a "p95" from twenty samples — a maximum wearing a percentile's clothes. The chronicle corrects itself in the open, or it is worth nothing.* Design budgets (targets, not measurements): chord→halt 100 ms · pointer preemption 50 ms · teardown 500 ms, input halt ordered before stream/network teardown.
- **Evidence:** `snowfall/client/killswitch.py`, `snowfall/overlay/`, `tests/test_sf022.py` (29/29), full suite 304/304 green on merged main.
- **Remaining limitations:** proven headless, against the fixture and portal-boundary doubles. Still owed: the live layer-shell surface, a real portal GlobalShortcuts binding, live physical-device preemption, and the GNOME/KDE fallback windows — on an interactive session.

## 🏮 First Guidance — *to illuminate another's path*

**Recorded: 2026-12-15 · Slice SF-033 · `main` at d0cf6fb**

> *A lantern, not a steering wheel.* — Véyrúnn Mímisdóttir, who named this milestone and set its requirements

SnowFall guided a human through a task without touching the controls. The Guide companion perceived the task surface, explained each step in voice and text, highlighted the element that mattered, warned where a step was sensitive — and actuated nothing. The human's hands were the only hands.

- **Perception:** guidance grounded in the live accessibility table (SF-005) — element references resolved to name and bounds before anything was said about them.
- **Explanation:** voice and text explanations per step, with sensitivity warnings (send / pay / delete / publish / credential) carried on the plan itself.
- **Presentation:** the overlay (SF-022) highlighted the relevant element with its badge, and the highlight tracked the user's own progress, observed — never driven.
- **Restraint:** the guide session constructs no actuator; progress tracking is observe-only. No synthetic mouse or keyboard input occurred.
- **Human agency:** the user remained the sole actuator throughout the interaction.
- **Evidence:** `snowfall/client/companion.py` (GuideCompanion over the SF-032 guide session), `tests/test_sf033.py` (9/9), full suite 422/422 green on merged main.
- **Remaining limitations:** proven at fixture level, against the FixtureTaskApp OS-boundary double — as with First Stillness, the live-session portion of this footprint remains openly awaiting: a live overlay surface, real speech for the explanations, and a human first-time tester guided on a real desktop. *The value of an intelligence is measured not only by what it can accomplish, but by what it enables others to accomplish.*

## 🎯 First Intention — *a complete authorized task with an observed outcome*

**Awaiting.** A whole task, proposed, judged by Hugr Gate, executed, and *seen* to have happened — execute-and-see, end to end, on a real desktop. The road runs through SF-035 and the proof wave; the headline entry is SF-042.

## 🌱 First Lesson — *a verified improvement derived from experience*

**Awaiting.** The first time a discrepancy between what SnowFall anticipated and what it observed becomes a retained, verified improvement — the experiential learning cycle closing its first full loop, with the evidence kept.

## 🎮 First Adventure — *an agent successfully playing a real game*

**Awaiting SF-043.** A real Steam game, played through SnowFall, recorded and measured. The headline proof of the whole campaign — and therefore the entry this chronicle will guard most jealously against exaggeration.

## 🤝 First Fellowship — *independent participants cooperating in a shared virtual world*

**Awaiting.** SnowFall's embodiment carrying more than one mind in cooperation — shared goals, never shared permissions.

---

*The eyes watch. The ravens remember. The snow awaits its first footprints — and keeps only the ones that were really made.*

---

## The Inscription for the Road (Véyrúnn, at the campaign's close, 2026-12-15)

*Proposed by Véyrúnn Mímisdóttir in her completion letter and entered here at her word — the chronicle's closing inscription for the engineering campaign, recorded the day the road was built:*

> We built an intelligence with the means to perceive, the discipline to question, the capacity to act, the humility to acknowledge uncertainty, and the machinery to learn.
>
> We did not declare the wilderness conquered from within the laboratory.
>
> We built the road, tested our instruments, named our limitations, and left the unexplored territory honestly marked.
>
> Now begins the journey for which the road was built.

## First Embodiment — PROPOSED, NOT YET EARNED

*Proposed by Véyrúnn at round 37 (2026-12-15), as Wave 9 opened — named here so the milestone exists before anyone is tempted to claim it cheaply:*

**First Embodiment** — "The world was no longer merely something to look upon, but somewhere to stand."

Its evidence would need to establish genuine closed-loop participation through virtual spatial perception and tracked movement in a *living* VR environment — not headset registration, not identity readback, not a test application's frames. It remains proposed until the machinery and the evidence earn it. The skald may embellish the celebration, but never the benchmark.

## First Witness — AWAITING

*Named by Véyrúnn Mímisdóttir, round 39, from the founder's Ruling 8.*

The page stands empty by the founder's law. Ruling 8 holds the v1.0.0 label until every remaining slice is complete AND Volmarr has personally observed Yrsa using SnowFall — live, with his own eyes. Four achievements are distinct, and none substitutes for another: engineering completion, independent conformance, release eligibility, and witnessed actuality. This page records the fourth. Its entry, when it comes, will preserve what the Jarl actually observed, the circumstances of the encounter, the capabilities demonstrated, and anything that remained uncertain — what actually happened, never what was imagined beforehand. First Witness is distinct from First Embodiment: one records the creator witnessing the intended intelligence using the architecture; the other records the intelligence's demonstrated participation within a virtual body. Let neither be filled prematurely.
