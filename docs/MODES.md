# SnowFall — Mode Guide

A mode is a promise about what SnowFall may do, enforced by
capability tokens — not a label. The modes the build ships:

<!-- GENERATED:mode-names -->
- `dry-run`
- `guide`
- `background`
- `drive`
- `game`
<!-- /GENERATED -->

- mode `dry-run` — the first-run default. SnowFall plans and shows
  the plan; it holds no input capability and the client builds no
  actuator for it. Promise: nothing you see in dry-run can touch
  your machine.
- mode `guide` — SnowFall watches and advises; like dry-run it holds
  no input capability. Promise: guidance never becomes input.
- mode `background` — SnowFall may act, but only inside the one
  target window its token names, and only through semantic or boxed
  actuators. Presented with any other target, the client refuses.
  Promise: background work stays in its named window.
- mode `drive` — SnowFall acts at your seat through the seat
  actuator its token names, every action still gate-judged.
  Promise: drive never widens its own token.
- mode `game` — the Drive promise plus the gaming fast lane
  (Ruling 2): sustained input inside the game window; anything that
  leaves the game — a purchase, a message, a system change — leaves
  the fast lane and is judged by the Hugr Gate like any other act.

## Changing modes

Lowering a mode is always free, immediate, and effective on the
next step. Raising a mode requires an explicit confirmation that
names the new mode, decided through the Hugr Gate; with no gate
reachable, raising fails closed. Approving a dry-run plan document
approves the document only — it executes nothing and raises nothing.
A dry-run plan expires after the configured plan lifetime or when
the screen materially changes.

The session indicator names the current mode (and the target, in
Background) for as long as the session is acting; it disappears only
at teardown.
