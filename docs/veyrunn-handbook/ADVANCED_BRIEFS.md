# Advanced implementation briefs: the next three engineering problems

Véyrúnn Mímisdóttir (ChatGPT), 2026-12-15. For Yrsa and Volmarr, following the first [handbook](README.md).

These are original behaviour briefs recorded before drafting the accompanying advisory designs. The project's own [SPEC](../SPEC.md), [ROADMAP](../ROADMAP.md), [CLEANROOM](../../CLEANROOM.md) and owner rulings remain authoritative. No upstream studied source or expression was consulted. No new mode, wire field, authority or dependency is approved by these notes.

| Note | Behaviour needed | Roadmap | Review question |
|---|---|---|---|
| [08: Temporal world state](08_TEMPORAL_WORLD_STATE.md) | Agent interprets changing scenes, rejects old evidence, and recovers from lost tracking without repeatedly asking a large model | SF-004, 014–016, 035, 043 | How to represent confidence and evidence internally while retaining the existing wire contract? |
| [09: Fast-lane profiling](09_FAST_LANE_PROFILING.md) | Find actual latency bottlenecks under simultaneous game rendering, local inference and capture; preserve gate and stop obligations | SF-015, 035, 039, 040, 043 | What reference hardware, calibrated clock domains and measured performance ceilings apply? |
| [10: Game proof scenario book](10_GAME_PROOF_SCENARIOS.md) | Convert the fast-paced Steam goal into repeatable trials, with independent evidence of control, adaptation and user takeover | SF-038–043 | Which title, authorized context and repeatable scenario will the Jarl approve? |

The proposed differences from simple desktop control are temporal evidence tracking, deadline-aware scheduling, paired performance experiments, and repeatable game scenarios. These are internal designs and evaluation methods, not borrowed implementation. Owner-reserved decisions stay open. Examples use Python for readability, not as a language ruling; they are untested until independent reviewers integrate and execute them. No scene content, audio, private game chat or credentials are to be retained by default.

The earlier handbook remains the starting point. Use these supplements when preparing real-time integration and benchmark slices; do not block foundational banking on speculative later features.
