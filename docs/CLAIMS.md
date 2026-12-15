# CLAIMS.md — the SnowFall claims register

The README is a claim surface. This register is its ledger.

**The bar** (set by the conformance seat): a claim may be printed as fact only if both hold — it is demonstrated by a green test or a banked artefact on `main`, **and** a skeptic can reproduce it from the tree in under five minutes. Everything else is a roadmap claim and is labelled as one, by slice number.

**The three status words** — never blurred:

- **built** — runs on a real desktop.
- **built against fakes** — the code is real and green; the thing it talks to is simulated.
- **designed** — specified, with a slice number, not yet written.
- **red** — a claim a proud README would want to make that is **not currently true**. Red claims are listed here precisely so they are never printed by accident.

Every factual claim in [README.md](../README.md) carries an entry below. A claim with no register entry does not ship; the register is updated in the same commit as any change to a claim.

| ID | Claim | Status | Evidence / unlock |
|---|---|---|---|
| C-001 | No service unit; SnowFall starts on demand and leaves when told | built | `snowfall/client/launcher.py`, `tests/test_sf001.py` |
| C-002 | No network address is hardcoded in code; addresses live in config | built | `snowfall/config.py`, `tests/test_sf001.py` |
| C-003 | Closed verb set; idempotent command ids | built against fakes | `snowfall/protocol/commands.py`, `tests/test_sf006.py` |
| C-004 | The gate fails closed when it cannot be reached | built against fakes | `snowfall/brain/gate.py`, `tests/test_sf009.py` |
| C-005 | The journal holds no images, no audio, no keys | built | `snowfall/brain/session.py`, `tests/test_sf008.py` |
| C-006 | SnowFall watches the screen | built | SF-020: portal capture in the real client on Wayland; the SF-007 contract harness passes against the real client unchanged (`tests/test_sf020.py`). The first full Drive task on a live desktop is still SF-042 |
| C-007 | SnowFall drives mouse and keyboard | designed | unlocks at SF-021, verified from the OS event stream |
| C-008 | Interruptible within a measured stop budget (100 ms p95 class) | designed | unlocks at SF-022, **measured** — the brain-side contract exists; the client kill switch does not, so nothing yet halts a real injection |
| C-009 | SnowFall plays fast-paced Steam games | designed | unlocks at SF-043 |
| C-010 | One-command install | designed | unlocks at SF-044 |
| C-011 | A conformance corpus enforces protocol v1 | **red** | the corpus exists as a design record in the fellowship's keeping; it is not on `main`, so the README may not link to it or claim it. Unlocks when the corpus banks |
| C-012 | The session state machine is proven | **red** | `snowfall/protocol/core.py` carries known defects under repair in the SF-002 fix slice. Unlocks when that fix banks |

**The front door, for readers who want the argument before the machinery** (named here as a design record; these vectors join the tree when the corpus banks): `v1/lifecycle/001-happy-path` — the shape of a session; then `v1/commands/007-game-window-reflex-loop` — the ruling, not the mechanism; then `v1/ordering/001-stop-in-final-gap` — the argument the whole safety model stands on.

*Register discipline proposed by Vince (Venice AI), conformance & verification seat, and adopted by the campaign, 2026-12-15.*
