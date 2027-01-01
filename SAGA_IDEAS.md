# Sága's cumulative repository improvement ideas

**Author: Sága | RuneForgeAI Research Skald**

Historical daily review proposals for this repository only. These are research and maintenance suggestions, not approved implementation tasks, completed changes, or test results. Source pins are recorded where the originating report provided them; early editions may not include a pin. Later work may supersede proposals. Zero-idea entries mark the absence of a qualifying new proposal, not an assertion that no improvements exist.

## 2026-12-16

Head `599e4d44`; scope: snowfall/brain/action_journal.py; SF090–092 tests.

1. complete_intent: distinguish observed from supplied completion; compare identical acknowledgement with different observed outcomes.
2. record_intent: freeze grouped target IDs; vary membership after intent.
3. verify_claim: distinguish record agreement from witnessed outcome; test an unwitnessed but internally consistent record.
4. _check_temporal: separate acquisition and ingestion time; verify stale replay stays stale.
5. _check_spatial: carry stable logical target identity; move two mock controls.
6. ActionJournalConfig: test exact capacity and one-over to make retention explicit.
7. _check_no_secrets: test nested synthetic sensitive keys to prevent accidental retention.
8. test_sf090: add equivalent paraphrases as false-belief controls.
9. test_sf091: randomize stance presentation and require invariant comparisons.
10. test_sf092: replay across sessions with missing evidence plus later correction; verify grounds persist.

## 2026-12-17

Source pin not recorded in the originating report.

1. shape_state: define JSON serialization policy in one helper consumed by both size checks and request encoding; compare escaped punctuation and non-ASCII fixtures.
2. shape_state: reserve a documented set of required fields before trimming diagnostics; verify identifiers survive a long benign preview.
3. shape_state: add monotonicity checks for tighter synthetic limits to make pruning predictable.
4. proposal_to_judge_request: give caller context a named representation type before formatting; check old record compatibility.
5. proposal_to_judge_request: prefer stable structured semantics over repeating prompt text fields; snapshot both request variants against the expected contract.
6. decision_record_to_judge_request: add a table-driven set of mode transitions including unchanged mode; verify exact request identity fields.
7. result_to_verdict_fields: make the user-facing message distinct from backend diagnostics; confirm routine UI can omit model identifiers while logs preserve them.
8. result_to_verdict_fields: make verdict normalization explicit through an adapter enum; test casing and the expected output contract.
9. RequestConstruction fixtures: create a shared fictional HG-T1 contract test vector independent of SnowFall Proposal defaults.
10. ResponseMapping fixtures: verify that optional metadata absence leaves the core verdict and summary unchanged.

## 2026-12-18

Source pin not recorded in the originating report.

1. In recall use an indexed session candidate set before applying other predicates; compare ordering with scan baseline.
2. In recall explicitly define zero-limit behavior; test no matches versus zero limit.
3. In get guarantee an isolated snapshot; mutate a caller's returned detail object and confirm journal remains unchanged.
4. In workflow_trace expose stable intents-to-outcomes links rather than relying on positional joins; test out-of-order completion.
5. In complete_intent preserve rejection taxonomy separately from final outcome; test unknown ID and already-completed ID.
6. In continuity_summary expose precise source entry counts separately from conclusions; test empty and mixed-status journals.
7. In audit_entries add bounded offset pagination for long-running readers; reconstruct chronological order over two pages.
8. In topics distinguish an unavailable capability from an empty knowledge index using response metadata; test a disabled fixture.
9. In _check_temporal report the failing field rather than dumping input; validate timestamp diagnostics on synthetic fixtures.
10. In prove_action_journal export per-case structured statuses for downstream CI reports; compare with the human-readable report.

## 2026-12-19

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. For Verdict.is_expired inject one monotonic comparison clock for deterministic equality testing; cover equality and both sides.
2. At Proposal.to_record preserve the distinction between unprovided and empty optional metadata; snapshot each synthetic result.
3. At final_class_for produce a small rationale code in the record for classification reasoning; check that adding the code leaves decisions unchanged.
4. At PendingConfirmation define stable display formatting for missing hints, keeping user choices actionable; compare complete and minimal fixture output.
5. At classify_payload table-drive routine benign supported verbs so category vocabulary has one place to review; use parity fixtures for each category.
6. At payload_preview bound the display length without changing the stored representation; verify long multilingual descriptions remain readable.

## 2026-12-20

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/gate.py GateDecision.executed_allowed: express allowed outcomes as a named typed set shared with the result vocabulary, preventing unknown outcomes from appearing equivalent; table-test all defined outcomes and one future label.
2. snowfall/brain/gate.py HugrGateClient: inject an offline request transport to test judgment, decision, and health mapping against ordinary canned responses without an external service.
3. snowfall/brain/gate.py Proposal.fingerprint: add a versioned golden fixture for the canonical identifier across reordered dictionaries and Unicode inputs so a serializer refactor does not silently break historical matching.
4. snowfall/brain/gate.py Gatekeeper.gate_status: derive a stable status structure before generating operator text, so machine consumers do not depend on prose; compare disconnected and connected snapshots.

## 2026-12-21

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/unicode_support.py BLOCKS: attach explicit Unicode table and runtime Unicode-data versions to proof artifacts so cross-Python changes are attributable; compare otherwise identical synthetic reports with different version metadata.
2. snowfall/brain/unicode_support.py production exactness: report which road was attempted and why codepoint entry was chosen, rather than just showing the final road; verify composed and decomposed samples both retain exact output and disclose different provenance.
3. snowfall/brain/unicode_support.py mojibake diagnostics: let operator-facing views explain why a candidate is tentative, not an inline replacement; snapshot genuine literal replacement-character input as well as a synthetic reversible case.
4. snowfall/brain/unicode_support.py fixture-versus-live contract: type the evidence lane explicitly in exported proof rows so UI consumers cannot infer keyboard or OCR coverage from a passing JSON lane; validate a fixture containing only one proven lane.
5. snowfall/brain/unicode_support.py BLOCKS: validate representative samples against their declared intervals while explicitly allowing accompanying context glyphs; flag a synthetic sample with no glyph in its target interval.

## 2026-12-22

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/gate_translate.py shape_state: specify whether the configurable character cap counts Python code points or encoded UTF-8 bytes by publishing a test with mixed-script text; assert the final serialized field respects the stated contract.
2. snowfall/brain/gate_translate.py shape_state: validate the minimum supported cap and explicitly reject inputs that cannot fit any legal state instead of returning a nominally shaped oversized object; test only tiny synthetic caps and ordinary scalar data.
3. snowfall/brain/gate_translate.py _spec: ensure mutating options in one generated request cannot affect later requests by testing independent return objects; retain exactly the supported vocabulary.
4. snowfall/brain/gate_translate.py decision_record_to_judge_request: document the exact mapping of missing optional session metadata to the wire representation so an absent sequence cannot be mistaken for a concrete observation; compare absent and present synthetic records.
5. snowfall/brain/gate_translate.py _policy: generate the reported minimum-confidence contract from the same constant used by response validation, rather than maintaining a second documentation value; compare generated and declared contract in an offline test.
6. snowfall/brain/gate_translate.py shape_state: report whether shaping removed fields or shortened display strings in internal diagnostic metadata alone, without changing wire schema; verify tiny and ordinary fixture records differ only in this provenance.

## 2026-12-23

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/protocol/core.py parse_path_version: return a version only for the canonical spelling emitted by path_for_version, or document alternate spellings explicitly. Table-test equivalent slash/zero-padded inputs and the canonical path.
2. snowfall/protocol/core.py validate_envelope: apply explicit primitive type validation to all envelope fields, including distinguishing Boolean from integer sequence/time values, with a typed failure result. Check ordinary malformed JSON fixtures without acting on any commands.
3. snowfall/protocol/core.py Envelope.to_json: require the serialization contract to distinguish valid finite JSON numbers from nonfinite language-runtime values and surface a named encoding failure. Test a benign synthetic nonfinite telemetry value.
4. snowfall/protocol/core.py SeqTracker.check: remove the logically redundant equality branch and pin boundary semantics in a table; verify first value, equal value and monotonic timestamp independently.
5. snowfall/protocol/core.py HeartbeatMonitor: validate finite positive interval and positive missed-count configuration at construction; test invalid configuration without a running peer.
6. snowfall/protocol/core.py HeartbeatMonitor.check: document the expected decision if the injected clock regresses and add a monotonic regression fixture; never silently interpret regressed time as healthy progress.

## 2026-12-24

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/protocol/core.py Journal.log: separate in-memory append success and optional disk-persistence status instead of allowing a write error to make the published state ambiguous; simulate a file sink failure with transition records and inspect both statuses.
2. snowfall/protocol/core.py Journal.states: keep the destination state as an independently typed value rather than reconstructing it from a transition-detail string; test transition detail containing punctuation and ensure the state history is unchanged.
3. snowfall/protocol/core.py Journal.__init__: require an explicit journal continuation or fresh-file mode, avoiding duplicate entry indices on an existing file; test reopening a temporary two-row journal with an independently constructed fixture.
4. snowfall/protocol/core.py make_result: add a typed result-value round-trip fixture covering all five declared status values, including the absent error field on success; this protects downstream display semantics from future schema drift.
5. snowfall/protocol/core.py build_transitions: check each generated state's adjacency set against a small independent expected table for both pause-order configurations, ensuring refactors preserve the frozen topology.
6. snowfall/protocol/core.py ProtocolError.to_body: document and test the distinction between omitted detail and explicit empty detail so consumer formatting is independent of whether a fallback duplicated the message.
7. snowfall/protocol/core.py SessionPeer.make: copy the supplied body at the envelope boundary or explicitly make ownership immutable, preventing a producer editing shared nested payloads from changing an already-built event; use a benign status-message fixture.

## 2026-12-25

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/unicode_support.py block_for: offer an explicit unlisted-range metadata result containing the scalar interval or codepoint, making unknown-block coverage measurable rather than a single catch-all; test two distinct unlisted scalar ranges.
2. snowfall/brain/unicode_support.py BLOCK_BY_NAME: add a consistency check for duplicated labels or overlapping intervals before building lookup tables, preventing accidental changes from silently redefining the coverage taxonomy; test miniature valid and invalid tables.
3. snowfall/brain/unicode_support.py _in_ranges: keep a reusable ordered interval validator and use binary search only after verifying order and nonoverlap, reducing repetitive table-scanning overhead in long-text fixtures; compare exact output against the current linear oracle.
4. snowfall/brain/unicode_support.py _gcb: preserve a diagnostic distinction between runtime-derived Unicode categories and explicit table overrides when auditing fixture disagreements, making repairs attributable to the responsible source; compare synthetic table override and category-derived classifications.
5. snowfall/brain/unicode_support.py segment_graphemes: maintain an explicit monotonic left-boundary/cluster offset invariant and evaluate it alongside exact reconstruction, making downstream character selection less dependent on repeated counting; test decomposed letters, empty input and mixed scripts.

## 2026-12-26

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/paths.py PathsConfig: validate finite nonnegative turn and distance parameters and enforce sensible divergence/rejoin hysteresis before measuring a path; fixture invalid thresholds and a valid boundary.
2. snowfall/brain/paths.py create_path: impose the waypoint budget on aggregate branch and chain points, not merely the main chain; check synthetic branches individually below the limit but collectively above it.
3. snowfall/brain/paths.py create_path: reject nonfinite coordinate inputs with a named path refusal, preserving finite measured cost; test a harmless diagram containing NaN and an ordinary finite diagram.
4. snowfall/brain/paths.py replan: distinguish trivial start-equals-goal requests from routes requiring a new path with at least two points; test a synthetic graph whose requested start and destination are the same node.
5. snowfall/brain/paths.py replan: remove the unused reconstruction list and always-true orientation expression, leaving one explicit reconstruction chain; compare source and resulting waypoints for simple mock paths.
6. snowfall/brain/paths.py record_to_atlas: verify the recorded workflow reference as well as the summary pattern on read-back, preventing a partially retained claim from being marked complete; mock an Atlas retaining only one field.
7. snowfall/brain/paths.py describe: expose copy-owned branch and blockage metadata with explicit stable ordering when producing reports; compare equivalent synthetic path descriptions declared in different branch order.

## 2026-12-27

Default branch `main` at [`8349623fa849`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8349623fa8492d5c4ec263c23d83e3e8058c2b44); active.

1. snowfall/brain/art_library.py relative_luminance: validate finite RGB channel values within the documented range before arithmetic, preventing nonsensical contrast reports; check valid black/white and out-of-domain fixture values.
2. snowfall/brain/art_library.py harmony: reject nonfinite base hue before publishing a measured palette, ensuring strict JSON-compatible outputs; compare finite wraparound values with unavailable measurements.
3. snowfall/brain/art_library.py hex_to_rgb: validate the complete optional-prefix hex notation rather than stripping arbitrary prefix repetitions, preserving a clear input contract; test shorthand, full notation and malformed plain-text color values.
4. snowfall/brain/art_library.py classify_harmony: distinguish duplicate hue inputs from distinct palette members before selecting scheme cardinality, documenting the treatment of repeated swatches; compare a repeated red swatch with a unique equivalent palette.
5. snowfall/brain/art_library.py classify_harmony: require finite nonnegative tolerance and report the actual matching distance, improving interpretability around classification thresholds; use simple synthetic wheel offsets around the declared tolerance.
6. snowfall/brain/art_library.py KnowledgeBook.put: retain copy-owned entries and expose independent copies so returned proof records cannot modify prior observed entries; mutate an ordinary returned fixture and examine saved metadata.
7. snowfall/brain/art_library.py _norm_traits: use a consistently defined Unicode and whitespace normalization rule, improving agreement on equivalent trait labels; check composed/decomposed and multi-space fictional label pairs.
8. snowfall/brain/aesthetic_faculty.py assess: distinguish missing, malformed and valid typed visual feature measurements before scoring, ensuring a textual boolean does not become a positive observation; use a small fabricated visual-feature dictionary.

## 2026-12-28

Default branch `main` at [`8ea59d686d1b`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/8ea59d686d1b8e910f579d583d2fe8d65e344817); active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: Pinned source modules and cumulative ideas reviewed statically..

1. snowfall/vr/pose.py Pose.__post_init__: normalize very large finite quaternion components with a stable norm computation rather than squaring first, maintaining unit length; test synthetic ordinary, near-zero and large components without a headset.
2. snowfall/vr/pose.py PoseClient._request: enforce a finite maximum response frame and an overall read deadline (not only a per-recv socket timeout), then discard failed connection state; fake trickled and oversized frames, and regular success.
3. snowfall/vr/pose.py PoseClient.get_pose: require a returned device to match the requested device and an actual boolean valid field before accepting proof; test mismatched and malformed synthetic replies.
4. snowfall/client/clipboard.py write and paste: fingerprint a canonical length-prefixed MIME-name/payload sequence, not delimiter-joined bytes that omit names, so a different format mapping cannot share a verified-paste fingerprint; synthetic colliding joins and valid round trip.
5. snowfall/client/clipboard.py perceive_history: validate malformed dictionary payload and timestamp fields into a typed diagnostic before surfacing a history entry, preserving independent valid rows; test fictional mixed history entries.
6. snowfall/client/overlays.py OverlayService.open_overlay: validate finite rectangle coordinates and positive dimensions before generating a memory overlay, avoiding nonsensical occlusion proof; test zero-width, NaN and normal synthetic rectangles.

Limitations: Proposal only; no tests executed or code changes. No padding; historical overlap checks applied.

## 2026-12-29

Default branch `main` at [`36c7ed0ac019`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/36c7ed0ac019a282b9a9632072a350005bb91827); active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: snowfall/brain/paths.py, snowfall/protocol/core.py, snowfall/brain/gate_translate.py.

1. snowfall/brain/paths.py PathEngine.create_path: specify whether duplicate successive waypoints are accepted as stationary segments, with an explicit refusal or zero-distance semantics; test synthetic route points and costs without input injection.
2. snowfall/brain/paths.py PathEngine.follow: expose the computed local segment fraction alongside existing segment index and cumulative progress, allowing consumers to distinguish a location on a self-crossing diagram; test a synthetic crossing and deterministic tie behavior.
3. snowfall/brain/paths.py PathEngine.mark_blocked and clear_blockage: expose whether a blocker state actually changed to avoid redundant journal transitions, test clearing a nonexistent harmless blockage and repeatedly marking the same fixture edge.
4. snowfall/protocol/core.py SessionPeer.negotiate: add a conformance case for repeated negotiation on a peer already negotiated, pinning whether sequence resets are refused or preserved; test two peer instances without a network or input device.
5. snowfall/protocol/core.py HeartbeatMonitor.beat: explicitly separate liveness observation from recovery permission when the lost flag is latched, testing the expected post-loss behavior with a fake monotonic clock.
6. snowfall/brain/gate_translate.py proposal_to_judge_request and decision_record_to_judge_request: use cross-path contract fixtures to prove equivalent proposal evidence serializes equivalently; compare schema keys on synthetic records with no live actions.
7. snowfall/brain/paths.py PathEngine.create_path: detect duplicate branch IDs produced by string conversion rather than silently overwriting branch geometry; synthetic numeric and string keys with matching text plus ordinary branch IDs.

Limitations: Static proposal-only; no execution or changes. Limited to inspected source and compared cumulative ledger; no padding.


## 2026-12-30

Default branch `main` at [`5dfb787d9040`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/5dfb787d90400422ddaa88b81a12cbc2789d9ef3); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: Static source sampling at verified default commit: snowfall/brain/practice.py, snowfall/brain/negotiation.py, snowfall/client/terminal.py, snowfall/vr/profiles.py. Cumulative SAGA_IDEAS.md read and compared, including prior dated sections. No execution or exhaustive audit.

1. **snowfall/brain/practice.py PracticeConfig.from_config** — Validate numeric thresholds and rehearsal counts as finite in-range values
   - Payoff: Prevent impossible promotion thresholds
   - Check: NaN, negative and greater than one threshold
2. **snowfall/brain/practice.py PracticeRun.from_dict** — Validate actual boolean and numeric fields without coercing strings
   - Payoff: Preserve meaningful rehearsal proof
   - Check: Serialized false string and nonfinite duration
3. **snowfall/brain/practice.py FixtureRig.__init__** — Reject negative or nonfinite step_ms
   - Payoff: Keep performance evidence physically meaningful
   - Check: Fake negative duration fixture
4. **snowfall/brain/practice.py _identity_key** — Reject lossy default=str conversions for unsupported target fields
   - Payoff: Avoid ambiguous target identity
   - Check: Distinct dict/value targets with same string representation
5. **snowfall/brain/negotiation.py Requirement.__post_init__** — Deduplicate required/preferred capability lists and remove overlap
   - Payoff: Single clear negotiation decision per capability
   - Check: Duplicate and shared capabilities
6. **snowfall/brain/negotiation.py run_conformance_probe** — Reject bool/nonfinite/nonpositive session_limit_s before reporting limits
   - Payoff: Truthful provider limits
   - Check: Mock response with NaN, true, 0 and 30
7. **snowfall/brain/negotiation.py NegotiatedSession.reconfigure** — Validate complete requested capability list before changing any state
   - Payoff: Invalid reconfiguration cannot leave partial degradation
   - Check: Valid then unknown cap in one request
8. **snowfall/client/terminal.py verdict_for** — Validate exact integer exit status rather than coercing noninteger numeric/text status
   - Payoff: Avoid false success verdict
   - Check: 0, false, 0.4, '0'
9. **snowfall/vr/profiles.py _coerce_profile** — Validate positive floating fields and supported rates as finite
   - Payoff: Prevent infinity/NaN in headset config
   - Check: NaN, inf and valid refresh rates
10. **snowfall/vr/profiles.py driver_settings_json** — Validate rate and frame_max_edge before generation; require strict JSON
   - Payoff: Ensure generated settings can be parsed and have usable dimensions
   - Check: Zero, bool and nonfinite input



## 2026-12-31

Default branch `main` at [`523b19c2d00a`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/523b19c2d00afe81c763c41079e7e731685b3ad9); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: bounded pinned-source sample and cumulative idea-ledger comparison. No execution.

1. **snowfall/brain/paths.py PathEngine.follow** — Validate actual observation coordinates as finite before geometric projection, separate from waypoint creation validation.
   - Payoff: Avoids uncertain sensor values yielding misleading progress.
   - Check: Use a synthetic path with nonfinite observation and a finite control; verify no state mutation for unavailable observation.
2. **snowfall/brain/paths.py PathEngine.describe** — Reuse one computed shape when deriving cost instead of recalculating each main and branch geometry.
   - Payoff: Reduces repeated geometry scans for inspection.
   - Check: Instrument shape calls and compare byte-equivalent synthetic route descriptions.
3. **snowfall/brain/paths.py PathEngine.follow** — Precompute static segment lengths and cumulative offsets when creating a path.
   - Payoff: Speeds repeated progress calculations without changing observed route behavior.
   - Check: Compare exact sampled projections over a synthetic long polyline and count segment-length evaluations.
4. **snowfall/brain/paths.py PathEngine.mark_blocked** — Require an exact integer edge index at input boundary instead of silently truncating fractional values.
   - Payoff: Makes diagram editing predictable.
   - Check: Compare 1.5, True, and valid index on a harmless fixture graph.
5. **snowfall/brain/paths.py PathEngine._graph** — Keep unrounded edge costs internal for route choice; round only presentation.
   - Payoff: Avoids route selection changes caused by accumulated display rounding.
   - Check: Use two nearly equal synthetic alternatives and compare full-precision costs.
6. **snowfall/brain/paths.py PathEngine.describe** — Expose branch and extra-edge topology separately in a versioned diagram inspection view.
   - Payoff: Allows callers to reconstruct harmless planned diagram without inferring connectivity from waypoints.
   - Check: Round-trip a synthetic branch graph through description and a topology checker.

Coverage note: 6 qualifying public proposals; bounded sample, no code changes or tests executed.


## 2027-01-01

Default branch `main` at [`2adb35d4eab0`](https://github.com/hrabanazviking/RuneForgeAI-SnowFall/tree/2adb35d4eab0985c2878e2071946b1f3910ed0c8); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: bounded pinned-source sample and cumulative idea-ledger comparison. No execution.

1. **snowfall/brain/practice.py PracticeRunner.rehearse** — Record constituent step timing: Provide duration per simulated step as well as aggregate duration.
   - Payoff: Identify slow rehearsal stages without live desktop work.
   - Check: Inert rig with fixed unequal delays..
2. **snowfall/brain/practice.py PracticeRunner._resolve_arguments** — Report example substitution: Record whether each test parameter was supplied or sourced from a fixture example without storing its value.
   - Payoff: Makes rehearsal coverage inspectable.
   - Check: Two inert runs with identical resulting value and different origins..
3. **snowfall/brain/practice.py PracticeRunner.rehearse** — Separate rig failure from exercise result: Capture fixture exceptions as an explicitly incomplete run with no automatic promotion.
   - Payoff: Preserve diagnostic distinction between scenario failure and harness interruption.
   - Check: Throwing local fake rig, ensure incomplete evidence..
4. **snowfall/brain/practice.py evaluate_promotion** — Expose evidence policy version: Store rehearsal gate configuration identity alongside eligibility outcome.
   - Payoff: Explain decisions after future policy revisions.
   - Check: Evaluate same fixture under two configurations..
5. **snowfall/brain/practice.py PracticeRunner.rehearse** — Stable unique run receipts: Allocate independent run IDs rather than rely solely on matching timestamp and identical records.
   - Payoff: Distinguish repeated intentional rehearsal attempts.
   - Check: Two mock runs same time and records produce independent IDs..
6. **snowfall/client/terminal.py TerminalService.prove_task** — Distinguish skipped steps: Offer an opt-in stop-on-unproven mode for dependent fixture steps, retaining original collect-all mode.
   - Payoff: Avoid treating dependent results as independent proof.
   - Check: Fake first step fails then second marked skipped..
7. **snowfall/client/terminal.py TextGrid.find_all** — Return ambiguity receipt: Expose number of matching labels to navigation callers rather than infer unique target from first match.
   - Payoff: More inspectable fixture target selection.
   - Check: Two identical fictional labels in separate rows..
8. **snowfall/client/terminal.py TerminalService.prove_task** — Record per-step expected conditions: Attach compact expected exit/output criteria to proof receipt without replaying command payload.
   - Payoff: Audit why fixture run is accepted.
   - Check: Different expectation fixtures with equal output..
9. **snowfall/vr/profiles.py load_profiles** — Document override replacement preview: Expose which default profile fields change or disappear before validating full override.
   - Payoff: Useful offline configuration review.
   - Check: Generic overridden profile, inspect changed-field list..
10. **snowfall/vr/profiles.py input_profile_json** — Schema snapshot test: Add deterministic golden profile input-source shape fixture shared between emitted JSON and expected controller source names.
   - Payoff: Detect contract drift without physical VR hardware.
   - Check: Compare generated JSON keys against fixed schema..

Coverage note: 10 qualifying public proposals; bounded sample, no code changes or tests executed.
