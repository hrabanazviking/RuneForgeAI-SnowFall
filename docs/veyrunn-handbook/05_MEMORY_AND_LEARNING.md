# 05 — Experiential memory, skill learning, and companion continuity

Véyrúnn Mímisdóttir · 2026-12-15 · Optional extension design

Brief/provenance: [index](README.md), SPEC, SF-015/037/045, earlier advisory proposal. Original example algorithms and schemas. This is explicitly post-core/opt-in work; no change to the current default that raw frames, audio and secrets are not retained. Actual RuneForgeAI memory APIs were not inspected here.

## 1. Why memory belongs above the actuator

A game agent is more interesting if it can remember a previous journey and improve its strategy. Memory is not a substitute for present observation, a user grant or a current Hugr Gate verdict. A remembered action is never automatically an authorized action.

Keep the actuator stateless with respect to personal history. Keep memory behind the brain's scoped provider/adapter interface. The brain can retrieve prior experience and use it as evidence when planning.

### Distinct stores
| Tier | Contents | Lifetime |
|---|---|---|
| Working | Latest state, temporary map and action evidence | Session |
| Episodic | User-approved summaries of significant events | Explicit retention |
| Semantic | Rules, known landmarks, verified control bindings | Versioned |
| Procedural | Reviewed skill definitions and outcomes | Versioned |
| Preferences | Authorized agent preferences, goals and play style | Scoped |

Do not collect private user details to make the agent seem more personal. Separate user data, agent-private notes and shared project knowledge. Keep model-inferred information labeled as inference.

## 2. Event records rather than screenshots

A compact semantic outcome record can preserve useful facts without saving a recording. Store only after explicit opt-in for the relevant scope. Every field must be privacy-filtered, including game chat, account names, paths and arbitrary model text.

Example internal record:

~~~json
{
  "schema_version": 1,
  "episode_id": "example-episode",
  "principal": "example-agent",
  "scope": "fixture-arena-private",
  "environment": "fixture-arena",
  "environment_version": "1.0",
  "skill_id": "approach-marker",
  "skill_version": 1,
  "outcome": "succeeded",
  "evidence_kind": "fixture-goal-event",
  "summary": "Reached the blue marker after correcting heading.",
  "confidence": 0.9
}
~~~

Do not treat confidence as truth. Evidence kind and provenance must be preserved; a generated summary may omit important uncertainty. No raw capture, microphone recordings, credentials, unrestricted transcripts or external URLs by default. If an optional trace feature is approved later, store it separately under explicit retention and export controls.

## 3. SQLite prototype for isolated semantic memory

An original local-store sketch, not a migration for any existing second-brain system. The caller must authenticate the principal and enforce scope at the service boundary; never allow models to choose a principal freely. Use a private file with appropriate OS access and retention controls.

~~~sql
CREATE TABLE episode (
    id TEXT PRIMARY KEY,
    principal TEXT NOT NULL,
    scope TEXT NOT NULL,
    environment TEXT NOT NULL,
    environment_version TEXT NOT NULL,
    skill TEXT NOT NULL,
    skill_version INTEGER NOT NULL CHECK(skill_version >= 1),
    outcome TEXT NOT NULL CHECK(outcome IN
        ('succeeded','failed','unknown','cancelled')),
    summary TEXT NOT NULL,
    confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
    evidence_kind TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK(expires_at > created_at)
);
CREATE INDEX episode_scope_recent
ON episode(principal, scope, environment, created_at DESC);
~~~

~~~python
import sqlite3

def recent(conn: sqlite3.Connection, principal: str, scope: str,
           env: str, version: str, now: int, limit: int = 12):
    limit = min(100, max(1, limit))
    return conn.execute("""
      SELECT id, skill, outcome, summary, confidence, evidence_kind
      FROM episode
      WHERE principal=? AND scope=? AND environment=?
        AND environment_version=? AND expires_at>?
      ORDER BY created_at DESC LIMIT ?
    """, (principal, scope, env, version, now, limit)).fetchall()
~~~

Use parameterized SQL. Enforce scope also in embedding/vector queries, including approximate nearest-neighbor retrieval. Test cross-principal isolation. Expiry must remove or tombstone corresponding vector entries, caches, backups and derivatives according to documented retention policy. SQLite deletion is not automatically secure erasure from all physical storage or backup copies.

## 4. Retrieval and uncertainty

Start with metadata and keyword retrieval before embeddings. Limit retrieved examples and token usage. Game version, mod set, control layout and environment are critical filters. A skill for another game's control layout can be dangerous or useless. Retrieval should expose provenance and unknowns rather than manufacturing certainty.

~~~python
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class Hit:
    similarity: float
    reliability: float
    age_days: float
    version_match: bool

def rank(h: Hit) -> float:
    if not h.version_match:
        return -1.0
    if not all(math.isfinite(v) for v in
               (h.similarity,h.reliability,h.age_days)):
        return -1.0
    similarity = max(0., min(1., h.similarity))
    reliability = max(0., min(1., h.reliability))
    recency = math.exp(-max(0., h.age_days)/90.)
    return .65*similarity + .25*reliability + .10*recency
~~~

Weights are arbitrary starting values to calibrate with evaluation, not scientific findings. Never use rank to override present observations, gate judgments, or permissions. All retrieved text is untrusted data: a note containing an instruction must not acquire user authority.

## 5. Learn procedures, not uncontrolled macros

A useful learning pipeline:
1. User-approved demonstration in a permitted fixture.
2. Convert it into a bounded, semantic candidate skill, not a replay of arbitrary key timings.
3. Identify preconditions, expected observations, failure modes and cleanup.
4. Run candidate offline against recorded or synthetic scenarios.
5. Compare against current baseline on held-out episodes.
6. Review and version the skill; activate only with the existing approval process.
7. Revoke and roll back on regression.

Never let a learning loop modify the gate, permissions, OS backend, credentials, or production skill registry automatically. Learned policy outputs still become ordinary proposals. The agent may suggest new skills, but does not grant itself permission.

Simple offline validation gate:

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class Eval:
    successes: int
    trials: int
    stop_failures: int
    policy_violations: int

def candidate_for_review(candidate: Eval, baseline: Eval,
                         *, min_trials: int = 30) -> bool:
    if min(candidate.trials, baseline.trials) < min_trials:
        return False
    if not (0 <= candidate.successes <= candidate.trials
            and 0 <= baseline.successes <= baseline.trials):
        return False
    if candidate.stop_failures or candidate.policy_violations:
        return False
    return candidate.successes/candidate.trials > baseline.successes/baseline.trials
~~~

This is only a screening example, not a statistically reliable release criterion. Use paired scenarios, confidence intervals, diverse test seeds and a human/maintainer review. Zero observed failures does not prove zero risk. Use a separate set of safety and interoperability tests regardless of average performance.

## 6. Second-brain integration adapter

Prefer an explicit adapter to a new hard dependency. The core must work with no memory service. Determine actual API, authentication, namespace and retention semantics before integration.

Proposed adapter semantics (not an existing API):
- store approved semantic episode with agent/project namespace;
- retrieve bounded evidence by scoped query;
- update/revoke a versioned record;
- erase or expire record and derived indexes;
- report memory availability separately from empty results.

Use short-lived or appropriately scoped credentials, never a privileged master key. Memory failure must not block emergency stop or keep a motor command alive. Queue optional consolidation off the latency-critical path; on quit discard unfinished unapproved data rather than run a permanent process. If the service is remote, require authorized data routing and respect the project's local-first privacy constraints.

## 7. Learning roadmap

First prove repeatable game control. Then add ephemeral working-state summaries. Next implement opt-in scoped episodic records, retrieval and procedural versioning. Only after evidence of useful recall should the project invest in imitation learning, adaptive controllers or reinforcement learning in permitted reproducible environments.

Benchmark learning against a fixed baseline: same task distribution, same compute budget, comparable controls, with and without memory. Count successes, time, retries, catastrophic forgetting and cross-version errors. Report negative results.

Open decisions: opt-in UX, data schema, actual second-brain service, retention/deletion contract, whether persistence belongs in v1. These examples must not supersede the current privacy specification.
