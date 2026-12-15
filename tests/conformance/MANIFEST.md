# Conformance corpus — manifest

Owner: the conformance seat's lane, banked and maintained like code
(revisions land with vectors, never silently). Runner:
`run_conformance.py`; cross-checks: `check_table.py`, `check_default.py`.

| Lane | Vectors | Grades (shipped modules) | Owner slice |
|---|---|---|---|
| lifecycle | v1/lifecycle/001-017 (incl. 006-T/006-F variants as 006/007, 009, 010, 011) | `snowfall/protocol/core.py` — `build_transitions`, `StateMachine` | SF-002 fix wave (SF-049) |
| envelope | v1/envelope/001-005 | `snowfall/protocol/core.py` — `validate_envelope` | SF-002 |
| negotiation | v1/negotiation/001-002 | `snowfall/protocol/core.py` — `SessionPeer` | SF-003 |
| heartbeat | v1/heartbeat/001-004 | `snowfall/protocol/core.py` — `HeartbeatMonitor`/`SessionPeer.check_heartbeat` | SF-002 |
| commands | v1/commands/001-004 | `snowfall/protocol/core.py` — `SessionPeer.receive` | SF-006 |
| requirements | v1/requirements/001-010 | `snowfall/protocol/requirements.py` — `decide`, `validate_predicate_requirements` | Ruling 7 (SF-049) |

Per-slice reading orders (binding on those slices' briefs) are recorded
in the campaign state; the SF-002 fix reading order — lifecycle
006-T/006-F/009/010/011 → transitions.json → check_table under both
orders — is satisfied by this banking: all named vectors exist here and
check_table passes under both orders.
