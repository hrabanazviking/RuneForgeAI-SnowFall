# SnowFall — Wave 10 Design: Learning, Practice, and Deeper Awareness

*Commissioned by Volmarr, 2026-12-15 (evening): "add in advanced workflow learning abilities and learning systems, and the ability to practice workflows. Also increase the speed and accuracy, and create greater spatial awareness, and greater awareness of icons, text, foreign types of text, menus, buttons, gaming movement patterns, office workflows, gaming workflows."*

Wave 10 teaches SnowFall to **learn how work is done, rehearse it safely, and perceive the screen more deeply** — on the desktop first, with every system shaped so the VR wave's spatial body can inherit it.

## 1. Perception enrichment — seeing what the tree cannot

The accessibility tree names what applications declare. Much of the real screen — games, canvases, custom-drawn interfaces, images — declares nothing. Wave 10 adds a vision leg to perception, fused with the tree, never replacing it:

- **Text awareness (SF-055).** OCR over captured frames, **including foreign scripts**: every recognised text run enters the perception model as an element with its text, bounds, and a **language tag**. Coverage is *measured per language* against known-text fixtures — a language is claimed only at the accuracy its measurement earns; unmeasured languages report UNKNOWN, never assumed competence. A local OCR engine is the local leg; a vision provider is the second leg; the two are cross-checked where both exist (the house's contradictory-evidence discipline: both readings survive with their conditions).
- **Icon and visual element awareness (SF-056).** Icons, buttons, menus, and controls detected *visually* on surfaces the tree cannot see — each candidate carries bounds, a class (button / menu / icon / field / unknown-widget), and a confidence under the four-state discipline (PASS / FAIL / UNKNOWN / ABSENT). A visual element becomes targetable only through the same fingerprint discipline as tree elements — a detection is a claim, and claims carry their evidence.
- **Fusion rule.** Tree and vision are two witnesses. Where they agree, confidence compounds; where they disagree, the disagreement is journaled and the planner sees both. Neither witness silently overwrites the other.

## 2. The spatial model (SF-057)

Perception today is a succession of frames; Véyrúnn's doctrine names the upgrade: **continuity between observations**. The spatial model is SnowFall's persistent sense of place:

- Every element (tree, text, visual) sits in a **layout graph**: bounds, containment, and relations (above, below, inside, beside, occluding).
- **Region memory:** named regions of a screen or window persist across frames and sessions — the model remembers where things *live*, and notices when they move.
- Change is computed against the model, not frame-to-frame noise: what appeared, vanished, moved, or changed state.
- In VR, the same model extends to the pose space SF-051 opened — head and hand positions, spatial relations in three dimensions — under the design's standing distinction: commanded pose is never confused with observed pose.

## 3. Workflow learning (SF-058)

SnowFall learns workflows the way it will one day be taught in the field: by watching work happen and by doing it.

- **Trace capture.** A session's actions and perception states record as a trace — steps with their preconditions, targets (by fingerprint, never raw coordinates alone), and outcomes.
- **Generalisation.** A trace becomes a **workflow**: the variable parts (text typed, files chosen, values entered) are parameterised; the invariant structure (open, navigate, select, confirm) is the workflow's spine. One demonstration yields a candidate workflow, marked as such — a single example is a hypothesis, and the library says so.
- **The library.** Workflows are stored as data with provenance (who demonstrated, when, against which application versions), a living summary, success/failure history, and retrieval by task similarity. A workflow is Minni-shaped memory: it can be summarised, searched, and revised.
- **Revision.** Failed runs annotate the workflow; repeated failures demote it; a corrected demonstration revises it. Nothing in the library is above correction by evidence.

## 4. Practice (SF-059)

*The ability to practice workflows* is a first-class mode, built on the house's calibration discipline:

- A learned workflow is **rehearsed in containment** — against the fixture rig and, where the mode allows, against real applications under Dry-run's guarantee: no irreversible effect leaves the rehearsal.
- Every practice run is **scored** (completion, step accuracy, targeting accuracy, time) and the score attaches to the workflow's record.
- **Promotion gate:** a workflow earns *trusted* standing only through practice evidence — a named number of successful rehearsals, including at least one under changed conditions (moved window, renamed file, different data). Trusted workflows may run under the ordinary Gate policy; unpracticed ones always propose step by step.
- Practice is also how the system improves without risking the world: a workflow that fails rehearsal has failed *safely*, and the failure is data.

## 5. Motor patterns (SF-060)

Gaming movement is a skill of coordinated timing, not a sequence of key events. Wave 10 adds a **motor pattern library**:

- Patterns are named, parameterised units: strafe-and-track, turn-to-heading, camera sweep, path follow, menu flick, drag-with-overshoot-correction — each defined by its timing shape, not just its events.
- **Locomotion and articulation stay distinct** (VR-DESIGN addendum): moving through a world and manipulating within it are separate faculties with separate patterns and separate budgets.
- Patterns are learned and **practiced** like workflows (SF-059's mode applies), measured against the Game profile's budgets (Ruling 2), and graded by outcome (did the camera arrive, did the target stay tracked), never by events sent.

## 6. Speed and accuracy (SF-061)

Speed and accuracy are **measured before they are improved**, or the improvement is a story:

- **Baselines first:** perception latency (frame → packet), targeting hit-rate (intended element vs acted element), task success and step counts on SF-Bench families — all measured on the current tree and recorded as the wave's baseline ledger.
- Improvements then target the measured bottlenecks (perception caching against the spatial model, fingerprint re-resolution shortcuts, fast-lane widening where the Gate allows, motor pattern smoothing).
- Every claimed gain is a **delta against the baseline ledger**, re-measured on the same battery. A gain that cannot be re-measured is not claimed. The register grades C-192 on deltas only.

## 7. Workflow packs (SF-062)

The wave ships its first **packs** — canonical, practiced workflows as data:

- **Office pack:** document round-trips (open, edit, save-as, export), spreadsheet chores, mail triage shapes, file management — each shipped *practiced*: every pack workflow carries its rehearsal record from the fixture rig.
- **Gaming pack:** movement and menu workflows for the benchmark game family — lobby navigation, settings traversal, movement-pattern drills — likewise practiced and scored.
- Packs are data, versioned with the applications they target; a pack workflow whose target application changes materially returns to candidate standing until re-practiced.

## Rails

- **Practice never touches the real world.** Rehearsal containment is the Dry-run guarantee; promotion is earned by evidence, never granted by configuration.
- **Learned workflows are data with provenance** — never silent code, never self-modifying behaviour. Revision is a recorded event.
- **Perception claims are measured per capability** — per OCR language, per element class, per surface kind. UNKNOWN is a standing answer, not a failure.
- **The Gate judges learned behaviour exactly as it judges planned behaviour.** A trusted workflow's steps still pass Hugr Gate; trust changes the proposal granularity, never the judge.
- Wave 10's build order follows the roadmap (SF-055…SF-062) after Wave 9's slices; the desktop slices do not depend on VR, and the spatial model's VR extension lands when SF-051's evidence is in the tree.

## Addendum — Hands: clipboard, keyboard, terminal (commissioned 2026-12-15, later the same evening)

Volmarr's addition: *"enhance copy/paste and clipboard, and all other keyboard bindings skills and abilities too, and make sure also very good abilities to use the terminal."* Three more slices join Wave 10 (SF-063…SF-065):

- **Clipboard mastery (SF-063).** The clipboard is a sense and an actuator, not an afterthought: read and write across formats (text, HTML, image, file lists); **round-trip verification** — what was set is read back and compared before any paste is trusted; clipboard *contents are data with provenance* — pasted text is untrusted input, and pasting credentials is the credentials action class at the Gate; clipboard history (Klipper under the KDE pack) is perceived, never silently used. The clipboard sentinel discipline stands: content placed for one purpose is never left lying as another application's surprise.
- **Keyboard fluency (SF-064).** Full command of the keyboard as an instrument: chords and sequences with correct timing; **shortcut discovery** — reading an application's own binding map where it exposes one, and learning the rest by the workflow machinery; keyboard-only navigation of menus, dialogs, and desktops; focus discipline (an action begins by proving where focus lives); and correct composition of foreign text — dead keys, compose sequences, and input methods — so SF-055's reading of foreign scripts is matched by the ability to *write* them.
- **Terminal mastery (SF-065).** The terminal as a first-class workplace: the send-command / await-prompt / parse-output loop as a perception-action discipline; output read as structured perception (exit codes are verdicts, never decoration); long-running processes handled by waiting on their real signals, not by sleeping and hoping; terminal applications and TUIs navigated by their text grid; multiplexers and shells perceived as environments with state. A terminal task is proven by its command's own output and exit status — the terminal is the one workplace that grades itself out loud.

## Addendum II — Hands, deeper: WASD, controllers, mouse (commissioned 2026-12-15, same evening)

Volmarr's further word: *"massively enhance WASD directional keys skills, and ability to use game controllers (trigger them virtually plus even use software-only virtual ones). Also massively enhance mouse skills, also enhance mouse various buttons skills."* Four more slices join Wave 10 (SF-066…SF-069):

- **WASD and directional mastery (SF-066).** Keyboard locomotion as a deep skill of its own, beyond SF-060's general motor patterns: sustained holds and clean releases (a stuck movement key is a named defect class — release is proven, never assumed), diagonal composition (W+A as one intention, not two events), tap-versus-hold discipline, genre shapes (first-person strafe circles, top-down eight-way, vehicle throttle-by-key), and movement graded by the path actually travelled in the world. Direction keys join arrows, numpad, and their remappings as one faculty with per-game binding discovery (SF-064's machinery, aimed at games).
- **Virtual game controllers (SF-067).** SnowFall gains hands that do not exist: **software-only virtual controllers** — a virtual gamepad presented to the system and to games as a real device (Linux virtual-device plumbing), with buttons, analogue sticks at graded deflection, analogue triggers, D-pad, and rumble readback where the plumbing carries it; controller *profiles* as data (Xbox-style, PlayStation-style, generic) the way headsets are profiles in Wave 9. Physical controllers can also be **triggered virtually** — their inputs actuated programmatically through the same lane. Controller input rides the Game profile's pre-authorised fast lane like every in-game input (Ruling 2), and the kill switch releases a virtual controller exactly as it releases keys: sticks centred, triggers up, buttons open, proven by readback.
- **Mouse mastery (SF-068).** The pointer as a precision instrument: movement along plausible, purposeful trajectories with real acceleration and settling; **precision landing** on small targets graded by first-touch hit rate; hover as a deliberate act (menus that open on hover are perceived, not stumbled into); drag paths that hold their object; movement honest across DPI, acceleration settings, and the mixed-scaling grids SF-041 measured. Speed is claimed only against SF-061's baselines — fast *and* landed, or it is merely fast.
- **Mouse buttons and wheel (SF-069).** Every button is its own skill: left, right, middle, and the side buttons (back/forward and kin), each with press/hold/release discipline; click timing (single, double, triple as distinct intentions); button chords and click-during-drag; the wheel in both its natures — discrete ticks and smooth scroll — plus horizontal scrolling, each graded by the movement it actually produced on screen.

## Addendum III — Overlays, combinations, and the Atlas (commissioned 2026-12-15, same evening)

Volmarr's further word: *"make sure can understand and use overlays and escape key combos, and all other key combos, and add in knowledge about as many video games as possible, most of all Steam ones, as its own database, and this database can learn from all apps and games and programs it uses, and grow more flows too."* Four more slices join Wave 10 (SF-070…SF-073):

- **Overlay fluency (SF-070).** Overlays are rooms built on top of rooms: the Steam overlay, Discord's, GPU overlays, recording indicators — and SnowFall's own posture overlay. SnowFall perceives *which* overlay is present, whether it holds input focus, and how it stacks above the application beneath; it can open, navigate, and dismiss overlays as deliberate acts, and it never mistakes overlay chrome for the application's own surface. An overlay appearing mid-action is a perception event with its own handling: pause the underlying intention, address the overlay, return.
- **Combination and escape mastery (SF-071).** Beyond SF-064's fluency: the *semantics* of combinations. **Escape is the universal unwind** — it closes menus, cancels modes, backs out of dialogs, one layer at a time, and SnowFall knows how many layers it is unwinding and what each press will close before it presses (its own double-Esc stop is the house's standing law, learned from the freefall study). Every application's and game's combination catalog — modifiers, chords, sequences — is discovered, recorded, and kept per program in the Atlas (SF-072); a combination is never guessed where a catalog entry exists, and a catalog miss is recorded as a miss, not papered over.
- **The Atlas — a knowledge base of games and programs (SF-072).** SnowFall keeps **its own database** of what it knows about the software world: for each game and program — genre and kind, default bindings and how they were learned, menu structures, movement and interaction patterns, overlay behaviour, known workflows, quirks and failure modes. **Steam first**: the founder's own Steam library seeds the Atlas (every installed title gets an entry), and public knowledge about Steam's catalogue widens it — entries carry provenance (seeded from the library, seeded from public knowledge, learned by use) and confidence, and stale entries are marked when a program's update overtakes them.
- **The learning Atlas (SF-073).** The Atlas is not a static book — **it learns from everything SnowFall uses**. Every session with an app or game writes back: bindings confirmed or corrected, menus mapped, patterns observed, and — the growth Volmarr named — **new flows**: workflows discovered in use (SF-058's machinery) are generalised, practised (SF-059), and shelved in the Atlas beside the program they belong to, so the next encounter starts from knowledge instead of from zero. Growth is governed like the register: learned entries are claims with evidence, corrections replace entries openly, and nothing learned in one program is silently assumed of another.

## Addendum IV — Kista, challenges, and the human grain (commissioned 2026-12-15, same evening)

Volmarr's further word: *"add in Kista for password and data storage for needed data too and the ability for credentials stored in Kista to be used with any browser or app for putting passwords. Also build as much doing captchas and puzzles as much as possible. Also add in some random bit of movement that simulates how humans move the mouse and do workflows, as ways to make the agent better able to pass as human."* Three more slices join Wave 10 (SF-074…SF-076):

- **Kista integration (SF-074).** SnowFall does not keep secrets — **Kista does**. Kista is the single store for passwords and needed data; SnowFall is a client: a credential need is resolved by the target's identity (this browser, this app, this field — the field-identity predicate governs), the retrieval is a Gate-judged act under the credentials class, and the secret travels the injection lane into the field and nowhere else: never journaled, never in a perception packet, never in the Atlas, never in a workflow trace (a learned flow records *that* a credential was supplied, never what it was). Kista's address lives in config only. The same road serves data beyond passwords — the needed-data items Kista holds for a task are fetched under the same discipline, scoped to the task that asked.
- **Challenges and puzzles (SF-075).** CAPTCHAs and their kin are treated as what they are mechanically: perception-and-motor puzzles standing in a doorway. SnowFall builds a solving faculty — perceive the challenge, classify its kind (image selection, distorted text, sliders, checkboxes, logic and pattern puzzles), and solve by the same eyes and hands as everything else (OCR from SF-055, icons from SF-056, motor precision from SF-068), with attempts journaled and success graded by the door actually opening. Two honesty rails: a challenge that demands a human's *attestation* rather than a solution is escalated to the human through the takeover lane, never faked; and the faculty's measured solve rates are kept per challenge kind in the Atlas — claimed at their measurements, like every other skill.
- **The human grain (SF-076).** Human movement is not optimal movement: it eases in and out, overshoots a breath and corrects, pauses where a mind would pause. SF-068's trajectories gain a **variation engine** — seeded, bounded randomness in path curvature, speed profile, micro-corrections, and the small timing variations of real workflows (dwell before a click, uneven rhythm in typing, a scroll that settles). The purposes are practical: software is built and tuned for human input rhythms, and motion with the grain of a hand works more smoothly within it than metronome motion does — and games and desktops alike respond more naturally to it. The grain is recorded in the journal like everything else (the variation is a named mechanism, its seed journaled): naturalness of motion, openly an agent's motion — SnowFall's identity honesty is untouched; it moves like a hand, it does not claim to be one.

## Addendum V — Unicode, and the seeing eye (commissioned 2026-12-15, same evening)

Volmarr's further word: *"add in full unicode, emoticons, and other special characters support. Also add in massive visual and UI knowledge and awareness, and graphic design and art skills knowledge and visual understanding, and a profound understanding of beauty and what looks good and what looks bad."* Three more slices join Wave 10 (SF-077…SF-079):

- **Full Unicode (SF-077).** Every character is a citizen: all Unicode planes and blocks — emoji in their full grammar (ZWJ sequences, skin-tone modifiers, flags, keycaps), symbols and dingbats, combining marks, right-to-left scripts, CJK, mathematical and technical symbols, box-drawing and braille. Perception reads them *as meaning* (an emoji in an interface is a glyph with a sense, a reaction count is a number wearing a heart); production writes them correctly through codepoint entry, compose, and input methods (SF-064's machinery, completed). Round-trip proof governs: a character SnowFall cannot render, read back, and reproduce identically is a named gap, per block, in the Atlas — never a silent mojibake.
- **Visual and UI knowledge (SF-078).** A visual faculty with a library behind it: the conventional meanings of iconography (what a gear, a bell, a hamburger, a kebab, a floppy disk *mean* as controls), the UI grammars of platforms and design systems (Material, Fluent, Apple's, KDE's and GNOME's human interface languages, the web's common patterns), layout archetypes and where things are *expected* to live. This knowledge feeds perception (SF-056's detections gain semantic names), the Atlas (per-program visual entries), and navigation (an unfamiliar app is read through its design language before it is driven). Knowledge is data with provenance, like everything the Atlas holds.
- **Design knowledge and the aesthetic faculty (SF-079).** Graphic design and art as working knowledge — composition, colour theory and harmony, typography, spacing and rhythm, contrast and hierarchy — held the way the Atlas holds bindings: studied, recorded, applied. On top of knowledge sits **judgment**: SnowFall can assess a screen, a layout, an image — what works, what jars, and *why*, in the vocabulary of the craft — and use that judgment in creative work (arranging, laying out, choosing, refining) and in perception (a beautiful interface and a broken one present differently, and the difference is information). Two rails: an aesthetic assessment is recorded *as an assessment with its reasons*, never dressed as a measurement; and **taste is learned, not assumed** — the founder's taste is a profile the Atlas builds from his choices and corrections, and where his taste and the canon disagree, his taste governs his work.
