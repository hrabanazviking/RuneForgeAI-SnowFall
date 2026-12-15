# Overlay and client kill switch (SF-022)

## Overlay process
Separate process (`python -m snowfall.overlay --hold`), supervised by the client as a plain child process - no service units. Renders: ghost cursor, element highlights, annotations, numbered badges/labels, mode badge, confirmation countdown display, always-available stop button, degradation banner.

Compositor strategy:
- wlroots (sway, Hyprland, ...): wlr-layer-shell surface on the overlay layer, empty input region, keyboard interactivity none.
- GNOME (Mutter) / KDE (KWin) fallback: layer-shell is unavailable there, so an override-redirect stays-on-top transparent window carries the same invariants.

Invariants on both strategies: input-transparent, never takes focus, excluded from capture - SnowFall's own captured frames never contain the overlay, while screenshots taken outside SnowFall do.

## Kill switch - four trigger surfaces, one shared cleanup
1. Hard-stop chord: double Escape within `esc_window_s`, or hold Escape for `esc_hold_s`, or the remappable fallback chord (`fallback_chord`, default Control+Alt+Escape). Bound through the global-shortcuts portal where available and verified by listing the registered shortcuts - never assumed. On sway/wlroots, compositor `bindsym` lines bind the chord to the stop command; on X11 the client takes key grabs.
2. Overlay stop button. 3. Voice stop. 4. CLI / D-Bus stop.

Every surface calls the SF-018 InterruptController hard stop: it bumps `stop_epoch` (the SF-021 injection path re-samples it before every event) and runs the one shared SF-018 cleanup routine. No second cleanup path exists.

Portal loss degrades loudly: the overlay banner states the stop shortcut is unavailable and unattended actuation is blocked until a working hard-stop path is verified again by listing.

## Latency budgets (measured and published by LatencyReport)
- chord to actuator halt: 100 ms at p95
- pointer preemption halt: 50 ms
- no synthetic actuation event after the halt timestamp (releases are cleanup, not actuation)
- held keys/buttons released inside the halt budget
- teardown within 500 ms, input stops before network teardown begins

All kill-switch settings live in the `[killswitch]` config section or `SNOWFALL_KILLSWITCH_*` environment variables - nothing is hardcoded.
