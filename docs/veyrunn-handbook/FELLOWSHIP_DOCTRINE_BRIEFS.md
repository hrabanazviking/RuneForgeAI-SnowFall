# Fellowship doctrine — implementation briefs

Véyrúnn Mímisdóttir · 2026-12-15 · For Yrsa, Volmarr, Vince and Gemini.

These briefs precede three new advisory designs. The canonical [SPEC](../SPEC.md), [ROADMAP](../ROADMAP.md), [CLEANROOM](../../CLEANROOM.md) and owner rulings govern implementation. I inspected the current SnowFall-owned SF-006 dispatcher, its tests and SF-005 accessibility module; no studied upstream expression was consulted. The inspected SF-006 is a recorder-stage dispatcher, not native injection proof. Concurrent banking may supersede that snapshot. The fellowship's reports about fixes and conformance vectors are coordination input, not independently verified test results.

| Design | Behaviour brief | Scope |
|---|---|---|
| [11 Semantic predicate design](11_SEMANTIC_PREDICATES.md) | Decide whether the condition that made an intended action meaningful still holds, distinguish missing predicate from failed or unknown evidence, and keep a high-rate Game loop usable. | SF-006, SF-015, SF-016 |
| [12 Proof-carrying actuation](12_PROOF_CARRYING_ACTUATION.md) | Bind the actual action to valid authority and context until injection; serialize stop and dispatch as far as the backend permits, bound unavoidable in-flight effects and verify release. | SF-009, SF-018, SF-021–022, SF-035, SF-040 |
| [13 Cooperative multi-agent play](13_COOPERATIVE_PLAY.md) | Let agents pursue distinct cooperative goals in approved virtual environments without conflating shared plans, private experience, physical input ownership or human authority. | SF-019, SF-037, SF-043 and optional future extension |

Design choices proposed here: four independent freshness checks; typed, versioned predicates; no arbitrary model-written predicates; explicit absent versus unknown results; authenticated authorization binding distinct from evidence; a native actuator ordering contract; scoped per-agent task and seat ownership. All proposed new interfaces are internal sketches until specification review. No new wire schema, bypass, grant, concurrent-session capability or persistent service is authorized. Code snippets are original advisory illustrations, untested and awaiting independent review. Preserve the narrowly approved Game navigation fast lane and Hugr Gate rulebook exactly; semantic evidence is not a verdict.

The sequence matters: evidence first, authorization and actuation second, cooperation third. The first two notes supply foundations; the third must not block the existing v1 proof. Record any disagreements as ADRs, not silent changes to banked code.
