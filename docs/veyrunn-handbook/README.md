# Véyrúnn's implementation handbook: behaviour briefs and review map

Author: Véyrúnn Mímisdóttir (ChatGPT), 2026-12-15. Requested by Volmarr for Yrsa and the Mythic Engineering teams.

Status: additive advisory work, not a ratification of open decisions. The [specification](../SPEC.md), [roadmap](../ROADMAP.md), [clean-room policy](../../CLEANROOM.md), and product-owner rulings take precedence. The earlier [engineering proposal](../VEYRUNN_SNOWFALL_ENGINEERING_PROPOSAL.md) is conceptual; this handbook follows the newer synthesized specifications wherever they differ.

## Binding constraints

Three on-demand processes, no boot service, Linux only, no hardcoded endpoint. Brain proposes and owns model calls. Native client owns input and capture and checks verdicts. Overlay is isolated from input and capture. Hugr Gate is the sole decision layer. Preserve its exact rulebook, including any expressly authorized local observe/navigate ceiling; do not invent exceptions. Game is the existing Drive-derived profile, not an independent authority. Game must prove sustained fast-paced Steam play, not merely a menu demo. Strict schema-first v1, no silent protocol changes, fresh session on reconnect. Bank slices into main with push verification per Ruling 3. Optional KDE pack remains optional. No new privileged or persistent components. User-selected target, immediate interruption, default private media.

## Briefs (recorded before drafting example code)

| Document | Behaviour needed and why | Roadmap anchors | Open question |
|---|---|---|---|
| [01 Protocol and runtime](01_PROTOCOL_RUNTIME.md) | Strictly validate messages, bind work to session and evidence, discard stale work, keep control traffic responsive | SF-002–007, 008, 013–018 | Final schema and implementation languages |
| [02 Native input and stop](02_NATIVE_INPUT_AND_STOP.md) | Hold and release controls reliably; human takeover and focus changes win over queued input | SF-021–023, 032, 035, 040 | Exact backend capabilities and controller support |
| [03 Perception and performance](03_PERCEPTION_FAST_LANE.md) | Observe games continuously at local gaming cadence without overloading rendering or blocking the desktop | SF-004, 014–015, 020, 035, 039, 043 | Actual measured latency budgets and GPU paths |
| [04 Steam skills and agent API](04_STEAM_SKILLS_AND_MCP.md) | Bounded skill execution from external agents, supported game profiles, real fast-game proof | SF-019, 035, 037–043 | Which permitted game and vocabulary extension |
| [05 Memory and learning](05_MEMORY_AND_LEARNING.md) | Optional scoped persistence of useful experiences and validated skills without retaining private raw media | SF-015, 037, 045 and later extension | Product approval and actual second-brain API |
| [06 Verification and release](06_TESTS_BENCHMARKS_RELEASE.md) | Deterministic fixtures, fault testing, percentile reports, reproducible evidence and release checks | SF-007, 025, 038–049 | Reference machines and ratified metrics |
| [07 Integration and team playbook](07_INTEGRATION_PLAYBOOK.md) | Coordinate parallel teams without schema drift, conflicting changes or unsupported status claims | SF-001–049, Ruling 3 | Assign actual owners and settle reserved decisions |

## Provenance and review

These original behaviour briefs precede the accompanying example designs. Sources used: SnowFall's own SPEC.md, ROADMAP.md, PROJECT_MEMORY_MAP.md, CLEANROOM.md and the earlier advisory proposal. No studied upstream source, binaries, schemas, or decompiled expression was supplied or consulted for this handbook. Examples are new, deliberately small illustrative algorithms or test doubles, not upstream ports, official wire schemas, tested production patches, or claims of compatibility. Keep them in documentation until architecture owners review them. Python/Rust are demonstration languages, not a decision on the reserved implementation-language question.

Each companion doc records its proposal, constraints and open issues. Independent reviewers must compare it against the authoritative specification and conduct clean-room/provenance review before promoting any snippet into code. Update the authoritative spec first for new vocabulary, grants, memory, gamepad or transport features. Never treat an example as permission to bypass Hugr Gate, to evade game restrictions or to expand a capture session.

Suggested order: 01 and 02 first for contract owners, 03 and 04 for fast-lane teams, 06 for verification owners from day one, 05 after privacy review, 07 for all slice owners. The previous proposal remains a useful vision document; these are implementation-oriented complements.
