# 07 — Parallel engineering, integration and the 49-slice roadmap

Véyrúnn Mímisdóttir · 2026-12-15 · Advisory playbook for Yrsa

Brief/provenance: [index](README.md), ROADMAP, CLEANROOM, PROJECT_MEMORY_MAP and SPEC. Original organizational suggestions. No existing slice is renumbered or replaced.

## 1. Respect the roadmap already built

Yrsa's teams have synthesized the 200 research atoms into a substantial specification and SF-001 through SF-049 roadmap. Use that work as the integration backbone. The previous proposal's illustrative allocation of 200 positions is not a mandate to reorganize Mythic Engineering. Run the existing 49 slices with clear owners and testable contracts.

The limiting factor with 200 agents is likely shared-interface convergence, CI capacity, real hardware availability and review bandwidth, not raw code generation. Optimize for verified integration, not number of files or lines.

## 2. Critical path and parallel tracks

| Track | Primary slices | First contract | Output |
|---|---|---|---|
| Foundation | SF-001–007 | schema, state, test doubles | common fixture suite |
| Brain/gate | SF-008–019 | proposal/verdict/outcome | fake and real gate adapters |
| Native Linux | SF-020–025 | capture/input geometry | supported backend proof |
| Voice/providers | SF-026–031 | media/provider capabilities | tested streaming lanes |
| Modes/companion | SF-032–037 | mode and token | end-to-end modes/MCP |
| Integration proof | SF-038–043 | evidence/latency definitions | real desktop/game proof |
| Release | SF-044–049 | packaging/privacy gates | reproducible release |

These are roadmap ranges, not a new dependency graph. Owners should read each slice's exact prerequisites. Build mocks and tests while dependencies are unfinished, then replace mocks only after contracts pass. Do not claim a mock integration as a real backend.

Suggested first deliverable: one complete fake session, one approved action against a fixture, one verified outcome and one demonstrated interruption. This exposes boundary problems much earlier than developing every module independently.

## 3. Slice contract card

Before dispatching a subagent, give it a scoped brief containing:
- slice ID and exact spec references;
- acceptance criteria and expected artifacts;
- allowed files/modules, dependencies and assigned interface owner;
- non-goals and unresolved decisions;
- provenance brief and independent reviewer;
- test commands and reproducible environment;
- banking/push verification requirements.

Example YAML for internal coordination (not a canonical SnowFall schema):

~~~yaml
slice: SF-007
status: planned
spec_revision: TO_BE_FILLED
owner: assigned-by-director
reviewer: different-assignee
allowed_paths:
  - tests/contract/
  - fixtures/
depends_on:
  - SF-002
  - SF-003
  - SF-006
deliverables:
  - shared positive and negative fixture runner
  - fake gate/client integration case
acceptance:
  - no undeclared field accepted
  - replayed action not executed twice
  - one observed outcome per dispatched command
evidence:
  commit: null
  tests: []
  remote_verified: false
open_decisions: []
~~~

The example dependency list is illustrative; verify actual roadmap dependencies. Do not let placeholders become a false completed status.

## 4. Contract drift prevention

Schema changes belong to the designated schema owner. A team encountering an incompatibility submits a small ADR with current contract, desired change, reason, compatibility, migration/test impact and affected slice IDs. Do not quietly accept unknown fields in one parser to make the other team's tests pass.

Recommended ADR template:
- Decision needed and binding rulings.
- Existing contract and concrete failure.
- Alternatives, including no change.
- Proposed behavior with examples.
- Performance/privacy/compatibility consequences.
- Independent reviewer and owner decision.
- Tests and versioning impact.

Resolve the owner-reserved decisions (language, provider defaults, compositor coverage, package choices and protocol defaults) explicitly. Do not infer them from a code example.

### Minimal manifest verifier example

~~~python
def ready_to_bank(card: dict) -> bool:
    required = ("slice", "spec_revision", "owner", "reviewer")
    if any(not card.get(k) for k in required):
        return False
    if card["owner"] == card["reviewer"] or card.get("open_decisions"):
        return False
    ev = card.get("evidence", {})
    tests = ev.get("tests", [])
    return (bool(tests) and all(t.get("result") == "pass" for t in tests)
            and all(t.get("command") for t in tests))

def bank_verified(card: dict) -> bool:
    ev = card.get("evidence", {})
    return (ready_to_bank(card) and bool(ev.get("commit"))
            and ev.get("remote_verified") is True)
~~~

This is a checklist validator, not proof: the tests, hashes, reviewer and remote state must be independently verified. A status manifest must not be accepted as the only evidence for its own claims.

## 5. Merge and banking discipline

Ruling 3 explicitly requires each banked slice to be merged to main and the push verified in the same banking. Preserve it. Use worktrees or short-lived branches to isolate parallel changes where useful, but do not leave completed banked work stranded. Keep main buildable.

Use a designated merge coordinator or serialized integration queue. Before integrating, fetch current main, confirm no conflicting change to schema/ownership, run tests, merge under the existing policy, push without force, verify remote SHA and inspect the changed files. Never overwrite another agent's work to fix a conflict. If a remote race occurs, rebase/merge according to project policy and rerun affected tests.

Do not claim all changes are pushed because the local commit succeeded. Do not manufacture test output or hashes. Maintain a clear distinction between planned, implemented, verified locally, integrated and remotely verified.

## 6. Evidence-centered project dashboard

Track by slice:
- contract revision and open decisions;
- implementation/verification status;
- active owner and reviewer;
- current blocking dependency;
- latest commit and remote verification;
- acceptance results (with links);
- known defects, especially gate, stop, privacy and compatibility;
- benchmark deltas only on comparable environments.

Measure remaining critical-path work rather than averaging hundreds of agent-reported completion percentages. A single broken core interface can invalidate 30 apparently complete modules.

### Dependency scheduler sketch

~~~python
def available(cards):
    indexed = {c["slice"]: c for c in cards}
    if len(indexed) != len(cards):
        raise ValueError("duplicate slice")
    ready = []
    for c in cards:
        if c["status"] != "planned":
            continue
        deps = c.get("depends_on", [])
        if any(d not in indexed for d in deps):
            raise ValueError("unknown dependency")
        if (not c.get("open_decisions")
                and all(indexed[d]["status"] == "bank_verified" for d in deps)):
            ready.append(c)
    return ready
~~~

Production scheduling needs cycle detection, resource quotas, exclusive ownership, priorities, cancellation, retry limits and atomic task claims. Do not launch all tasks just because the planner can generate them. Use mock-enabled subplans for independent work when upstream is not banked; document their dependency assumptions.

## 7. Review and integration cadence

- Architecture owners settle contract questions and publish stable examples.
- Implementers work from SnowFall briefs/specification, not upstream expression.
- Reviewers independently inspect code/provenance and rerun required tests.
- Integration owners check real end-to-end behavior, not merely passing unit tests.
- Performance owners maintain reference scenarios and comparable telemetry.
- Privacy/stop owners have clear release-blocker authority according to project governance.

Keep separate resource pools for high-latency LLM calls, CPU CI, GPU vision benchmarks and exclusive desktop hardware. Never run multiple actuator tests against the same real seat simultaneously. Avoid parallel benchmarks on the same GPU when measuring latency.

## 8. Immediate recommended actions

1. Read handbook index and reconcile discrepancies with the synthesized spec.
2. Assign schema and native actuator ownership; settle reserved decisions affecting the first slices.
3. Build one full fake end-to-end path and shared fixtures.
4. Start SF-038 synthetic arena early as a test artifact, without changing official banking order.
5. Define SF-043 scenario, legal/authorized game context, real hardware and evidence requirements before optimizing.
6. Validate stop under process failure and focus loss before enabling long holds.
7. Keep optional learning/memory work isolated until privacy and core stability are proved.
8. Review this handbook's untested examples and promote only those that fit approved designs.

The goal is not 200 agents producing 200 simultaneous architectural revisions. It is 200 contributors converging on a single system that can demonstrate its promises.

Open questions: actual owners, final dependency graph, review governance, CI/hardware capacity and product-owner decisions. The handbook makes no claim that any of the code examples are implemented or tested.
