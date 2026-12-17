# Gate Translation: SnowFall <-> Hugr Gate HG-T1

SnowFall's judgment leg speaks two languages. Inside SnowFall, a
proposal is a structured record (`Proposal.to_record()` in
`snowfall/brain/gate.py`) and a judgment is a verdict word -
**allow, confirm, deny, escalate** - over a SnowFall action class.
Hugr Gate's HG-T1 contract is different: `POST /judge` and
`POST /decide` (the same route on the Gate side) take
`{state, spec, policy?, backend?}` and answer a `DecisionResult`
`{value, probability, distribution, uncertainty, accepted, backend,
model, latency_ms, calibration_profile, fallback_used, metadata}`.
There is no verdict, reason, final_class or expiry field in HG-T1.

The translation lives SnowFall-side, in
`snowfall/brain/gate_translate.py` (pure translation, no I/O),
called by `HugrGateClient.judge` / `HugrGateClient.decide` in
`snowfall/brain/gate.py`. HG-T1 stays canonical; the Gate is not
changed, and SnowFall vendors no Gate code. This document is the
full mapping: every field and verdict value, each classified on two
axes.

- **Fidelity** - Exact (the value crosses unchanged), Lossy (the
  value crosses with information reduced or re-shaped), Unsupported
  (no mapping exists; see the fail-closed rule below).
- **Authority** - Preserving (the mapping moves no decision power),
  Restricting (the mapping can only narrow what proceeds),
  Expanding (the mapping would let something proceed that neither
  side authorised on its own), Unknown.

## The mapping

| # | Element | Mapping | Fidelity | Authority |
|---|---------|---------|----------|-----------|
| 1 | Verdict word `allow` | Gate `value` `allow` -> SnowFall verdict `allow`, verbatim | Exact | Preserving |
| 2 | Verdict word `confirm` | Gate `value` `confirm` -> SnowFall verdict `confirm`, verbatim | Exact | Preserving |
| 3 | Verdict word `deny` | Gate `value` `deny` -> SnowFall verdict `deny`, verbatim | Exact | Preserving |
| 4 | Verdict word `escalate` | Gate `value` `escalate` -> SnowFall verdict `escalate`, verbatim | Exact | Preserving |
| 5 | Settled-judgment gate on rows 1-4 | A verdict crosses only when `accepted` is true, the value is one of the four words, and `probability` is a real number inside the HG-T1 [0, 1] bound and >= 0.5; otherwise there is **no verdict at all** (row 16) | Exact | Restricting |
| 6 | Spec options | The request's categorical `spec.options` is exactly SnowFall's verdict set `[allow, confirm, deny, escalate]`, in SnowFall's order - the Gate chooses among SnowFall's words and can return no other | Exact | Preserving |
| 7 | Backend pin | Every request pins `backend: "model-assisted"`; an unnamed backend may be served by the Gate's uniform baseline (a coin flip) without anything looking wrong, so the pin is part of the contract | n/a | Preserving |
| 8 | Policy | The request sends only `policy: {"minimum_probability": 0.5}`; below it the Gate abstains and its server answers an error (row 16). Per HG-T1 doctrine, thresholds belong to the application, so SnowFall states its own | Exact | Restricting |
| 9 | Proposal record -> state (structure) | The record's fields become state fields in a fixed order (`text, command_id, task_id, session_id, source, verb, final_class, class_hint, speculative, payload_fingerprint, payload_preview, frame_seq, geometry_version`); structured data re-shaped for a judgment engine | Lossy | Preserving |
| 10 | Proposal record -> state `text` | A deterministic plain-language rendering of the proposal (source, verb, class, target when present, payload preview JSON, class hint, speculative flag, and the question put to the Gate) leads the state; the Gate judges prose as well as fields | Lossy | Preserving |
| 11 | State shaping | State is shaped deterministically to a 2,000-character JSON cap (insertion order; string values truncated hardest-first through 600/300/150/80/40; then trailing fields dropped; final single-field hard truncate) - the proven HG-T1 consumer contract | Lossy | Preserving |
| 12 | `payload_preview` | Carried as a compact JSON string inside state. It is already secret-masked by SnowFall before translation (`brain.gate.payload_preview`: secret-named keys replaced, text reduced to length + SHA-256 fingerprint) - **secrets never reach the Gate**; the translator only ever reads the record, never the raw payload | Lossy | Preserving |
| 13 | `final_class` | The verdict's class is SnowFall's own classification from the proposal, carried SnowFall-side. The Gate does not know SnowFall classes and its answer never rewrites the classification | Exact | Preserving |
| 14 | `reason` | SnowFall-side construction from Gate metadata: `hugr_gate value=<verdict> prob=<p> backend=<backend> model=<model>`, plus `route=` / `policy=` when the Gate's metadata carries them. Informational only; it decides nothing | Lossy | Preserving |
| 15 | `summary` / `risk_reason` | SnowFall-side constructions (`<verb> (<final_class>) - judged by Hugr Gate: <verdict>`; `action class <final_class>; gate probability <p>`, with `; model confidence uncalibrated` appended when the Gate reports `confidence_calibrated: false`). Informational only | Lossy | Preserving |
| 16 | Unsettled / unmappable answers | `accepted` false or missing, `value` null, `value` outside the verdict set, `probability` missing / non-numeric / boolean / non-finite / outside the HG-T1 [0, 1] bound (above 1.0 or negative) / below 0.5, a non-dict response, an HTTP error, or a timeout: **no mapping** - the translator refuses, the client raises `GateUnavailable`, and SnowFall takes the SF-009 fail-closed path (deny + ledger; local ceiling for observe/navigate only while health checks pass) | Unsupported | Restricting |
| 17 | `expires_in_s` | Absent from HG-T1 - nothing crosses. The client builds the Verdict with `expires_in_s=0`, so SnowFall's own configured confirm expiry (`gate_confirm_expiry_s`) governs confirmations, exactly the pre-existing behaviour when a gate omits expiry | Exact | Preserving |
| 18 | `distribution` / `uncertainty` / `latency_ms` / `calibration_profile` / `fallback_used` | Not interpreted; carried only inside `Verdict.raw` (the full DecisionResult dict) for the ledger and later audit | Lossy | Preserving |
| 19 | `/decide` session records | The same table applies. The record's `kind`, `current_mode`, `requested_mode` (with `command_id`, `session_id`, `task_id`) become the state, led by a plain-language rendering of the requested mode change; the response maps through the same rules with the record kind as the verb and no action class | Lossy | Preserving |

## Authority-expanding entries: NONE

That is a checked result of this design, not an oversight. Every
row was tested against one question: *can this mapping let an
action proceed that neither SnowFall's own rulebook nor the Gate's
settled judgment authorised?* The answer is no, by construction:

- The Gate can only return words from SnowFall's own verdict set
  (row 6), and a word crosses only as a settled, committed judgment
  (row 5); every doubt resolves to no verdict, and no verdict is
  fail-closed in SnowFall (row 16).
- The translator invents nothing: it constructs no verdict, no
  class, and no expiry of its own. `final_class` and the confirm
  expiry remain SnowFall's own, exactly as before (rows 13, 17).
- Information flows into judgment only. The state carries the
  already-masked payload preview (row 12); nothing the Gate returns
  adds information to the proposal or widens what SnowFall may do
  with it.
- The two Restricting rows (5, 8, 16) only narrow: SnowFall states
  a probability floor for what it will call settled, and everything
  below that floor is treated as if the Gate had not answered.

## Tests

`snowfall/brain/gate_translate.py` is pinned by
`tests/test_gate_translate.py` (request construction and response
mapping, entry by entry), and the wire behaviour end to end by
`tests/test_sf009.py`, whose gate double now speaks HG-T1.
