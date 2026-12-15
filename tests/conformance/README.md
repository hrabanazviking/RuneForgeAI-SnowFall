# SnowFall protocol v1 — conformance corpus

Banked by SF-049 (the pre-gate queue item from the round-34 release
classification, C-172: C-011 + C-078 are release-blocking).

Contract:

- **Frozen vectors.** The JSON vectors under `v1/<lane>/` are the frozen
  expectations for protocol v1. An expectation that disagrees with the
  canonical transition table (`transitions.json`) fails the runner
  immediately. Changing a vector is a protocol version bump, never a
  quiet edit.
- **The corpus grades the shipped module, not a reference copy** (C-078):
  `run_conformance.py` imports `snowfall/` modules only. A vector passing
  against an oracle would be labelled an oracle result, not a proof.
- **Message-level only.** Vectors carry envelopes, transitions, and
  predicate outcomes — no addresses, no hostnames, no user data.
- **Cross-check mode** (`--cross-check`) also runs `check_table.py`
  (transitions.json vs `build_transitions` under both pause orders,
  cell-for-cell) and `check_default.py` (the predicate-requirements
  omission guard).

Lanes in this banking: lifecycle (the setting-driven pause lattice,
STOPPED/FAILED exits, the removed RECOVERING state, journaled order,
parse-fail on a bogus order), envelope (codec discipline), negotiation
(version + pause_order in the created body), heartbeat (loss and
pause escalation under the governing order), commands (LIVE-only
acceptance, live.stop semantics), requirements (Ruling 7's configured
table: refusal follows the table, bogus entries die at parse).

Honest scope note: the 13-state x 31-event cell matrix is specified in
`docs/SESSION_STATE_MACHINE.md` section 6; this corpus grades the
transition graph (all 13 states x both orders, cell-for-cell via
transitions.json) plus message-level behaviour in the lanes above. It
does not yet carry a vector for every one of the 403 state x event
cells — that remainder is a named gap, not a hidden one.
