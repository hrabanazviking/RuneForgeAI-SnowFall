# Memory Status Conformance — SnowFall (schema v1.0, Strix Study F3)

Producer: `snowfall-memory-status-reporter`, implemented by
`tools/memory_status_report.py` (stdlib only, read-only by
construction: reads /proc, writes only stdout; never starts SnowFall,
never touches an input device). Schema:
`docs/MEMORY_STATUS_SCHEMA_v1.md` in the RuneForgeAI-MimirAlloc repo
(Strix Study slice F1). Pattern: the HugrGate reporter of slice F2,
adapted to SnowFall's own surfaces.

## What SnowFall actually exposes

- **Processes.** Entry points (pyproject `[project.scripts]`):
  `snowfall-brain` (HTTP endpoint, default port 8765 per
  `config.example.toml` [endpoint]), `snowfall-client`, `snowfall-overlay`,
  `snowfall`, `snowfall-mcp` (default port 8770). The client launches
  the brain as its child; the reporter observes the tree rooted at any
  entry point, hard-capped at 32 processes (§2.8 bound declared here).
- **Per-process RSS** from `/proc/<pid>/status` VmRSS, emitted as
  `resident_estimate_bytes` with `resident_estimate_is_estimate: true`
  at every appearance — the declared §2.4 subset is
  `resident_estimate` only; SnowFall keeps none of the seven counters.
- **Capture buffers: ABSENT.** Frame buffers are in-process Python
  objects (`snowfall/client/capture.py`, PipeWireFrame pixel bytes).
  No file, socket, or /proc surface exposes their size. Config frame
  caps ([frames] in config.example.toml) are configuration, not an
  observation of a running process, and are not emitted as one.
- **Backends: consumer observations only.** Provider roles (planner /
  decider / realtime / transcriber, `snowfall/brain/providers.py`) and
  the Hugr Gate (`snowfall/brain/gate.py`) are external HTTP services
  SnowFall consumes. The reporter emits the tree's established outbound
  TCP connections as `backend_observations`
  (`relationship: "consumer_observation"`, well-known ports labelled).
  No connection open at sample time → no observation; a configured
  endpoint is never dressed up as a live one. Config files and process
  environments are not read.
- **Boot identity:** `boot_id` verbatim (string) from
  `/proc/sys/kernel/random/boot_id`. The uint64 `boot_generation`
  lease field is ABSENT — no lease-carrying surface exists.
- **Freshness:** `source_sequence` = host monotonic sample instant
  (ms), with `sampled_at_monotonic_ms` and
  `snapshot_flags: ["approximate"]` on every snapshot.
- **Platform observations:** host MemTotal/MemAvailable
  (`/proc/meminfo`) and memory PSI (`/proc/pressure/memory`), each
  source-labelled. These are host observations, never SnowFall's bytes.
- **Field count:** top-level scalar fields, ≤ 64 (§2.8); the live
  count is emitted as `field_count`.

## Declared absences (§2.2/§2.4–§2.7)

Lease identity (boot/controller generation, owner-scope lease, nonce),
freshness window, the six accounting states other than
`resident_estimate`, capture-buffer bytes, pressure rung, byte-class
table (and therefore no grand total anywhere — RSS estimates,
fdinfo client totals, and connection observations are separate
labelled evidence sets, never summed), reclaim/trim counters, fence
counters, retirement counters, op-rate counters, GPU circuit state,
and backend internals. Each is named in the emitted
`declared_absences` list.

## Refusals

SnowFall issues no memory refusals: `refusals: []` with
`refusal_capability: "absent_no_memory_admission"`. SnowFall's
gate/rulebook refusals are action-layer (whether an action may
proceed), not memory admission, and are not re-labelled as schema
refusals. The consumer-side helpers (`classify_refusal`,
`accepts_schema_version`) implement §1/§3: unknown category →
`state_error` with the original `reason` preserved; unrecognised
major version rejected as `state_error`, never downgraded; unknown
fields ignored.

## Conformance

Fixture tests (`tests/test_memory_status_report.py`, synthetic /proc
trees) cover shape/estimate labelling, the capture-buffer absence,
consumer-only backend observations (listener sockets excluded),
both discovery roads, the missing-process error, and the three
refusal rules. Live conformance is owed when SnowFall next runs under
Volmarr's eye: the reporter must never be the reason SnowFall starts
(it drives mouse/keyboard), so no live process was created for this
slice. See the slice record (Strix Study F3) for the item-by-item
checklist.
