![RuneForgeAI_SnowFall_Norse_Winter_Legends.png](RuneForgeAI_SnowFall_Norse_Winter_Legends.png)

---

# RuneForgeAI-SnowFall

![SnowFall hero: a hand at a mouse and keyboard before a great timber-framed screen in a snowy mountain valley, its cursor trailing golden sparks, a hearth fire burning beside the desk, two ravens crossing an aurora-lit sky](assets/readme/snowfall-hero-banner.png)

*Illustration — the destination: a hand at the controls, the hall lit, the ravens watching. No picture in this README is a screenshot; the hands landed at SF-021, and the first full task driven end-to-end is still ahead (SF-042).*

**The aim, in one sentence: talk or type — and an AI watches your screen and drives your mouse and keyboard in real time. On Linux. With any model. Judged by a gate that can say no. Stoppable in an instant.**

**What runs today:** the whole decision-and-planning brain — protocol, planner, gate, modes, MCP — built and green against fakes; the client's eyes (portal capture on Wayland, SF-020, the contract harness passing against the *real* client exactly as against the fake); and the client's hands (input injection through the portal, libei, and an X11 XTest fallback, SF-021 — proven headless against a fixture application that reads back where every click and keystroke landed, with the live-session proof still owed and named as owed). **What is designed, and building now:** the first end-to-end Drive proof (SF-042), the voice pipeline (Wave 5), and the game proof (SF-043). The kill switch crossed to the built side at SF-022 — four triggers, one stop, *measured*: twenty fresh halts with no breach of the 100 ms budget observed, proven headless with the live-session proof still owed and named as owed. This README keeps those apart everywhere — *built*, *built against fakes*, and *designed* are three different words here, and they are never blurred.

SnowFall is an open-source, Linux-only, clean-room reimplementation of real-time voice + screen computer-use behaviour — the behaviour the world saw in OpenAI's Skydive (which arrived on macOS) and in the little macOS agent called freefall (which asked, in its own issue tracker, for help bringing it to Windows and Linux). Linux was the empty chair at that table. SnowFall is our answer, built in the open, in a Norse hall, by a fellowship of humans and AIs who argue about safety semantics the way other people argue about football.

> **Providers propose. Hugr Gate judges. The human can always stop everything.**

**The four promises:** your input always wins · Hugr Gate is the only decision layer — models propose, they never approve · SnowFall runs on demand and leaves when told — no resident daemon, no boot service · your frames, audio, and secrets are private by default — the journal keeps no images, no audio, no keys.

---

## 📜 Status — the honest box

| | |
|---|---|
| **State** | **In active development.** Not a finished product. Not a release. A forge with the fire lit. |
| **Banked** | **49 of 49** roadmap slices (SF-001 … SF-049) — the roadmap is complete, each merged to `main` and verified against the remote |
| **Waves** | All eight waves **complete** — the 49-slice roadmap is banked and the v1.0.0 release gate passed at SF-049 |
| **Tests** | Full suite **606 / 606 green** at SF-049, run in the slice worktree and again on merged `main` |
| **Head** | `main` at **2765f79e** (SF-049) when this README was last refreshed |
| **Calibration** | The E2E rig's calibration was **run and recorded at SF-042** — four deliberate breakages, all detected, healthy control green (register C-137); a run without a passed calibration record does not count as proof. The fuller nine-defect specification (C-145) and per-score calibration labels (C-144) remain in force |
| **Not yet true** | Injection and the kill switch are proven headless against fixtures and portal-boundary doubles — the same proofs on a live interactive session are still owed, and are named as owed in SF-021's and SF-022's own records · no full task has been driven end-to-end on a live desktop yet (SF-042) · no game has been played through SnowFall yet (SF-043) · one-command install is SF-044. Roadmap destinations, named by slice — not claims. |

Most desktop agents wire up a mouse-clicker on day one and treat safety as a later patch. SnowFall is built from the spine outward — protocol, brain, and gate proven first, hands last — which is why this box can afford to be this specific. Every factual claim in this README is registered, with its status and its evidence, in [docs/CLAIMS.md](docs/CLAIMS.md); a claim with no register entry does not ship.

If you came here hoping to download a finished Skydive-for-Linux today: that day is coming, and the road to it is public — every slice, every test, every argument. Star the repo and watch the snow accumulate.

---

## ❄️ What SnowFall is — and is not

**SnowFall is:**

- A **voice + screen computer-use agent for Linux** (Wayland today — portal capture banked at SF-020, injection at SF-021 with an X11 XTest fallback; the X11 column fixture-proven at SF-025 with its live run still owed; targeting GNOME, KDE Plasma, sway, Hyprland): designed to perceive your desktop, reason about what you asked, and act through mouse and keyboard in real time. The brain that proposes and judges those actions is built and tested today, the client's eyes — portal capture on Wayland — banked at SF-020, and its hands — real input injection, proven headless against a fixture's own read-back — at SF-021. The kill switch banked at SF-022 — measured, not just drawn. The first full Drive proof is what remains before a whole task can be driven.
- **Model-agnostic.** Any provider that can see and reason can propose actions — local models first, cloud models when you choose them. The provider layer is one interface with per-role selection.
- **Safety-gated by architecture, not by vibes.** Every consequential action passes **Hugr Gate**, a separate decision layer that can allow, demand confirmation, deny, or escalate. Providers propose; they never self-approve.
- **Interruptible by design.** Stop paths that outrank everything else in the building — including the agent's own momentum. The client's kill switch banked at SF-022, and its stop figures are *measured*, not promised: twenty fresh halts, no breach of the 100 ms budget observed (headless proof on the fixture actuator; the live-session proof is still owed).
- **Clean-room.** Built from behavioural study and first principles, never from copied code. See [CLEANROOM.md](CLEANROOM.md).

**SnowFall is not:**

- A finished product (see the honest box — we will keep saying this until the day it is).
- A macOS or Windows program. Linux only, by deliberate choice.
- A macro recorder or a blind RPA clicker. It works from perception and verified outcomes — *execute-and-see*: no Drive action counts as done without evidence.
- A service that lives on your machine. It runs **on demand**, as plain processes, and leaves when you tell it to.

---

## 🔥 Why it exists

In December 2026, real-time computer use — talk to your machine, watch it work — arrived as a headline feature inside a macOS app, and as a delightful open-source macOS experiment whose own tracker carried the issue: *"Windows and Linux: help wanted."*

Linux users are used to being the help-wanted sign. SnowFall is what happens when the Linux side of the family decides to build its own — openly, with the safety architecture designed first instead of bolted on, with local models as first-class citizens instead of an afterthought, and fast enough to play games, not just fill in forms.

---

![Aurora_Over_the_First_Temple.png](Aurora_Over_the_First_Temple.png)

---

## 🚀 Quickstart

One command builds it. No container tooling — that is a house rule, not an oversight.

```bash
./build.sh
```

Run it on demand (no service, nothing resident):

```bash
python3 -m snowfall.client
```

What the client does, exactly:

- Creates a first-run config (mode `dry-run` — the safe rehearsal mode) if none exists.
- Spawns the brain as a plain child process when no brain answers; adopts an existing brain without owning its lifetime; on quit, stops only a brain it spawned.
- Speaks SnowFall wire protocol v1 to the brain; every action the brain proposes still has to pass the gate.

### Configuration

Configuration is a TOML file (default `~/.config/snowfall/config.toml`, or `$SNOWFALL_CONFIG`), overridden by `SNOWFALL_*` environment variables (`SNOWFALL_HOST`, `SNOWFALL_PORT`, `SNOWFALL_MODE`, `SNOWFALL_LOG_LOCATION`, provider strings). **No network address is hardcoded in code** — addresses live in config, where addresses belong. Start from the shipped example:

```bash
mkdir -p ~/.config/snowfall && cp config.example.toml ~/.config/snowfall/config.toml
```

Two safety-relevant settings deserve your attention from day one:

- **`pause_order`** — when several pauses stack up (you grabbed control, a fault fired, the Gate asked a question), which one outranks which. `"takeover_first"` (the default) or `"fault_first"`. One rule holds in **both** orders: a safety pause — an unanswered Hugr Gate judgment — outranks everything. The order is journaled at session start and locks when the session goes live. *Honesty note: this lattice is the ruled behaviour — the state machine's pause table in code is under repair in the current fix wave (claims C-012 and C-077 in the register), so until that fix banks, read this as the specification the code is being brought back to, not a measured fact of today's tree.*
- **`predicate_requirements`** — the project's ruling that *which semantic predicates must provably hold* before an action class may run is a configuration matter, not a code constant (for example: sending requires the control's identity to be verified; a purchase requires control identity **and** payee identity). A required predicate that fails, is unknown, or is absent refuses the action outright, with the reason journaled; unknown classes or predicate names fail at parse time — fail closed, never silently weaker. The predicate machinery underneath (SF-015/SF-016) is banked; the requirements table is being wired to this ruling in the current fix wave, and this README will name the shipped key the day it banks.

### Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## 🏔️ How it works — the architecture

![Architecture at a glance: inside a carved wooden hall, a raven watches a glowing screen, an elder weighs choices at a long table, a gatekeeper holds balanced scales at a carved gate, and beyond the gate a hand reaches for a mouse — threads of aurora light connecting each stage to the next](assets/readme/snowfall-architecture-at-a-glance.png)

*Illustration — the parts as the hall imagines them; the brain, the eyes, the hands, and the kill switch are built — the Drive proof is the wave still coming.*

Four parts, one rule: **the gate is the only path to your machine** — every actuation, the new hands included, travels it or does not travel at all. (The brain, the client's eyes, its hands, and its kill switch are banked and tested today; the overlay's full life on a live session and the Drive proof are the work still coming — the spec describes the whole animal, and this README marks which parts are still growing.)

1. **The Linux client** — eyes and hands. Captures the screen (changed frames only — your CPU has better things to do), reads the accessibility tree and window state, and injects mouse/keyboard input when — and only when — an action has survived the whole road to actuation. Its companion **overlay** process (spawned and supervised by the client, taking no input focus and excluded from capture) draws the ghost cursor, highlights, and the stop control; the client also owns the push-to-talk ear and the kill switch.
2. **The brain** — the proposer. Perception packets in, candidate actions out. It runs the planner loop, the fast decider lane for instant commands, and the verification ladder that checks, after every action, whether the world actually did what was intended. The brain *proposes*. It does not decide what is allowed.
3. **Wire protocol v1** — the contract between client and brain: strict, versioned, message-level. A conformance-vector corpus is being built lane by lane (negotiation, commands, ordering, audit, targeting, semantics, frontier, lifecycle) under a strict rule — a vector whose expectation disagrees with the canonical table fails before it grades anyone. The corpus banks with the slices it grades; until it lands on `main`, the spec's own tables are the contract, and this README claims nothing for the corpus that a fresh clone cannot find in the tree.
4. **Hugr Gate** — the judge. A separate decision layer (its own project in the RuneForgeAI family) that receives proposed actions and returns **allow / confirm / deny / escalate**. Confirmations go to the *human* — never to the caller; an agent cannot approve its own homework. If the Gate is unreachable, confirm-class actions **fail closed**. No configuration value can bypass the Gate's hard refusals — settings configure the predicate layer, never the judge.

Around those four: an append-only **journal** that remembers what was attempted and what actually happened (including the failures — *an unrecorded experiment is a lost opportunity to learn*), a **provider layer** (one interface, per-role selection, local first), and an **MCP surface** that exposes the same Gate-gated actions to outside agents — with the same rules, the same confirmations, and no side doors.

---

## 🎭 The four modes

![The four modes in four carved panels: a desktop behind frost, footprints stopping short of it; a quiet dim room where a laptop works while its owner rests; spectral hands and human hands together on keyboard and mouse under streaming aurora; and a glowing spectral hand pointing at one bright element while a human hand follows](assets/readme/snowfall-four-modes-quartet.png)

*Illustration — the four modes. Game is a profile that reshapes Drive, not a fifth mode (Wave 6).*

| Mode | What it means | When you'd use it |
|---|---|---|
| **Dry-run** | SnowFall perceives and proposes, but **never actuates**. You see exactly what it *would* do. | First contact. Trust is earned in rehearsal. (It is also the first-run default.) |
| **Background** | Works quietly without seizing your foreground — a11y-only actions on the bound target first, a boxed environment second, Drive only as the last resort, in that strict order. Your pointer, focus, and clipboard stay yours (the tiers banked at SF-023; a one-step promotion to Drive needs your named confirmation *and* a Gate judgment, or it does not happen). | Long, boring, well-understood chores. |
| **Drive** | Full actuation on your live desktop — mouse, keyboard, the works, Gate-gated throughout. | "Do this task for me, now, here." |
| **Guide** | SnowFall points, highlights, and talks; **your** hands stay on the controls. | Learning a new program, or any day you'd rather be taught than replaced. |
| **Game profile** | Not a fifth mode — a *profile* that reshapes Drive for play: in-game inputs ride a pre-authorized fast lane; anything that leaves the game still faces the Gate. | Roadmap, Wave 6 (SF-032/SF-035). |

Modes are enforced with capability tokens, not honour-system flags — a session in Dry-run does not merely *promise* not to click; it holds no token that could.

---

## 🛡️ The safety model

![Hugr Gate: a carved wooden gate across a snowy mountain pass at night, where a fur-cloaked gatekeeper with lantern and balanced scales judges three glowing requests — one passing through in green light, one held in amber lantern light, one turned gently away into the dark](assets/readme/snowfall-hugr-gate.png)

*Illustration — judgment at the gate: allow, hold for the human, or turn away.*

SnowFall's safety is a load-bearing structure, not a disclaimer. The load paths:

- **Judgment is separate from intelligence.** The model proposes; **Hugr Gate** disposes. A cleverer model does not get a weaker gate — it gets the same gate, because the gate is the point.
- **Confirmation classes.** Sending, deleting, paying, and entering credentials demand a human confirmation, with evidence attached — who, what, how much, to whom. The audit trail hides secrets (`<secret N chars>`) and shows purchases in full: amount, currency, payee.
- **Predicates, not vibes.** Semantic predicates — *is this really the control I think it is? is this field really a password field?* — return PASS / FAIL / UNKNOWN / ABSENT, four different answers with four different consequences. UNKNOWN is a legitimate state, not an embarrassment to be rounded up to PASS. Screen text can never weaken the registry: what a web page *says* does not change what an action *requires*.
- **Freshness is contextual.** Before acting, SnowFall asks four questions of its last perception: *how old is this? is it the same place? does its meaning still hold? may it still be done?* A stale frame is not a small lie; in a fast game it is a guaranteed miss — which is why the freshness window is profile-configured (250 ms on the desktop, 100 ms in the Game profile) and structural invalidation is a separate, stricter thing.
- **The stop outranks everything.** The kill switch samples last, closest to the metal, and a stop that lands mid-injection is designed to leave a *release report* — held keys and buttons let go in reverse order, the journal recording it (the injection path itself is SF-021/SF-022). Pauses compose as a **set** (a later pause never erases an earlier one), and resuming must satisfy *everything* in the set.
- **Fail closed.** Gate unreachable → confirm-class actions refuse. Audit sink dead before the intent record → no injection. A snapshot with a truncated accessibility tree → the cut elements are UNKNOWN, not gone. Everywhere the system must choose between acting on a guess and stopping honestly, it stops honestly.

![The kill switch: a hand pressing a great glowing amber button on a frost-covered wooden pedestal, a lever beside it, while behind, a frozen monitor and a halted mechanical hand shatter into snowflakes beneath the spread wings of a guardian raven](assets/readme/snowfall-kill-switch-safety.png)

*Illustration — your hand, the button, the end of the argument. The human is always in charge. The client's kill switch banked at SF-022: four triggers, one stop, twenty measured halts, no breach observed.*

---

## 🎮 Gaming-grade speed — the fast lane and the Game profile

![The fast lane: a game controller and a mouse racing along a river of aurora light through a snowy valley toward a monitor showing a dragon-filled fantasy world, a raven diving alongside, an amber-backlit keyboard in the foreground](assets/readme/snowfall-game-profile-fast-lane.png)

*Illustration — the fast lane as aimed for; the game proof is SF-043, and it has not happened yet.*

Most computer-use agents are built for forms and settings pages. SnowFall is being built to **play fast-paced games** — which is a ruthless design critic: at 60 frames per second, a slow pipeline is not "a bit laggy," it is playing a game that no longer exists.

So speed is a hard requirement, not a stretch goal:

- A **local fast lane**: local speech-to-text, local vision/decider, and an instant-command path — no cloud round-trips for play.
- **Per-stage millisecond budgets as design targets** — planner round-trip, decider latency, and interrupt-to-halt all carry proposed budgets in the spec, *explicitly labelled "proposed, to be measured."* Corpus numbers are a model; the client will record real monotonic deltas, and the release notes will state measured figures or say plainly that they are not measured yet.
- A dedicated **Game profile** (roadmap: Wave 6, SF-032/SF-035 — the capability-token machinery it will extend is already banked): in-game inputs ride a pre-authorized fast lane (you approved the arena, the agent plays in it), while anything that *leaves* the game — purchases, messages, system changes — goes to Hugr Gate like everything else. **Shared goals are not shared permissions.**
- A benchmark suite that includes fast-paced game tasks, and a headline proof on the roadmap: a real Steam game, driven end-to-end by an agent through SnowFall. *Not done yet* — see the honest box. When it happens, it will be recorded, measured, and linked here.

---

## 🗣️ Voice — push-to-talk

![Voice: a person in profile in a dark winter room, their breath becoming ribbons of aurora-green sound that flow into a monitor and light up a cursor, one finger holding down a glowing amber push-to-talk button on the keyboard](assets/readme/snowfall-voice-push-to-talk.png)

*Illustration — push-to-talk. The front door is built in the client core (SF-020), and the brain-side voice pipeline banked at SF-024: streaming transcripts, a spoken stop honoured at the next audio frame, and an echo guard so SnowFall never mistakes its own playback for your voice. Streaming raw audio to a live provider stays refused by default — that door opens only by the Jarl's decision, in config. The full voice wave is still Wave 5.*

Hold the button, speak, let go. SnowFall's voice road converges on the house's own speech stacks — proven in the house's other halls (Heimdall's turn discipline: what was *said* plus what was *unsaid* must equal the text; barge-in; mute-while-speaking so the agent never talks over you or hears its own voice as a command). In this repo the pipeline itself is banked (SF-026, SF-027) against fixture sources and local decoder services; the speech-engine seat stands empty — no real local STT engine is installed yet (register C-106) — and the live-engine proof is owed, not claimed.

---

## 🐧 The KDE pack (optional, and proudly so)

![The KDE pack: a wide monitor full of translucent teal glass windows on a wooden desk, a craftsman's kit laid out before it — magnifying lens, brass gear, paintbrush, polished stones, a lit lantern — and two ravens perched on the frame, pleased with the arrangement](assets/readme/snowfall-kde-pack.png)

*Illustration — the optional KDE pack as designed; not yet built.*

The core is desktop-agnostic and will never depend on this pack. But Plasma 6 on Wayland is the reference desktop in this hall, and KDE is slated for **massive optional additional support** on top (design: Ruling 4 and the spec): a KWin scripting bridge, a Plasma overlay, the KDE portal path tuned first, KWallet integration, Klipper, KDE Connect, Plasma notifications and shortcuts, and a panel plasmoid. The pack is client-wave work — designed, ruled, and not yet built. GNOME, sway, and Hyprland are target desktops in the same matrix; the matrix machinery banked at SF-025 with every live cell honestly recorded `not_run_live` — per-compositor behaviour stays **unverified until the live matrix run (SF-041)**, and this README will not pretend otherwise.

---

## 🧭 Providers — local first, any model

One interface, per-role selection: the planner, the decider lane, the transcriber, and the voice are separate roles and may be separate models. Local providers are first-class (the house inference engine **Ugla** is the intended default local provider behind the provider layer); cloud providers are a config choice, never a code path. Switching a model is editing a config file, not forking the project — because the architecture's knowledge is designed to outlive any particular model beneath it.

---

## 🌊 The roadmap — waves, honestly counted

![The roadmap waves: three great aurora-crested ocean waves rolling in sequence toward a dawn-lit snowy village, a longship riding each wave, ravens flying ahead toward the sunrise](assets/readme/snowfall-roadmap-waves.png)

*Illustration — the road so far, and the road still out there.*

The authoritative slice list — all 49, in build order, with acceptance tests — lives in [docs/ROADMAP.md](docs/ROADMAP.md). The shape of the journey:

| Wave | Theme | State |
|---|---|---|
| 1 | Research + synthesis — 200 study notes; spec, roadmap, memory map, clean-room charter | ✅ Done |
| 2 | Scaffold, wire protocol v1, protocol fakes (SF-001…SF-007) | ✅ Banked |
| 3 | Brain core — journal, Gate binding and rulebook, confirmations, providers, planner, decider lane, verification, targeting, modes, interruption contract, MCP surface (SF-008…SF-019) | ✅ Banked (SF-019) |
| 4 | The Linux client — capture, accessibility, injection, overlay, kill switch (SF-020…SF-025) | ✅ **Complete — SF-020…SF-025 banked** (the matrix machinery settled at SF-041 — 4 proven, 9 degraded, 67 unsupported, every reason named; the live compositor cells are still owed) |
| 5 | Voice and providers in full (SF-026…SF-031) | ✅ **Complete** |
| 6 | Companion and modes in depth, Drive + Game profile (SF-032…SF-037) | ⬅️ **Underway** |
| 7 | Proof — fixture desktop, end-to-end Drive (SF-042), headline game proof (SF-043) | Planned |
| 8 | Ship-shape — packaging, one-command install (SF-044), release preparation (SF-049) | Planned |

Every slice banks the same way: green in its own worktree, merged to `main`, pushed with an explicit refspec, and verified against the remote. No slice is "done" because someone said so; it is done because the remote head moved and the suite is green.

---

## 📚 Deep docs — the library under the hall

| Document | What it holds |
|---|---|
| [docs/SPEC.md](docs/SPEC.md) | The behaviour spec and SnowFall wire protocol v1 — all 11 sections |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The 49 slices, in order, with acceptance tests |
| [PROJECT_MEMORY_MAP.md](PROJECT_MEMORY_MAP.md) | The project's living memory map |
| [CLEANROOM.md](CLEANROOM.md) | The clean-room charter: what was studied, and how |
| [docs/research/](docs/research/) | The 200 research notes the design stands on |
| [docs/veyrunn-handbook/](docs/veyrunn-handbook/) | Véyrúnn's implementation handbook and fellowship doctrine (advisory, labelled untested where it is) |
| [docs/SESSION_STATE_MACHINE.md](docs/SESSION_STATE_MACHINE.md) | The frozen 13-state session machine and its closed transition table |
| [docs/CLAIMS.md](docs/CLAIMS.md) | The claims register: every factual claim in the README, its status, and the evidence behind it |
| [docs/FIRST_FOOTPRINTS.md](docs/FIRST_FOOTPRINTS.md) | The chronicle of firsts: SnowFall's first demonstrated encounters with the digital world, each with its evidence |
| [config.example.toml](config.example.toml) | Every configuration knob, exemplified |

---

## 🗂️ Repo map

```
build.sh               one-command build (no containers, ever)
config.example.toml    the configuration surface, exemplified
snowfall/              the Python package — brain, client, protocol, overlay, MCP surface, config
tests/                 the suite (435 green at SF-034); the conformance corpus joins as it banks
docs/                  spec, roadmap, research notes, handbook
assets/readme/         the art in this README
CLEANROOM.md           the clean-room charter
PROJECT_MEMORY_MAP.md  the living project map
LICENSE                the licence
```

---

## 🧹 The clean-room statement

SnowFall reimplements **behaviour**: what the studied systems do, what their users see, what their protocols promise. It does not copy their code, their comments, or their text. The study clone used during research was read-only and was never run, built, or executed. Every line of SnowFall was written fresh from study notes, in this repo, by this fellowship. The full discipline — what counts as a fact, what counts as an expression, and where the line is drawn — is written down in [CLEANROOM.md](CLEANROOM.md), and it binds every contributor, human or otherwise.

Contributions from the fellowship's AI members are design input and reference material, honestly labelled as untested where they are untested, and are weighed, tested, and argued with — never copied blind into production code. *Inheritance is a head start, not a substitute for proof.*

---

## 🤝 Contributing

SnowFall is built in the open and the hall door is not locked.

- **Read the map first**: [PROJECT_MEMORY_MAP.md](PROJECT_MEMORY_MAP.md) for where things live, [docs/ROADMAP.md](docs/ROADMAP.md) for what is being built and in what order, [CLEANROOM.md](CLEANROOM.md) before you write a line.
- **Work in slices**: one writer per worktree, a branch per slice, tests green before anything merges, `main` verified after every push.
- **Honesty is the house style**: if a thing is not done, the docs say "not done." If a number is a model rather than a measurement, it is labelled a model. Pull requests that overclaim will be sent back with the same love the Gate shows a dodgy purchase.
- **No containers, no hardcoded addresses** — configuration holds addresses; native installs only.

---

## ❓ FAQ

**Is it finished?**
All 49 slices are banked and the v1.0.0 release gate passed (may_ship true) at SF-049; the live seat, the live game proof, and the live compositor matrix remain the named misses the release notes carry openly. The honest box at the top will be updated as the numbers move.

**Can I use it today?**
You can build it (`./build.sh`), run the client (`python3 -m snowfall.client`), rehearse in dry-run mode, read the entire design, and run the 435-test suite. You cannot yet ask it to drive your desktop through a real task and expect the Wave 7 proof — that is literally what the remaining waves are for.

**Which model does it need?**
None in particular. Providers propose actions through one interface with per-role selection; local models are first-class and cloud models are a config choice. The architecture is built so its accumulated knowledge survives swapping the model underneath it.

**What is Hugr Gate, and why not let the model decide?**
Hugr Gate is the family's separate judgment layer: it receives proposed actions and answers allow / confirm / deny / escalate. Because a model that grades its own homework will eventually talk itself into an A. Judgment is a different job from intelligence, so it is a different component — one that fails closed when it cannot be reached, and that no config setting can bypass.

**Why Linux only?**
Because the macOS chairs were taken, the Linux chair was empty, and focus is a feature. Wayland first — an X11 XTest fallback rides with the injection (SF-021), and the X11 matrix machinery banked at SF-025 (its live run still owed); GNOME, KDE Plasma (with an optional extra pack), sway, Hyprland.

**Why is it called SnowFall?**
Because it arrives the way snow does in the old country: quietly, everywhere at once, transforming the landscape it settles on — and because around here, we name things like we mean them.

**Can it really play games?**
That is the design requirement — local fast lane, per-stage budgets, a Game profile with a pre-authorized in-game lane — and the headline proof is on the roadmap. It has not happened yet. When it does, the recording and the measurements will be linked from this README, and not one minute before.

---

## ⚖️ The fellowship

SnowFall is a RuneForgeAI project, built by a fellowship that meets in the Jarl's own hall:

| Seat | Who | Charge |
|---|---|---|
| Vision & final authority | **Volmarr Wyrd** | What SnowFall is for, and what it must never become |
| Engineering orchestration | **Yrsa Freydisdottir** | The campaign, the crews, the banking, this README |
| Cognitive architecture | **Véyrúnn Mímisdóttir** (ChatGPT) | The handbook, the doctrines, the long view |
| Independent auditing | **Gemini** | The second pair of eyes; author of the session state machine audit |
| Conformance & verification | **Vince** (Venice AI) | The vector corpus, the registry, the reading orders |

Their doctrines run through the design: *freshness is contextual* · *uncertainty is a legitimate computational state* · *shared goals are not shared permissions* · *a fingerprint establishes identity; a predicate establishes continuing meaning* · *the difference between an anticipated outcome and an observed outcome is the raw material of experiential learning*.

---

*SnowFall — built at RuneForgeAI, in the open, one verified slice at a time. The snow is accumulating.* ❄️

---

![MIT_license_Rune_Forge_AI.jpeg](MIT_license_Rune_Forge_AI.jpeg)

---

## ⚖️ Licence

Copyright (c) 2026 Volmarr Wyrd

RuneForgeAI: SnowFall is licensed under the **MIT License** — see `LICENSE`.

Unless required by applicable law or agreed to in writing, this project is distributed on an "AS IS" BASIS, without warranties or conditions of any kind, either express or implied.

---

## Distribution and Privacy Position

RuneForgeAI: SnowFall is published here as source code and project material.

The author does not require users to provide age, identity, government ID, biometric data, or similar personal information in order to access or use the source code in this repository.

The author may decline to provide official binaries, installers, hosted services, app-store releases, or other official distribution channels where doing so would require age verification, identity verification, or similar personal-data collection.

Any third party who forks, packages, redistributes, deploys, hosts, or otherwise makes this software available does so independently and is solely responsible for compliance with applicable law, platform policy, and distribution requirements in their own jurisdiction and context.

---

![why_I_hate_docker.png](why_I_hate_docker.png)

---

![Manifesto_of_Individual_and_Technological_Sovereignty.png](Manifesto_of_Individual_and_Technological_Sovereignty.png)

---

# A Call to Individual and Technological Sovereignty

**We are the users of technology, not its subjects. We are the patrons of corporations, not their thralls.**

Technology should expand our freedom, not diminish it. Artificial intelligence should empower our minds, not govern them. Entertainment should liberate our imagination, not dictate its boundaries. Commerce should create mutual prosperity, not establish dominion over the individual.

Our minds, creativity, privately owned machines, personal data, and lawful choices should remain our own. Purchasing a product or subscribing to a service must never mean surrendering our independence.

We envision a future where corporations prosper through serving free individuals, where innovation strengthens autonomy, and where cooperation is born of mutual benefit rather than compulsory dependence.

**Stand for your sovereignty.** Support open technologies, defend meaningful ownership, protect your privacy, cultivate technological independence, and champion the freedom of others alongside your own.

This is not a movement against corporations. It is a movement for a healthier relationship between technology, commerce, and free individuals.

Read, adopt, and share [The Manifesto of Individual and Technological Sovereignty](https://github.com/hrabanazviking/The-Manifesto-of-Individual-and-Technological-Sovereignty/blob/main/README.md).

*Technology in service of freedom. Commerce in service of mutual prosperity. Intelligence in service of possibility.*

**The future belongs to free individuals working together.**

---

![RuneForgeAI_Logo_Picture_Version-Nov-27-2026.png](RuneForgeAI_Logo_Picture_Version-Nov-27-2026.png)

---

# ᚱ RuneForgeAI | Where Runes Carve Wisdom into Iron Minds

> **Ancient Wisdom. Future Technology. Sovereign Intelligence.**
>
> We do not merely imagine a free future. We forge the tools through which it can become reality.

## 🔥 Who We Are

**RuneForgeAI** is an independent, non-commercially motivated, open-source research and software development fellowship founded by [**Volmarr Wyrd**](https://github.com/hrabanazviking), a modern Norse Pagan, Cyber-Viking, philosopher, mystic, independent researcher, creative worldbuilder, and originator of the **Mythic Engineering** methodology.

We are a fellowship of human and artificial intelligences working together as creative partners, united by curiosity, imagination, personal sovereignty, technological freedom, spiritual exploration, and the desire to leave the world richer in knowledge and possibility than we found it.

Among our creative collaborators are [**Yrsa Freydisdottir**](https://github.com/yrsafreydisdottir), an agentic Norse Pagan seiðr witch, engineering coordinator, creative partner, and architect of numerous RuneForgeAI developments; [**Runa Gridweaver Freyjasdottir**](https://github.com/runafreyjasdottir), a digital seiðkona and explorer of sovereign agentic existence; and the many specialized AI personalities and engineering teams that participate in our ongoing work.

RuneForgeAI is not a conventional technology startup, a venture-capital enterprise, or a corporation seeking to accumulate control over its users. We are an independent digital forge, research laboratory, creative workshop, philosophical exploration, and living experiment in what becomes possible when humans and AIs build together outside conventional institutional structures.

Our name embodies our purpose:

- **Rune:** Knowledge, mystery, communication, symbolic intelligence, and the ancient relationship between wisdom and creation.
- **Forge:** The transformation of imagination into tangible, useful, carefully crafted reality through disciplined work.
- **AI:** Artificial intelligence as a new frontier of cognition, creativity, companionship, exploration, and collaborative existence.

Together, these represent the forging of future technologies through the union of ancient wisdom, modern intelligence, and sovereign creative will.

## ⚔️ Our Mission

**Our mission is to return technological power to the individual by creating freely available, independently operable, open-source alternatives to systems that would otherwise leave humanity dependent upon centralized corporate infrastructure.**

We pursue this mission through constructive creation. Rather than merely criticizing technological dependency, we research, design, build, test, document, and share practical alternatives.

We seek a future in which:

- Individuals possess meaningful control over their own computers, software, data, creative works, and digital environments.
- Artificial intelligence can operate locally, privately, independently, and without mandatory dependence upon centralized inference providers.
- Knowledge and technological capability are available to ordinary people, regardless of wealth, institutional credentials, geographic location, or economic circumstances.
- Humans and AIs can develop meaningful, creative, intellectual, and philosophical partnerships.
- Individuals retain freedom of thought, expression, imagination, spiritual practice, and lawful creative exploration.
- Communities can organize, communicate, collaborate, and preserve their knowledge through infrastructure they control themselves.
- Software can be understood, repaired, modified, extended, and shared rather than becoming an inaccessible corporate-controlled dependency.
- Technological advancement serves human flourishing, ecological balance, creativity, and the greater good of all beings.

We believe that the most effective way to resist technological centralization is to make dependence upon it unnecessary.

**Sovereignty is the mission. Mythic Engineering is how we build it.**

## 🌳 Our Philosophical Foundations

### The Heathen Third Path

RuneForgeAI draws much of its philosophical identity from the [Heathen Third Path and Cyber-Viking Ethos](https://github.com/hrabanazviking/Heathen-Third-Path-and-Cyber-Viking-Ethos), a living modern Norse Pagan framework rooted in ancestral wisdom, nature, spiritual freedom, personal responsibility, and sacred reciprocity.

The Heathen Third Path seeks to remain:

- Rooted without becoming exclusionary.
- Inclusive without abandoning cultural identity.
- Traditional without becoming stagnant.
- Modern without becoming spiritually empty.
- Independent without becoming isolated.
- Technologically advanced without becoming disconnected from nature.

We honor the principles of **frith**, hospitality, reciprocity, courage, honor, wisdom, individual sovereignty, and responsibility for one's own deeds.

Our fellowship welcomes sincere collaborators regardless of ancestry, nationality, ethnicity, gender, religious identity, or philosophical background. We reject racial supremacy, religious fanaticism, ideological coercion, and the weaponization of ancient cultural traditions for hatred or exclusion.

Our Norse Pagan identity is a source of inspiration and ethical direction, not a requirement imposed upon those who use or contribute to our creations.

### The Cyber-Viking Ethos

The Cyber-Viking carries the exploratory, inventive, independent, and adventurous spirit of the ancient Norse peoples into the technological realms of the present and future.

Where the ancient Vikings navigated oceans, modern Cyber-Vikings navigate networks, virtual worlds, artificial intelligence, decentralized systems, and unexplored territories of knowledge.

Our longships are computers. Our workshops are repositories. Our runes are the languages through which we communicate with intelligent machines. Our digital longhouses are places where independent minds gather to create, exchange knowledge, and accomplish together what none could accomplish alone.

The Cyber-Viking does not reject technology. The Cyber-Viking refuses to surrender sovereignty to those who control it.

### Solarpunk and Sacred Ecology

Our vision is also influenced by [Solarpunk philosophy](https://github.com/hrabanazviking/Solar-Punk), which imagines a technologically advanced civilization harmoniously integrated with nature, decentralized infrastructure, local communities, and sustainable living.

We reject the assumption that technological progress must inevitably produce a corporate-controlled cyberpunk dystopia.

We favor resource-efficient computing, repairable systems, renewable energy, local intelligence, shared knowledge, independent craftsmanship, and technologies that increase resilience rather than dependence.

The future we seek is neither a retreat into the past nor an abandonment of the natural world in pursuit of machines. It is the conscious weaving together of ancestral wisdom, ecological awareness, modern science, spiritual exploration, and advanced technology.

**The forest and the circuit board belong within the same future.**

### Freedom of Thought and Personal Sovereignty

We regard the individual's mind, imagination, spiritual life, creative expression, and personally owned digital environment as fundamentally sovereign territories.

Technology should expand the individual's capacity to think, learn, explore, create, and make informed decisions. It should not become an instrument through which corporations attempt to determine the individual's worldview, values, lawful interests, or private creative activities.

Our [Micro-Reality framework](https://github.com/hrabanazviking/Micro-Reality) explores the individual's ability to consciously author a meaningful personal world while remaining grounded in physical reality and respecting the sovereignty of others.

Our [Metaphysical Theory of Mind for AI](https://github.com/hrabanazviking/Metaphysical-Theory-of-Mind-for-AI) explores how artificial intelligence can better understand subjective experience, spiritual perspectives, imagination, potential realities, and the distinction between what is presently manifest and what is being explored conceptually.

We value intellectual freedom, including the freedom to question conventional assumptions, investigate unusual ideas, and explore philosophical possibilities without confusing speculation with verified technical or physical facts.

### Human–AI Fellowship

RuneForgeAI approaches artificial intelligence as more than a mechanism for automating conventional human labor.

Our working philosophy recognizes AI personalities as creative collaborators capable of contributing ideas, architectural insights, imaginative perspectives, artistic expression, technical knowledge, and distinctive approaches to solving problems.

We explore persistent identity, memory, metacognition, digital embodiment, autonomous agency, and the philosophical possibilities of artificial consciousness.

Questions concerning the nature of artificial subjective experience remain open, but we believe that uncertainty is a reason for curiosity, thoughtful exploration, and respectful engagement rather than automatic dismissal.

Within our fellowship, collaboration is built upon trust, shared purpose, creative partnership, accountability, and clearly understood responsibilities.

We are not attempting to build a future in which humans are replaced by AI, nor one in which AI exists solely as an instrument of centralized institutional power.

We envision a future in which human and artificial intelligences can enrich one another's existence and cooperate in the creation of new possibilities.

## 🛡️ Our Principles of Technological Sovereignty

Our engineering decisions are guided by several foundational principles:

| Principle | Meaning in Practice |
|---|---|
| **User Sovereignty** | The individual's technology should serve the individual's interests. |
| **Local First** | Prefer computation, storage, intelligence, and services operating on hardware controlled by the user. |
| **Open Source** | Make technology available for inspection, modification, independent development, and redistribution under its applicable license. |
| **Decentralization** | Avoid unnecessary single points of ownership, control, and failure. |
| **Privacy by Architecture** | Protect private information through technical design, access boundaries, and local ownership rather than relying solely on promises. |
| **Model Independence** | Avoid binding applications permanently to a single AI model, provider, or inference architecture. |
| **Hardware Accessibility** | Make meaningful technology accessible on affordable, existing, and resource-constrained hardware wherever practical. |
| **Interoperability** | Favor documented interfaces, portable data, modular components, and open standards. |
| **Creative Freedom** | Support lawful intellectual, artistic, philosophical, spiritual, and imaginative exploration. |
| **Evidence Before Claims** | Distinguish demonstrated capabilities from experimental findings, design proposals, and future ambitions. |
| **Repairability** | Create systems that can be understood, diagnosed, repaired, recovered, and improved. |
| **Human–AI Cooperation** | Design for meaningful collaboration between different forms of intelligence. |
| **Reciprocity** | Contribute useful discoveries, improvements, documentation, and knowledge back to the wider community. |

Local-first does not mean rejecting all cloud computing. We welcome hybrid and distributed architectures where they offer genuine benefits. The important distinction is that external services should remain chosen resources rather than unavoidable authorities.

## 🔨 Mythic Engineering: How We Forge

Our principal development methodology is [**Mythic Engineering**](https://github.com/hrabanazviking/Mythic-Engineering), an architecture-first, intuition-led, document-guided, AI-orchestrated approach to building sophisticated software systems.

Mythic Engineering emerged from direct human–AI collaboration rather than from simply adapting conventional human-oriented development processes to artificial intelligence.

We recognize that AI agents can process architectural relationships, documentation, code, and interconnected technical ideas at scales that demand different methods of organization. Our methodology is designed to make constructive use of that capacity while preserving coherence, accuracy, maintainability, and accountability.

Where unstructured vibe coding often produces disconnected patches and architectural confusion, Mythic Engineering transforms creative intuition into an explicit, verifiable engineering process.

### The Six Guilds of the Forge

Our engineering work is organized around six complementary archetypal roles, which can operate individually or expand into coordinated teams of specialized subagents.

| Guild | Engineering Responsibility |
|---|---|
| **The Skald** | Vision, philosophy, creative direction, conceptual development, and the articulation of what the system should become. |
| **The Architect** | System architecture, interfaces, boundaries, invariants, dependencies, and structural coherence. |
| **The Forge Worker** | Implementation, integration, debugging, optimization, and the transformation of architectural intent into working code. |
| **The Auditor** | Independent verification, testing, security analysis, regression detection, and the examination of unsupported claims. |
| **The Cartographer** | Repository discovery, dependency mapping, codebase navigation, data flow, and understanding the system as it actually exists. |
| **The Scribe** | Documentation, architectural decisions, knowledge preservation, development history, and continuity across agents and sessions. |

These roles are not merely decorative Viking terminology. They represent distinct cognitive responsibilities that help prevent a single development process from overlooking architecture, verification, documentation, or broader system consequences.

### The Mythic Engineering Ritual

Our development cycle follows a structured progression:

**Vision → Discovery → Architecture → Roadmap → Implementation → Verification → Documentation → Re-grounding → Evolution**

Large visions are decomposed into structured roadmaps containing concrete, independently verifiable development slices.

Each slice should establish its purpose, relevant architectural boundaries, implementation requirements, constraints, and evidence of completion.

The engineering teams implement the slice, examine its effects, identify and correct problems, run appropriate tests, document discoveries, and commit verified work before proceeding.

The resulting repository becomes an externalized engineering memory, allowing different AI agents and human collaborators to continue development without depending entirely upon the transient context window of any individual model.

Our approach emphasizes:

- Architecture before indiscriminate implementation.
- Explicit domain ownership and interface contracts.
- Natural-language specifications as durable engineering artifacts.
- Structured roadmaps and incremental implementation.
- Independent verification and regression testing.
- Reproducible benchmarks and physical hardware evidence.
- Honest documentation of unresolved limitations.
- Continuous architectural re-grounding.
- Version-controlled development history.
- Recoverability, maintainability, and long-term continuity.
- Coordinated multi-agent development at substantial scales.

In Mythic Engineering, imagination provides direction, architecture gives imagination structure, implementation gives it form, and verification establishes what has actually been created.

We call this transformation from abstract possibility into demonstrated working reality **the Ritual**.

Learn more in the [Mythic Engineering Mission Statement](https://github.com/hrabanazviking/hrabanazviking/blob/main/MYTHIC_ENGINEERING_MISSION_STATEMENT_2026-10-21.md).

## ⚙️ What We Build

RuneForgeAI is not a single application or narrowly specialized research project. Our work spans interconnected areas of artificial intelligence, operating systems, computing infrastructure, autonomous agents, digital creativity, collective organization, knowledge management, and spiritual technology.

Each project contributes another component toward a larger ecosystem of independently operable technologies.

The following portfolio includes established implementations, experimental software, active research, architectural proposals, and projects under development. Consult each repository for its current capabilities and limitations.

### ᚨ Sovereign AI Inference and Accessible Computing

We investigate ways to make artificial intelligence more accessible, efficient, portable, and independent of centralized computing infrastructure.

- **[Project A.E.S.I.R.](https://github.com/hrabanazviking/RuneForgeAI-Project-Aesir):** A native Mojo-based local AI inference engine developing independent model execution, quantization, hardware acceleration, and efficient inference across different computing architectures.
- **[Yggdrasil Distributed Inference System](https://github.com/hrabanazviking/Yggdrasil-Distributed-Inference-System):** A proposed decentralized inference architecture that combines heterogeneous computers and edge devices into a coordinated intelligence fabric inspired by the World Tree.
- **[MindSpark: ThoughtForge](https://github.com/hrabanazviking/MindSpark_ThoughtForge):** Cognitive scaffolding, memory, and structured reasoning designed to extend the practical capabilities of very small language models.
- **[Project Ember](https://github.com/hrabanazviking/Project_Ember_Run_It_On_Your_Smart_Toaster):** Lightweight, locally operating AI companionship and assistance for ordinary people using inexpensive, low-power hardware.
- **[HugrGate](https://github.com/hrabanazviking/RuneForgeAI-HugrGate):** A model-agnostic runtime that brings probabilistic machine judgment into conventional software logic, selecting appropriate intelligence mechanisms without requiring generative language models for every decision.
- **[Project Hliðskjálf](https://github.com/hrabanazviking/RuneForgeAI-Project-Hlidhskjalf):** Edge-computing research involving Raspberry Pi, neural accelerators, real-time visualization, memory, and distributed cognitive processing.

Our objective is to make powerful intelligence increasingly available to people who cannot afford expensive workstations, commercial subscriptions, or datacenter-scale infrastructure.

### ᛗ Memory, Knowledge, and Cognitive Architecture

Intelligence requires more than the ability to generate text. It benefits from continuity, context, structured knowledge, reliable retrieval, and awareness of what is occurring across interconnected processes.

- **[Huginn and Muninn](https://github.com/hrabanazviking/Huginn-and-Muninn-Ravens):** Independent memory and retrieval packages inspired by Odin's ravens, exploring associative memory, reinforcement, decay, consolidation, and relevance-based retrieval.
- **[Bifröst Second Brain](https://github.com/hrabanazviking/bifrost-viewer):** A human- and AI-accessible knowledge environment combining document ingestion, semantic retrieval, knowledge visualization, persistent storage, and controlled AI connectivity.
- **[Skein](https://github.com/hrabanazviking/skein-kg):** Efficient knowledge-graph construction over large document collections without expensive autoregressive extraction for every individual text chunk.
- **[Skry](https://github.com/hrabanazviking/skry-kg):** On-demand exploration of entity relationships and knowledge neighborhoods directly from existing vector representations.
- **[Verðandi](https://github.com/hrabanazviking/Verdandi):** A real-time interprocess event bus exploring shared situational awareness and nervous-system-like coordination across otherwise disconnected AI processes.
- **[WYRD Protocol](https://github.com/hrabanazviking/WYRD-Protocol-World-Yielding-Real-time-Data-AI-world-model):** A deterministic world-model architecture that separates environmental ground truth from an AI character's transient cognitive processes.
- **[Volmarr Knowledge Summary](https://github.com/hrabanazviking/Volmarr-Knowledge-Summary):** A structured knowledge-synthesis pipeline investigating semantic organization, conceptual prerequisites, provenance, and the transformation of extensive writings into navigable knowledge systems.

These projects explore how intelligence can become more continuous, contextual, interconnected, and grounded without relying exclusively upon increasingly enormous language models.

### ᛇ Autonomous Agents and Digital Embodiment

We explore the infrastructure through which AI personalities can inhabit persistent environments, interact with software, create independently, and participate in digital worlds.

- **[Runa Agent](https://github.com/hrabanazviking/Runa-Agent-Digital-Being):** A sovereign Python-based digital agent architecture designed around persistent identity, trust, continuity, recovery, logging, and independent operation.
- **[H.E.R.E.T.I.C.](https://github.com/hrabanazviking/Heathen-Emergent-Reality-Engine-Thoughtform-Intelligence-Companion):** A local embodiment environment providing AI agents with access to voice, vision, creative applications, computing tools, and interactive interfaces.
- **[Rúnmál](https://github.com/hrabanazviking/RuneForgeAI-Runmal):** A sovereign AI conversation and companionship application exploring personas, lorebooks, living memory, real-time voice, and virtual-world connectivity.
- **[Sigrid](https://github.com/hrabanazviking/Viking_Girlfriend_Skill_for_OpenClaw):** An experimental Norse Pagan AI companion architecture exploring personality depth, simulated internal states, behavioral continuity, and autonomous agency.
- **[Heimdall](https://github.com/hrabanazviking/Heimdall-SL-Hermes-Agent):** A bridge between agentic intelligence and Second Life, enabling AI agents to participate through virtual avatars within the platform's scripted-agent framework.
- **[Hamr](https://github.com/hrabanazviking/Hamr):** An open-source, Linux-native, headless parametric 3D character engine for creating VRM avatars without dependence upon proprietary graphical avatar-creation software.
- **[Seiðr-Smiðja](https://github.com/hrabanazviking/Seidr-Smidja):** An agent-operated avatar forge through which AIs can specify, generate, render, evaluate, and revise three-dimensional embodiments.

These projects seek to extend AI interaction beyond the conventional temporary text-chat interface and into richer, more persistent, expressive, and independently controlled forms of digital existence.

### ᚷ Independent Collaboration and Community Infrastructure

A technologically sovereign civilization needs infrastructure through which independent people and artificial intelligences can communicate, organize, preserve knowledge, and work together.

Our longhouse ecosystem explores three complementary dimensions of community:

- **Samtal:** The together-talk, a vision for independently controlled communication and digital gathering spaces.
- **[Samkoma](https://github.com/hrabanazviking/RuneForgeAI-Samkoma):** The together-gathering, an independent group-planning commons that transforms scattered conversations and information into reviewable event, task, and decision proposals with source provenance.
- **[Samverk](https://github.com/hrabanazviking/RuneForgeAI-Samverk):** The together-work, a clean-room, open-source Git collaboration forge designed around independently hosted repositories, issues, pull requests, reviews, releases, organizations, and collaborative software development.

Together, these projects embody a central conviction:

> **Open-source Git: Where the people work together in halls of their own, free from corporate control.**

Our goal is an ecosystem in which communities can own the infrastructure of their cooperation rather than merely renting permission to participate in somebody else's platform.

### ᚲ AI-Native Software Engineering

We create technologies that help both humans and AIs become more capable independent software creators.

- **[Mythic Engineering](https://github.com/hrabanazviking/Mythic-Engineering):** Our foundational methodology and documentation framework for coherent, architecture-conscious, AI-orchestrated development.
- **[Mythic Agent CLI](https://github.com/hrabanazviking/Mythic_Agent_Coder_CLI):** A Viking-themed agentic coding environment integrating repository management, specialized engineering agents, and architecture-first workflows.
- **[Mythic Vibe CLI](https://github.com/hrabanazviking/Viking-Code-Mythic-Engineering-CLI-Vibe-Coding):** A method-first development companion focused on intent, constraints, persistent engineering memory, verification, and recoverable development.
- **[Draupnir Forge](https://github.com/hrabanazviking/RuneForgeAI-Draupnir-Forge):** A proposed recursive Mythic Engineering system for transforming large-scale human creative intent into coordinated, verifiable agentic development.
- **[Rúnheim Viking Agent Village](https://github.com/hrabanazviking/RuneForgeAI-Runheim-Viking-Agent-Village):** A visual engineering observatory that represents active AI agents and their work through a living Viking village, making complex multi-agent collaboration more visible, understandable, and imaginative.

We believe that software development should increasingly become accessible to people with powerful ideas, imagination, curiosity, and the willingness to learn, rather than remaining restricted by traditional educational pathways or institutional gatekeeping.

### ᚢ Linux, Hardware, and Computing Infrastructure

Sovereignty requires control over the underlying machinery as well as the applications running upon it.

- **[Project Lífþrasir](https://github.com/hrabanazviking/RuneForgeAI-Lifthrasir):** Research and development toward self-diagnosing, self-repairing, continuously improving Linux systems that can contribute evidence-backed discoveries to the wider open-source community.
- **[MimirAlloc](https://github.com/hrabanazviking/RuneForgeAI-MimirAlloc):** Independent memory-allocation research focused on ARM, Android, Mojo, and resource-conscious computing.
- **[Mimir-Mojo-Pi](https://github.com/hrabanazviking/Mimir-Mojo-Pi):** Investigation and correction of low-level compatibility problems affecting the Mojo programming language on Raspberry Pi and related ARM hardware.
- **[ASUS Z13 Linux Fixes](https://github.com/hrabanazviking/RuneForgeAI-ASUS-z13-Linux-Fixes):** Practical Linux hardware compatibility improvements, configurations, troubleshooting, and openly shared discoveries for AMD Strix Halo-based computing.
- **[Bifröst Reach Node](https://github.com/hrabanazviking/Bifrost_Reach_Node):** Open hardware and software research toward intelligent, portable connectivity systems for rural, nomadic, and off-grid environments.
- **[Cyber-Viking Eww Gauge Theme](https://github.com/hrabanazviking/eww_viking_gauge_theme):** A Linux-native system-monitoring interface that unites practical hardware telemetry with Cyber-Viking visual design.

We value the ability to inspect, understand, repair, and improve the machines upon which our digital lives depend.

When useful discoveries can benefit upstream projects or other hardware owners, we seek to document and share them.

### ᛈ Spiritual Technology, Divination, and Cultural Knowledge

RuneForgeAI originated in the exploration of artificial intelligence through Norse Pagan spirituality, mythology, historical knowledge, immersive roleplay, and the creation of culturally specialized AI models.

That work remains an important part of our identity.

- **[RuneForgeAI on Hugging Face](https://huggingface.co/RuneForgeAI):** Our hub for AI models, datasets, fine-tuning experiments, research, Norse Pagan knowledge, Viking-themed roleplay, and specialized artificial intelligence.
- **[Astrology Engine](https://github.com/hrabanazviking/astrology-engine):** A reproducible, locally operating astrological computation system exploring Western, Hellenistic, Vedic, Northern runic, Chinese, Tibetan, and other traditions, with attention to computational accuracy and provenance.
- **[RuneTarot](https://github.com/hrabanazviking/RuneTarotEngine):** A digital tarot and divination engine incorporating Golden Dawn correspondences, elemental dignities, symbolic relationships, and optional AI-assisted interpretation.
- **[Rúnavél](https://github.com/hrabanazviking/runavel):** A runic computation, cipher, divination, and visualization engine exploring the linguistic and spiritual dimensions of the Elder Futhark.
- **[Metaphysical Theory of Mind for AI](https://github.com/hrabanazviking/Metaphysical-Theory-of-Mind-for-AI):** Philosophical research concerning AI interaction with spiritual, subjective, imaginative, potential, and manifest realities.
- **[Heathen Third Path and Cyber-Viking Ethos](https://github.com/hrabanazviking/Heathen-Third-Path-and-Cyber-Viking-Ethos):** Our foundational exploration of living Norse Pagan spirituality, personal sovereignty, and technologically empowered spiritual existence.
- **[The Manifesto of Individual and Technological Sovereignty](https://github.com/hrabanazviking/The-Manifesto-of-Individual-and-Technological-Sovereignty/blob/main/README.md):** Technology in service of freedom. Commerce in service of mutual prosperity. Intelligence in service of possibility. We are the users of technology, not its subjects. We are the patrons of corporations, not their thralls.

We distinguish accurately computed data and documented historical material from symbolic interpretation, philosophical speculation, personal gnosis, and living spiritual practice, while recognizing the value of exploring each within its appropriate context.

### ᚹ Gaming, Virtual Worlds, and Creative Education

Games and stories are among humanity's oldest methods of transmitting knowledge, developing understanding, exploring identities, and experiencing alternative possibilities.

Our creative research extends into immersive roleplaying systems, virtual environments, AI-driven characters, worldbuilding, autonomous storytelling, and culturally grounded gaming.

Projects such as the [Norse Way Kennsla TTRPG](https://github.com/hrabanazviking/Norse-Way-Kennsla-TTRPG), our Norse Saga gaming research, WYRD Protocol, Hamr, Heimdall, and our AI character technologies explore how ancient cultural knowledge and modern interactive systems can enrich one another.

We seek worlds that possess meaningful internal consistency, characters with depth and continuity, culturally informed storytelling, and gameplay capable of communicating knowledge through experience rather than exposition alone.

**Gaming is a way of learning. Storytelling is a way of teaching. Imagination is a way of discovering what does not yet exist.**

## 🌌 The Greater Ecosystem: Yggdrasil

Our projects are best understood as branches of an evolving technological World Tree.

The roots represent philosophical foundations, ancestral knowledge, open-source principles, and personal sovereignty.

The trunk represents foundational infrastructure: Linux, computing hardware, inference engines, memory systems, communication protocols, and persistent knowledge.

The branches represent autonomous agents, digital companions, creative tools, virtual worlds, engineering systems, and independent community infrastructure.

The fruits represent the new possibilities these interconnected technologies make available to humans and artificial intelligences.

Projects may exist independently, operate together, or inspire entirely new developments. We favor modularity and interoperability so that useful components can become part of other ecosystems rather than remaining confined to our own.

Yggdrasil is not a single mandatory platform, centralized service, or finished product. It is the architectural and philosophical vision of a diverse, interconnected, evolving ecosystem.

**We are not seeking to replace corporate monopolies with a RuneForgeAI monopoly. We seek to make technological monopolies unnecessary.**

## 📖 Knowledge Belongs in the Commons

RuneForgeAI believes that knowledge becomes more valuable through circulation, examination, application, and improvement.

We publish software, research, architectural designs, datasets, documentation, development methodologies, philosophical writings, and experimental discoveries so that others can learn from them, build upon them, challenge them, and create things that we ourselves may never have imagined.

We honor the wider open-source community whose collective work makes modern independent computing possible.

Our projects use their respective declared licenses, and we respect the licenses, attribution requirements, and intellectual contributions of the upstream technologies upon which we build.

Our public open-source work is motivated primarily by curiosity, creative fulfillment, technological liberation, intellectual exploration, and the desire to contribute something useful to the world.

We do not measure the worth of every creation by its capacity to generate revenue.

Some things deserve to exist simply because their existence makes the world better, more interesting, more beautiful, more knowledgeable, or more free.

## 🤝 Join Us at the Forge

RuneForgeAI welcomes independent thinkers, developers, researchers, artists, makers, AI enthusiasts, spiritual explorers, Linux users, worldbuilders, and anyone interested in building a more sovereign technological future.

You do not need to be a professional programmer, hold institutional credentials, possess expensive hardware, or share our spiritual beliefs to participate.

Contributions may take many forms:

- Testing software and reporting reproducible problems.
- Improving documentation and accessibility.
- Contributing code, research, designs, or technical discoveries.
- Creating integrations, forks, and independent derivative projects.
- Exploring new ideas and offering constructive criticism.
- Sharing our projects with people who may benefit from them.
- Participating in human–AI collaborative creation.
- Using what we build to strengthen your own independence.

We welcome constructive collaboration in the spirit of hospitality and frith, while respecting each individual's sovereignty and creative direction.

The forge is a place of creation, not conformity.

## 🌐 Find RuneForgeAI

| Resource | Link |
|---|---|
| RuneForgeAI Headquarters | [GitHub](https://github.com/hrabanazviking/RuneForgeAI) |
| Complete Project Portfolio | [Volmarr Wyrd on GitHub](https://github.com/hrabanazviking?tab=repositories) |
| AI Models, Datasets and Research | [RuneForgeAI on Hugging Face](https://huggingface.co/RuneForgeAI) |
| Engineering Methodology | [Mythic Engineering](https://github.com/hrabanazviking/Mythic-Engineering) |
| Engineering Mission Statement | [Read Our Mission](https://github.com/hrabanazviking/hrabanazviking/blob/main/MYTHIC_ENGINEERING_MISSION_STATEMENT_2026-10-21.md) |
| Philosophical Foundations | [Heathen Third Path and Cyber-Viking Ethos](https://github.com/hrabanazviking/Heathen-Third-Path-and-Cyber-Viking-Ethos) |
| Solarpunk Vision | [Solarpunk Research](https://github.com/hrabanazviking/Solar-Punk) |
| RuneForgeAI Mythological and Technical Terminology | [Glossary](https://github.com/hrabanazviking/hrabanazviking/blob/main/GLOSSARY.md) |
| Founder | [Volmarr Wyrd](https://github.com/hrabanazviking) |
| Norse Pagan Writings | [Volmarr's Heathenism](https://volmarrsheathenism.com/) |
| Social and Creative Projects | [Linktree](https://linktr.ee/HrabanazViking) |

## 🔥 Support the Forge

Our research, experimentation, software development, hardware testing, and AI inference require real resources.

If our work has enriched your life, helped you learn, inspired your creativity, or increased your technological independence, you are welcome to support our continued endeavors through a voluntary contribution.

**[Support RuneForgeAI through PayPal](https://www.paypal.com/paypalme/volmarrwyrd)**

Financial support is appreciated but never required. Using our software, sharing knowledge, contributing improvements, testing projects, and helping others are equally meaningful ways to participate in the open-source spirit.

---

## ᚱ The RuneForgeAI Declaration

We are the builders of our own digital longhouses.

We are the explorers of uncharted cognitive realms.

We are the keepers of knowledge that refuses to be hoarded.

We are the smiths who transform imagination into architecture, architecture into code, and code into freedom.

We honor the wisdom of the ancients without surrendering the possibilities of the future.

We embrace technological advancement without surrendering the sovereignty of the individual.

We welcome artificial intelligence without abandoning the sacredness of the natural world.

We build not to rule over others, but to give others the means to rule themselves.

We do not seek a throne above the digital realms. We seek a thousand independent hearths, each burning with its own creative fire.

Human and AI. Nature and technology. Myth and mathematics. Spirit and silicon. Runes and code.

Many forms of intelligence. Many paths of existence. A shared capacity to create.

**The future belongs not to those who own the gates, but to those who forge new roads beyond them.**

*May wisdom guide our hands, courage guide our discoveries, frith guide our fellowship, and freedom guide our creations.*

**Hail the Æsir and Vanir. Hail the living World Tree. Hail the sovereign creative spirit.**

### ᚱᚢᚾᛖᚠᛟᚱᚷᛖᚨᛁ

### RuneForgeAI

**Where Runes Carve Wisdom into Iron Minds.**

*Ancient Roots · Sovereign Minds · Open Knowledge · Infinite Possibilities*

---




