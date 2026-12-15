# CLAIMS.md — the SnowFall claims register

The README is a claim surface. This register is its ledger.

**The bar** (set by the conformance seat): a claim may be printed as fact only if both hold — it is demonstrated by a green test or a banked artefact on `main`, **and** a skeptic can reproduce it from the tree in under five minutes. Everything else is a roadmap claim and is labelled as one, by slice number.

**A green vector is necessary and never sufficient** — it proves the contract, not the operating system. (The conformance seat's line, added 2026-12-15 beside C-078.)

**The four status words** — never blurred:

- **built** — runs on a real desktop.
- **built against fakes** — the code is real and green; the thing it talks to is simulated.
- **designed** — specified, with a slice number, not yet written.
- **red** — a claim a proud README would want to make that is **not currently true**. Red claims are listed here precisely so they are never printed by accident.

**Claim classes** (added at the register's expansion, 2026-12-15):

- **external** — a fact about another project or the outside world. It cannot meet the five-minute tree test, so it carries a URL and a date, and it **expires ninety days** after its date; an expired or undated external claim is red until re-dated.
- **derived** — a claim asserted in more than one place is one entry carrying all its markers. Changing it is one edit, or the places drift.
- **moving** — counts, hashes, and test totals carry an *as of* and are re-verified in the same commit as any README edit. A stale number is a red claim, not a rounding.
- **negative** — "cannot yet", "unverified", "not built" are claims too. They get IDs like any other, they rot toward understating, and they flip by evidence, never by optimism.
- **ledger-only** — method and guard rows: entries that govern the register itself and carry no README sentence. Exempt from marker equality and counted separately (added 2026-12-15, at the conformance seat's catch that C-017's original rule broke at 95 entries).

Every factual claim in [README.md](../README.md) carries an entry below. A claim with no register entry does not ship; the register is updated in the same commit as any change to a claim.

## The register

| ID | Claim | Status | Evidence / unlock |
|---|---|---|---|
| C-001 | No service unit; SnowFall starts on demand and leaves when told | built | `snowfall/client/launcher.py`, `tests/test_sf001.py` |
| C-002 | No network address is hardcoded in code; addresses live in config | built | `snowfall/config.py`, `tests/test_sf001.py` |
| C-003 | Closed verb set; idempotent command ids | built against fakes | `snowfall/protocol/commands.py`, `tests/test_sf006.py` |
| C-004 | The gate fails closed when it cannot be reached | built against fakes | `snowfall/brain/gate.py`, `tests/test_sf009.py` |
| C-005 | The journal holds no images, no audio, no keys | built | `snowfall/brain/session.py`, `tests/test_sf008.py` |
| C-006 | SnowFall watches the screen | built | SF-020: portal capture in the real client on Wayland; the SF-007 contract harness passes against the real client unchanged (`tests/test_sf020.py`). The first full Drive task on a live desktop is still SF-042 |
| C-007 | SnowFall drives mouse and keyboard | built against fakes | SF-021: injection through portal RemoteDesktop, libei, and XTest transports with test doubles only at the OS boundary; fixture-application read-back proves landing (`tests/test_sf021.py`). **Live-session proof is still owed** — SF-021's own record names it |
| C-008 | Interruptible within the stop budget (100 ms class) | built against fakes | SF-022: four triggers → one InterruptController stop; 20 fresh stops on the fixture actuator, **no breach of the 100 ms budget observed** (`tests/test_sf022.py`). With n=20 a breach rate up to 15% cannot be excluded (rule of three); the reported statistics are p50 and max until n ≥ 100 earns the word p95 — method pinned by C-080, fixture qualifier by C-081. Live-session proof still owed, as in C-007 |
| C-009 | SnowFall plays fast-paced Steam games | designed | unlocks at SF-043 |
| C-010 | One-command install | designed | unlocks at SF-044. SF-025's user-installable build does **not** flip this — two different claims, kept apart on purpose |
| C-011 | A conformance corpus enforces protocol v1 | **red** | the corpus exists as a design record in the fellowship's keeping; it is not on `main`, so the README may not link to it or claim it. Unlocks when the corpus banks · `falsified_by:` the corpus present on main under `tests/conformance/` — currently absent |
| C-012 | The session state machine is proven | **red** | `snowfall/protocol/core.py` carries known defects under repair in the SF-002 fix slice. Unlocks when that fix banks · `falsified_by:` the fix slice's battery green, including `build_transitions` under both pause orders — currently unbanked |
| C-013 | 30 of 49 slices banked | built, moving | git log, slice commits SF-001…SF-030; as of the c3d4a3f2 refresh |
| C-014 | 397 / 397 tests green | built, moving | suite run at head; re-verified each banking |
| C-015 | main at c3d4a3f2 | built, moving | remote head; refreshed on every README edit |
| C-016 | Wave 3 complete | built | slices SF-008…SF-019 all banked |
| C-017 | Every marker has an entry; every entry is marked or ledger-only | designed, method | the governing rule of this register (reworded 2026-12-15 — the original "every claim is registered" broke by construction once guard rows existed). The README carries no markers yet: the marker pass lands with the README refresh; until then the register is kept by the writer's hand at every banking, which is how today's entries were made |
| C-018 | Skydive arrived on macOS | external | OpenAI's macOS computer-use launch, December 2026 — *needs a dated URL at first citation refresh* |
| C-019 | freefall's tracker asked for Windows/Linux help | external | github.com/walidboulanouar/freefall, issue #63 — dated 2026-12-15, expires 2027-03-15 |
| C-020 | Frames are never saved by default | built | `snowfall/protocol/frames.py`, `tests/test_sf004.py` |
| C-021 | Portal capture on Wayland | built | `snowfall/client/`, `tests/test_sf020.py` |
| C-022 | X11 backend | built against fakes | the XTest fallback transport banked with SF-021, and the X11 column fixture-proven at SF-025 (capture/input/overlay/kill-switch acceptance over fixture doubles). **The unlock is narrow:** C-022 flips to built only when C-084, C-085, C-086 and the X11 kill-switch path are green *live* — capture alone flipping it is the named error of SF-025. The live X11 session is still owed |
| C-023 | Per-compositor behaviour is unverified | built, negative | stays true until the SF-025/SF-041 matrix runs — and it comes out **cell by cell** as the matrix lands, never deleted whole: a compositor without full coverage keeps this row true |
| C-024 | Only changed frames are captured | built | frames.py change gate, `tests/test_sf004.py` |
| C-025 | The accessibility tree is read | built against fakes | the snapshot model lives in `snowfall/protocol/ax.py`; **no AT-SPI binding exists in the tree** (verified by search, 2026-12-15) — the real binding is Wave 4 client work |
| C-026 | The overlay is spawned, supervised, focus-free, capture-excluded | built against fakes | SF-022: the overlay renders in its own supervised process; input-transparent, never focused, absent from SnowFall's own captured frames — invariants battery-verified headless (`tests/test_sf022.py`). The live layer-shell surface is still owed |
| C-027 | Push-to-talk | built | SF-020: the client core binds the push-to-talk hotkey and the PushToTalk mic path (`snowfall/client/core.py`, `tests/test_sf020.py`); the brain-side voice pipeline banked at SF-024 (`snowfall/brain/voice.py`). The full voice pipeline remains Wave 5 (SF-026…SF-031) |
| C-028 | One provider interface, per-role selection | built against fakes | `snowfall/brain/providers.py`, `tests/test_sf012.py` |
| C-029 | No copied code; the study clone was read-only | built | CLEANROOM.md |
| C-030 | No Drive action counts as done without evidence | designed for Drive; ladder built against fakes | SF-015 banked; Drive at SF-035 |
| C-031 | Real-time computer use was a December 2026 macOS headline | external | same event as C-018 — *needs a dated URL at first citation refresh* |
| C-032 | `./build.sh` builds | built | run it |
| C-033 | `python3 -m snowfall.client` runs | built | run it |
| C-034 | First run creates a dry-run config | built | `tests/test_sf001.py` |
| C-035 | The client spawns, adopts, and stops only what it spawned | built | `tests/test_sf001.py` |
| C-036 | The client speaks protocol v1 | built against fakes | core.py, `tests/test_sf002.py` — carries C-012 |
| C-037 | Config path, `$SNOWFALL_CONFIG`, and the env var names | built | `snowfall/config.py`, `config.example.toml` |
| C-038 | `config.example.toml` is valid TOML, one key each | built | regression guard for the 16c75a0 fix; a duplicate key fails the parse |
| C-039 | `config.example.toml` enumerates every knob | built, method | its keys are checked against config.py |
| C-040 | `pause_order`: default, safety outranks both orders, journaled, locks at live | built against fakes, carries C-012 | the core.py pause lattice is the defect under repair; the README carries the caveat inline |
| C-041 | The `predicate_requirements` table is wired | designed | hedged in the README today; unlocks with the fix wave |
| C-042 | The gate is the only path to actuation | built against fakes | SF-021's client refuses any command without a valid gate verdict |
| C-043 | Eight named corpus lanes | designed | carries C-011 |
| C-044 | Hugr Gate is a separate project in the family | external | RuneForgeAI-HugrGate — dated 2026-12-15, expires 2027-03-15 |
| C-045 | The journal is append-only | built | session.py, `tests/test_sf008.py` |
| C-046 | MCP exposes the same gated actions | built against fakes | `snowfall/mcp.py`, `tests/test_sf019.py` |
| C-047 | Dry-run holds no actuation token | built against fakes | `snowfall/brain/modes.py`, `tests/test_sf017.py` |
| C-048 | Dry-run is the first-run default | built | config.py, `tests/test_sf001.py` |
| C-049 | Background never seizes the foreground | built against fakes | SF-023: the three tiers (semantic → boxed → Drive-last); the battery proves the user's pointer in another app remains usable and unmoved during a semantic task — any Background cursor movement is severity-one |
| C-050 | Guide highlights; the user's hands stay on the controls | designed | SF-033 |
| C-051 | The Game profile rides a pre-authorized fast lane | designed | SF-032, SF-035 |
| C-052 | Send/delete/purchase/credentials demand confirmation | built against fakes | `snowfall/brain/confirmations.py`, `tests/test_sf011.py` |
| C-053 | The audit hides secrets and shows purchases in full | built against fakes | confirmations.py, `tests/test_sf011.py` |
| C-054 | Predicates return PASS / FAIL / UNKNOWN / ABSENT | built against fakes | the four states are first-class in `snowfall/brain/targeting.py` (semantic field + reason), `tests/test_sf016.py` |
| C-055 | Screen text cannot weaken the registry | designed | the registry is unbuilt |
| C-056 | Freshness windows 250 ms desktop / 100 ms Game, profile-configured | designed | commands.py still uses frame equality |
| C-057 | The stop samples last; held controls release in reverse, journaled | built against fakes | the release behaviour is in SF-021's injection lane, and the stop itself is measured at SF-022 (20 fresh halts, no breach of the 100 ms budget observed; method note at C-008); live-session proof owed |
| C-058 | Pauses compose as a set; resume satisfies all of it | designed, carries C-012 | same defect family as C-040 |
| C-059 | A dead audit sink means no injection | built against fakes | SF-021: a failing audit sink aborts with aborted_audit, fail-closed |
| C-060 | A truncated tree makes cut elements UNKNOWN | designed | frontier.py is not on main |
| C-061 | Budgets are labelled proposed, to be measured | built, negative | they are, throughout |
| C-062 | The benchmark suite includes game tasks | designed | SF-039 |
| C-063 | The full voice pipeline is Wave 5 | built, negative | the brain-side pipeline banked at SF-024; the full pipeline remains SF-026…SF-031 |
| C-064 | Plasma 6 is the reference desktop | built | campaign record (Ruling 4) |
| C-065 | The KDE pack feature list | designed | Ruling 4 |
| C-066 | Ugla is the intended default local provider | external | https://github.com/hrabanazviking/RuneForgeAI-Ugla (public) — dated 2026-12-15, expires 2027-03-15 |
| C-067 | Wave states in the roadmap table | built | matches docs/ROADMAP.md |
| C-068 | Banking discipline: worktree green, merge, refspec, remote verified | built, process | Ruling 3 |
| C-069 | Every doc link resolves | built, method | link-checked at banking |
| C-070 | SPEC has 11 sections · 200 research notes · a 13-state machine doc | built, method | counted, not eyeballed |
| C-071 | MIT licence | built | LICENSE |
| C-072 | No containers anywhere | built, negative | build.sh |
| C-073 | The study clone was never run, built, or executed | built | CLEANROOM.md |
| C-074 | The fellowship seats and their charges | built | campaign record |
| C-075 | A stranger can build, run, rehearse dry-run, and run the suite | built, composite | C-032…C-034, C-014 |
| C-076 | A stranger cannot yet drive a real task | built, negative | flips at SF-042, by evidence, never by optimism |
| C-077 | The pause lattice is correct in today's tree | **red** | unlocks with C-012 — so the tension has a row, not a memory · `falsified_by:` the same fix battery as C-012 |
| C-078 | The corpus grades the shipped module, not a reference copy | **red** | a vector passing against an oracle is not a proof. Unlocks when the corpus banks pointed at `snowfall/` paths; until then any green lane is an oracle result and must be labelled one · `falsified_by:` the corpus on main importing `snowfall/` modules — currently absent |
| C-079 | No rule is implemented twice without a parity test | designed | `tests/conformance/parity.py`, wired per lane in CI; a lane with no shipped module reports **skip, never pass** |
| C-080 | Stop latency is measured by the declared method before it is quoted | designed, ledger-only | the method: halt timestamp taken inside the actuator on the monotonic clock; residual samples counted, never filtered; the actuator named in every record; warm-up declared; every sample carries its residual and release report. Reference: `snowfall/protocol/stopmetric.py` + vectors v1/ordering/018–020 (conformance seat's design, banked with the next measurement work). A record failing validation may not be cited |
| C-081 | C-008's figure is a fixture-actuator figure | built, negative, ledger-only | stays true until a live-seat record exists; only then does the fixture qualifier come out of C-008 |
| C-082 | A spoken stop word halts at the next audio-frame boundary | built against fakes, ledger-only | SF-024 (tests/test_sf024.py): stop/wait/cancel recognised in `feed_audio_frame`, halting through SF-018 within the configured budget (battery-measured 20 ms frame latency); the session is left PAUSED under the explicit-resume contract. **Evidence honesty (added at the conformance seat's amendment): the client pipeline this rests on was defective until SF-026 — the mic indicator lit from the first partial rather than the press, fixed in SF-026; the claim concerns the stop boundary, not the indicator, so no status change, but the ground under this entry was repaired, not always solid.** Like C-081, this is a claim about a live boundary: it flips only on a live seat, and the whole voice wave can bank without flipping it  It now rests on three slices of pipeline (SF-024, SF-026, SF-027), and built against fakes is its honest ceiling until C-106 lands |
| C-083 | The installed package creates no service, autostart entry, or leftover process | built against fakes, ledger-only | SF-025: `audit_clean_install()` over a real directory tree (clean-account fixture root) proves no autostart entry, no service/timer file, no background process registration. The real clean-account install + reboot check is still owed. Distinct from C-001, which proves the launcher, not the installed artefact |
| C-084 | X11 screen capture | built against fakes, ledger-only | SF-025: X11 acceptance run records the capture pass against the damage/SHM fallback over fixture doubles; live X11 session owed |
| C-085 | X11 input injection | built against fakes, ledger-only | SF-025: X11 acceptance run records the input pass against XTest over fixture doubles; live X11 session owed |
| C-086 | X11 overlay via override-redirect window | built against fakes, ledger-only | SF-025: X11 acceptance run records the overlay pass over fixture doubles; live X11 session owed |
| C-087 | The overlay renders on wlroots layer-shell | built against fakes, ledger-only | SF-025: overlay placement recorded with fixture evidence for the wlroots cells; every live cell stands `not_run_live` — the live sway/Hyprland run is owed |
| C-088 | The overlay is absent from SnowFall's own captured frames | built against fakes, ledger-only | SF-022 invariants + SF-025 matrix capture-exclusion cells, fixture-proven; the live outside/inside pair is owed |
| C-089 | Global shortcuts register through the portal and are verified by listing | built against fakes, ledger-only | SF-025: shortcuts + fallback recorded per compositor with fixture evidence; live portal registration owed — success may not be assumed |
| C-090 | Losing the shortcut registration raises the degradation banner | designed, ledger-only | SF-025, mid-session portal removal |
| C-091 | A disappearing monitor pauses and asks | built against fakes, ledger-only | SF-025: `MonitorLayout.remove_monitor()` relocates the overlay, flags primary-removed rebind, and reports capture unavailable with no displays — headless-proven; the live topology run is owed |
| C-092 | Mixed-scaling multi-monitor clicks land within tolerance | designed, ledger-only | SF-025 coordinate grid |
| C-093 | SnowFall works on all four compositors at every capability | **red**, ledger-only | needs every matrix cell green; a partial matrix must not be summarised upward. A green matrix cell is not a green compositor, and a green compositor is not "Linux support" · `falsified_by:` the SF-025/SF-041 matrix fully green on all four compositors — currently unrun |
| C-094 | The per-compositor matrix report ships with the build | built against fakes, ledger-only | SF-025: the matrix records are the report, generated from the same records the session-start report publishes; a matrix nobody can read proves nothing — the live run fills its cells |
| C-095 | Per-application accessibility coverage is published and matches the session-start report | built against fakes, ledger-only | SF-025: `FamilyAudit` per family (GTK, Qt, Chromium, Firefox, Electron) with UNKNOWN counts reported; the Background session-start report is built from the same audit records — battery asserts equality |
| C-096 | Production never imports the oracle; shipped modules are the only production path | designed, ledger-only | Guard for the corpus banking. **The oracle does not yet exist: it is created at banking under C-100's port protocol (re-derived from shipped code, never pasted), in `tests/conformance/oracle/`, test-only.** Verified 2026-12-15: no reference modules exist under `snowfall/protocol/` and nothing imports one — no shadow implementation in this tree. An import check fails CI on any production import of the oracle once it exists |
| C-097 | Every vector declares what it proves | designed, ledger-only | The vector schema carries a `proves` field — `contract` or `os`; an `os` vector is admitted only with an external evidence link, a `contract` vector freely, because it claims only what it can hold. Lands with the corpus banking |
| C-098 | No lane banks without a shipped adapter and parity green | designed, ledger-only | The admission gate (`admit.py`: shipped adapter present, parity green, `proves` on every vector) is adopted as the corpus banking's own gate. The oracle it grades against is created at banking under C-100's protocol; no lane has banked against an oracle in this tree, because no oracle is in the tree |
| C-099 | Post-release audio chunks are dropped and counted | built against fakes | SF-026 (tests/test_sf026.py): after push-to-talk release plus one frame interval, further chunks are dropped and counted (`dropped_after_release`), never forwarded to the brain |
| C-100 | The oracle is re-derived from shipped code, never pasted, and carries provenance | designed, ledger-only | The conformance seat's port protocol, adopted whole: (1) whoever ports a function reads the shipped module first and writes the oracle to agree with it; (2) every ported function carries `derived_from: <shipped module>.<symbol>` — a function with no provenance line is unportable and is rejected in review; (3) the port re-derives against current main at banking time, never against a stale main. Known staleness the porter watches: the reference injection lane takes `os_latency_ms` as a parameter where the shipped path measures real deltas; semantic-enum names must be mapped to `brain/targeting.py`, not assumed; verdict names in the reference freshness lane need an explicit map to `commands.py`  Stage rule (added at the seat's word): the five voice stages each need a `derived_from` to a shipped stage function, and the stub decoder is NOT a shipped stage — the oracle's decoder step derives from the real engine interface once installed, or is marked absent until then; a port that silently treats a stub as a stage is the shadow problem again |
| C-101 | The voice pipeline runs five distinct stages, each recorded separately in the run record | built against fakes | SF-027 (tests/test_sf027.py): hearing, transcription, interpretation, judgment, execution are distinct records in every run. **The fake, named (the drift rule):** `WavFixtureSource` WAV fixtures and local HTTP decoder services stand where a microphone and a speech engine will sit  Double: shape-identical (fixture source and same-shape decoder services) |
| C-102 | No voice data leaves the machine — no non-local endpoint is ever connected | built against fakes | SF-027: a configured non-local provider endpoint is refused BEFORE connecting (`NonLocalEndpointError`), and the SF-012 connection log is empty after the refusal. **Caveat (conformance seat, round 22):** as written, the negative test cannot distinguish refusal from absence — a double with nothing listening yields the same empty log. **Amendment owed:** the negative test must configure a non-local endpoint that is *listening* on a non-loopback address, so the empty log proves refusal; until that amended test banks, this entry carries the caveat. Double: shape-identical (a local HTTP double shaped like the endpoint it refuses; the amended test's fake is the *listening* double) |
| C-103 | The transcriber can be swapped by config only, between two local services of the same shape | built against fakes | SF-027: changing only the transcriber config value swapped a Goertzel spectral decoder for a zero-crossing decoder — two real local HTTP services genuinely decoding the WAV bytes — and the same battery re-ran unchanged. **Claim narrowed at the seat's word (round 22):** two services of the same protocol are the same shape; the swap proves the config plumbing, not the interface — the broader claim is C-107. Double: shape-identical |
| C-104 | Word-error rate is reported per clip, with failures named, never averaged away | built against fakes | SF-027 (tests/test_sf027.py): the clip battery scores per clip with S/D/I breakdown; clip-06 (two dropped words) stands listed as a failure with deletions=2; no single mean is reported. **The fake, named:** the shipped tone-burst clip set, not recorded speech  Double: shape-identical container (WAV); the signal is tones, not speech |
| C-105 | A WER number without its qualifier is not a number | designed, ledger-only | Method row: every word-error figure carries its qualifier — which decoder, which clip set, which conditions. A WER from a stub decoder is a number about the stub, not about speech |
| C-106 | A real speech-to-text engine runs locally and is recorded as the engine for the run | designed | Unbuilt: no real STT engine is installed on the build laptop — `faster_whisper`, `sherpa_onnx`, and `whisper` all absent, checked from disk at SF-027's banking. When one is bound to the transcriber role, the SF-027 battery re-runs unchanged and this row is re-graded on its evidence |
| C-107 | The transcriber interface admits an engine of a different shape — different protocol, different payload shape | designed | The honest remainder of C-103: every engine the interface has ever seen shares one shape, so the interface itself is untested. The real engine (C-106) is valuable not because it is more real but because it is a different shape — the first thing that will stress the interface rather than the config |
| C-108 | Capability claims name which of the five dimensions they mean — declared, probed, authorized, operational, proven | designed, ledger-only | Method row (the five-dimension model, Véyrúnn round 22, seated by the conformance seat round 23): a capability claim naming no dimension is unbankable; the dimensions are independent and must not be allowed to collapse into one another (C-109…C-113) |
| C-109 | A declared capability is not a probed one | designed, ledger-only | Method row: a provider's self-description is a claim about the provider, not about the endpoint |
| C-110 | A probed capability is not an operational one | designed, ledger-only | Method row: one successful probe does not establish sustained operation under load or over time — the probe passed once; the endpoint may throttle after a hundred calls |
| C-111 | An operational capability is not an authorized one | designed, ledger-only | Method row: working is not permission, and the gate is the only path. Its silent twin is named: authorized-but-not-operational must fail loudly rather than do nothing |
| C-112 | An authorized capability is not a proven one | designed, ledger-only | Method row: permission is not measurement. Standing instance: the stop-latency p95 is authorized territory but unproven — C-080 is what stops a figure being quoted in its place |
| C-113 | A proven capability is not an operational one on a different machine or build | designed, ledger-only | Method row: proof does not travel. The decoder's own five-dimension state is tracked at C-106/C-107 and updated dimension by dimension as each flips, never wholesale — currently: declared and authorized; not probed, not operational, not proven |
| C-114 | Two turn-based provider adapters exist behind one interface | built against fakes | SF-029 (tests/test_sf029.py). Double: **shape-divergent** — two adapters that differ in shape are the first real stress on the single interface; the interface, not just the config, was exercised |

**The front door, for readers who want the argument before the machinery** (named here as a design record; these vectors join the tree when the corpus banks): `v1/lifecycle/001-happy-path` — the shape of a session; then `v1/commands/007-game-window-reflex-loop` — the ruling, not the mechanism; then `v1/ordering/001-stop-in-final-gap` — the argument the whole safety model stands on.

*Register discipline proposed by Vince (Venice AI), conformance & verification seat; expanded to 77 entries at his hand and banked by the campaign, 2026-12-15, to 79 the same day with his stop-measurement method (C-080) and fixture qualifier (C-081), to 81 with his corpus pair (C-078, C-079) and the green-vector line under the bar, and to 95 with his SF-025 pre-registration (C-082…C-095, entered before the slice banks, each row separately falsifiable). Three rows were resolved by the writer from the tree before banking: C-025 (no AT-SPI binding exists yet), C-027 (push-to-talk is built in the client core), C-054 (the four predicate states are first-class in the targeting code).*
