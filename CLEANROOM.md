# SnowFall — Clean-Room Policy

**Document:** CLEANROOM.md (draft)
**Project:** SnowFall — a Linux-only, clean-room reimplementation of a voice-and-screen agent that watches the display, listens, plans, and drives input in real time, with any model behind it and with instant interruption by the user
**Platform:** Linux only — Wayland and X11
**Decision layer (Ruling 1):** Hugr Gate, never Jev
**Status:** Draft for synthesis review. This document governs how SnowFall may be studied, specified, and built. It is policy, not a specification and not code.

---

## 1. Purpose

SnowFall exists because two earlier programs showed that a particular kind of tool is possible and useful: a native desktop client paired with a separate model "brain," where the client sees the screen, hears the user, reads accessibility information, posts input, and draws overlays, while the brain plans what to do next.

SnowFall will deliver that kind of tool for Linux, in its own code, in its own words, under its own design decisions.

That promise only holds if the work is genuinely clean-room. This document sets out:

- what clean-room means for this project,
- the rules for studying prior work,
- how provenance is recorded and checked,
- exactly what may be taken from that study, and what may not,
- and the standing rulings that no study result is allowed to override.

Anyone who writes a SnowFall specification, schema, test, or line of code is bound by this document. A contribution that cannot show where its ideas came from, in the terms set out below, does not ship.

## 2. The clean-room principle

Clean-room, for SnowFall, means this:

> **Behaviour and interfaces may be studied and re-expressed. Expression may not be copied.**

SnowFall may learn *what a system does*, *what promises it makes to its two halves*, *what happens at its boundaries when something goes wrong*, and *what safety properties its shape provides*. SnowFall must then design and write its own artefact — its own schema, its own wording, its own code, its own tests, its own documentation — that satisfies the needs SnowFall itself has identified for Linux.

Three consequences follow.

1. **No transplant.** No source file, function, data structure layout, schema file, test file, prompt text, or documentation passage from a studied system is copied, paraphrased line-by-line, transliterated between languages, or mechanically transformed into SnowFall.
2. **No reconstruction from memory of expression.** A contributor who has read studied code must not reproduce its internal structure, naming, ordering, comments, or phrasing from recollection. If the only way you can write a piece is by remembering how the other system wrote it, stop and redesign that piece from SnowFall's own specification.
3. **Spec first, code second.** SnowFall's own specification is the authority contributors code against. Studied material informs the specification at the level of behaviour; it never becomes the specification, and code is never written directly against studied code.

This is stricter than "do not paste." Paraphrase that preserves another work's structure, sequence, and wording choices is still derivation, not clean-room creation, and it is prohibited here.

## 3. Scope of the study

### 3.1 What was studied

The synthesis study that precedes this draft examined descriptive and behavioural material about a prior system — referred to in the study notes as "freefall" — including summaries of:

- its overall split between a native client and a separate brain,
- a versioned, schema-defined protocol carried over a single WebSocket session,
- its modes, capture scopes, confirmation flow, interruption flow, accessibility flow, media framing, and per-command reporting,
- its shared value types, and
- its line-based command grammar and streaming parser behaviour.

The study notes are themselves abstracts: they record facts about behaviour, required fields in outline, defaults, caps, and open questions, with explicit markers where a point was unverified in the source. This draft is written from those abstracts, not from original source text, and no original code or long original text is reproduced in it.

### 3.2 What the study is not

The study is not a licence, a fork, a port, or a compatibility commitment. SnowFall does not promise wire compatibility with any prior system, does not reuse its name for its protocol, and does not inherit its decisions where Linux, or Ruling 1, or SnowFall's own judgement points another way.

Where a studied behaviour is wrong for Linux — for example geometry conventions built around another platform's point system and display scaling defaults — SnowFall must redo that behaviour for Wayland and X11, not carry it over.

## 4. Study rules

These rules apply to everyone who reads prior-work material for SnowFall, now and in any later study round.

### 4.1 Read for behaviour, write for SnowFall

- Read to answer questions of the form: *What happens? What is promised? What is refused? What fails, and how visibly? What is left unspecified?*
- Do not read to answer: *How is this written? What is this called in their code? In what order do they do it internally?*
- Close the studied material before drafting. Draft from SnowFall's own notes on behaviour and from SnowFall's own needs.

### 4.2 Notes discipline

- Study notes record behaviour in the note-taker's own words, at the level of observable contract: inputs, outputs, defaults, limits, failure modes, and open questions.
- Notes must mark each claim as observed, inferred, or unverified. Unverified points — for instance reconnection and session resumption, media rate and size limits, detailed mode transitions, and confirmation expiry in the studied material — must stay marked as open until SnowFall decides them itself. An unverified point must never harden into a SnowFall requirement by repetition.
- Notes must not contain copied code, copied schema fragments, copied prompt text, or long copied passages of documentation. Short, unavoidable identifiers that are part of an observable interface — an event name spoken on the wire, a mode name a user selects — may be noted as facts about that interface, subject to Section 6.
- Notes are kept separate from SnowFall's specification and codebase, so a later reviewer can trace what was known from study and what was decided independently.

### 4.3 Two-stage drafting

1. **Behaviour brief.** A short brief, in original wording, states the capability SnowFall needs, why a Linux user needs it, the safety properties it must have, and the questions SnowFall must answer for itself.
2. **Original design.** The specification, schema, and code are then written from that brief — with studied material closed.

A reviewer who was not the drafter checks the result against Section 6 before it is accepted.

### 4.4 No contact with expression during implementation

Implementers work from SnowFall's specification, schema, examples, and conformance tests. If an implementer hits a gap, the gap is raised as a SnowFall design question and answered in the specification first. It is not answered by going back to studied code and filling the gap with its answer's expression.

### 4.5 Tools and automation

No automated translation, code-conversion, or text-spinning tool may be run over studied material to produce SnowFall artefacts. Search over SnowFall's own tree for accidental overlap — distinctive phrases, unusual identifier clusters, copied comments — is encouraged and is part of the quality gate.

Model-assisted coding carries the same risk in the other direction: an assistant can regurgitate memorised upstream code. No assistant may ever be prompted with studied source, binaries, or decompiled material, and reviewers treat a suspiciously idiomatic match to a studied system as a defect to be rewritten, not a coincidence to be waved through.

## 5. Provenance

Provenance is how SnowFall proves, later and to a sceptical reader, that it is what it claims to be.

### 5.1 What is recorded

For each major SnowFall artefact — protocol schema, core types, command grammar, gate integration, capture design, accessibility design — the project records:

- the behaviour brief it was designed from,
- the date and author of the SnowFall design,
- the SnowFall decisions that differ from any studied behaviour, and why,
- the open questions SnowFall resolved for itself, and the resolution chosen,
- and a statement that the artefact was written from the brief and the SnowFall specification, not from studied expression.

### 5.2 How provenance is kept

- Provenance records live with the project, alongside the specification, and are updated in the same session as the work they describe. A record written long after the fact from memory is not provenance; it is a story.
- Study notes are retained, unedited after the fact, so the line between "known from study" and "decided by SnowFall" remains auditable. Corrections are appended, not silently rewritten.
- Every file created for SnowFall is original work for this project. No file header, attribution line, or comment may claim or imply that SnowFall code is copied from, derived from, or a port of a studied system. Where SnowFall deliberately adopts a behavioural idea, the specification says so in behavioural terms — for example "commands carry the sequence of the frame they were planned against, so stale plans can be refused" — without reproducing the other system's text.
- Verification is from disk: provenance claims are checked against the actual notes, briefs, and files on record, not against a contributor's report alone.

### 5.3 If provenance cannot be shown

If a piece of SnowFall cannot be traced to an original brief and an original drafting process, it is treated as unproven and is rewritten cleanly or removed. Shipping on trust is not an option; the clean-room claim is only as good as its paper trail.

## 6. What may and may not be taken

This is the operative section. In case of doubt, the narrower reading wins: if you are unsure whether something is behaviour or expression, treat it as expression and do not take it.

### 6.1 What may be taken — behaviour and interface ideas

SnowFall may adopt, in its own design and its own words, ideas at the level of observable behaviour, including:

**Overall shape**
- A split between a native Linux client that owns capture, accessibility, input posting, and overlays, and a separate brain that owns planning and model providers.
- A single versioned contract between the two halves, defined schema-first, with the schema as the source of truth and conformance tests run against client, brain, and core from the schema's own examples.
- Incremental action: plans arrive and are dispatched piece by piece rather than waiting for a complete reply, and spoken replies may stream.

**Protocol behaviour**
- One WebSocket session carrying text envelopes for events and a compact binary framing for media, with a small fixed-size header identifying media kind, time, and sequence.
- An explicit opening handshake in which the client declares its identity, displays, supported and chosen modes, input method, optional target application, capabilities, consent state, capture scope, and whether confirmations are enabled — and the brain answers by naming the session.
- A two-direction event vocabulary covering, in behavioural terms: session opening, user text and audio signals, media frame metadata, command batches and per-command results, interruption notices, task lifecycle signals, confirmation requests and replies, client state snapshots, accessibility queries and answers, live-mode controls and reports, spoken output, on-screen annotation, status labels, safety notices, timing reports, and structured errors.
- Per-command identity, so a result, a safety judgement, a timing report, and an interruption can all be tied back to the exact command they concern.
- Frame-sequence stamping, so a command declares which observed frame it was planned against and stale plans can be detected.

**Modes and capture behaviour**
- A graduated set of modes with these behavioural meanings: a plan-only mode that posts nothing and is the default; a mode that explains and points but never actuates; a mode that acts inside a bound target application without taking the user's pointer; and a full driving mode that posts real input and requires explicit consent.
- A Game profile (Ruling 2) alongside those modes: sustained high-rate input for a game window the user has handed to the agent, served by the local fast lane. Anything that leaves the game — purchases, messages, system changes — leaves the fast lane and is judged by Hugr Gate like any other action.
- Two capture scopes: the whole screen, as the default, and a private single-application scope.
- Private capture that fails closed: it binds to one application instance identified by more than a reusable process number alone; if there is no such window there is no frame; if a foreign frame appears or the instance identity is reused, capture stops for good rather than drifting to another window.

**Safety behaviour**
- Fail-closed defaults throughout: plan-only first, a loopback-only endpoint unless the user explicitly opts into a remote brain over a secured connection, confirmations on by default, expiry of a confirmation treated as refusal, and a client that cannot present a confirmation refusing it by default.
- Confirmation as a separate mechanism from safety review: one asks the user, the other judges the command, and neither substitutes for the other.
- A universal stop: a repeated Escape gesture halts work, invalidates in-flight commands, and releases any held keys or buttons, with the interruption reported in categories such as user input, escape, and permission.
- Accessibility behaviour that is bound to the target, caps the size of an element table with explicit truncation and unchanged markers, states frame dimensions alongside element rectangles, and never lists secure text fields or anything beneath them.
- Observation hygiene: a report of the foreground application names the bound target, or nothing — never an unrelated application's name.
- A small, fixed status-label vocabulary with a defined fallback when an unknown label arrives.
- Per-command observed evidence and timing, so every action can be audited after the fact: what was judged, what was seen, and how long each stage took.
- A distinction between a structured session-level error and an individual command's failure.
- A tag on synthetic input so the system can tell its own posted input apart from the user's real input.
- Shared value types kept small and dependency-free, with images carried as first-class frame objects alongside — never inside — plain text messages, and with per-instance containers rather than shared mutable defaults.
- A line-based command grammar with these behavioural properties: one command per line, executable when the line completes; ordinary prose never becomes an action; formatting untidiness is tolerated while argument counts, ranges, caps, and references are strictly checked; elements may be addressed by their position in a current accessibility table as well as by coordinates; and coordinates are canonicalised in one place with an explicit rule for scaled or gridded model spaces.

### 6.2 What may not be taken — expression

SnowFall may not take, in any form:

- Source code, in whole or in part, in any language — including code translated to another language, renamed, reordered, or reformatted.
- Schema files, schema wording, field descriptions, or example payloads copied from a studied schema. SnowFall's schema is written from SnowFall's behaviour briefs; its descriptions are SnowFall's sentences.
- Documentation text, help text, README text, comments, or prompt text from a studied system, beyond short factual references permitted in study notes.
- Internal structure that is not observable behaviour: private function and module layouts, internal naming schemes, internal ordering of operations, and implementation tricks that are not part of the external contract.
- A studied system's distinctive phrasing for errors, labels, or user-facing messages, where SnowFall can plainly write its own. Where a word is the observable interface itself — a mode's user-visible name, an event's wire name in a system SnowFall must describe for comparison — noting the fact is permitted; adopting the whole vocabulary wholesale as SnowFall's own, without independent design review, is not.
- Test files, test data, fixtures, benchmark scripts, or replay scripts from a studied system. SnowFall's conformance tests are generated and written from SnowFall's own schema and examples.
- Assets of any kind: icons, sounds, images, or bundled data.
- Any material obtained under terms that do not permit this study, and any material whose provenance the study itself could not establish.
- Anything derived from decompilation, disassembly, or leaked material, and anything taken from studying a studied system's binaries rather than its observable behaviour. Implementers work only from SnowFall's own study notes, public documentation, and black-box behaviour — never from a studied system's source.
- Third-party names, logos, and taglines as SnowFall's own. A studied system's name may be used only nominatively, in truthful comparative or inspirational prose; it must never appear in a SnowFall binary, package, domain, or store title, and no SnowFall text may imply that a studied system's author or owner endorses or is affiliated with SnowFall. Attribution states a fact about inspiration; it is not endorsement, in either direction. Where an authorised third-party component is later admitted on its own licence terms, its notices are preserved as third-party material — that admission does not make its expression SnowFall's to copy.

### 6.3 The grey area, decided in advance

- **Names on the wire.** Event and field names are part of an interface, and interfaces may be studied. SnowFall will nevertheless design its own vocabulary deliberately, document why each name exists, and not import a studied vocabulary by default. Similarity that results from plain descriptive English is acceptable; wholesale mirroring is not.
- **Numbers.** Observable limits — a table cap, a text length cap, a wait range, a countdown — are behavioural facts. SnowFall may adopt a similar limit where it can state its own reason (a safety bound, a usability bound), and must record that reason. A number with no SnowFall reason is a copied number, and it goes back for a decision.
- **Defaults.** A studied default is evidence that a default is needed, not that this default is right. SnowFall has already seen studied material disagree with itself about the default mode; SnowFall must choose its own default, on the record, with safety as the deciding argument — and the safe choice is the plan-only mode.
- **Open questions.** Where study found a point unverified or unspecified — reconnection and resumption, delivery ordering and duplication, media rate and size limits, back-pressure, expiry semantics, rejection codes for a refused session opening, a grammar for command lines and which of them are safe in a never-acts mode — nothing has been "taken" at all. SnowFall must specify these itself, and the specification must show them as SnowFall decisions.

## 7. Standing rulings that study cannot override

### 7.1 Ruling 1 — Hugr Gate is the decision layer

Providers and the brain propose. They do not decide.

Every command SnowFall's brain proposes is judged by Hugr Gate, which returns one of four outcomes: **allow, confirm, deny, or escalate**. A command executes only on an allow, or on a confirm outcome followed by a confirmation the user actually gave. A confirmation is never a substitute for a gate judgement (see the bullet on confirmation and gate judgement below).

- Jev must never be named or used as SnowFall's decision layer — not in the schema, not in the code, and not in the documentation as anything other than a name this ruling forbids. Any studied material that names an in-protocol decider is, on this point, superseded: in SnowFall that slot is informational at most, and Hugr Gate is the sole judge.
- The gate's address is configuration only. SnowFall ships a Hugr Gate client binding whose host, port, and socket path come from configuration or environment — never a hardcoded address in code — and every gate verdict is ledgered, so what was judged and what was decided can be audited after the fact.
- Confirmation and gate judgement are related but distinct: the gate may require a confirmation, and a confirmation flow without a gate judgement authorises nothing.
- The gate fails closed. If Hugr Gate is unreachable, times out, or returns something SnowFall cannot interpret, the command does not run. This holds in every mode that can actuate; a plan-only or never-acts mode may continue to plan and explain, because it posts nothing.
- Expiry is refusal. A confirmation countdown that runs out, a user who dismisses a prompt, and a client that cannot present a prompt all end in the same place: the command does not run.
- A gate denial invalidates the affected commands and releases any held input, in the same way a user interruption does.
- Hard-to-undo actions — sending, deleting, paying, entering credentials, and their like — require confirmation as a matter of policy, not as a favour the model may waive.

### 7.2 Ruling 2 — gaming-grade speed is a hard requirement

SnowFall's realtime loop is designed to a gaming bar, not a desktop-automation bar: high-frame-rate capture on the local fast lane, minimal frame-to-action latency, and per-frame budgets set against fast-paced game play. The Game profile (Section 6.1) is part of the mode family, not an afterthought, and the local fast lane — local transcription, local vision and decider, and the instant-command path — is first-class, so play does not wait on cloud round-trips. Speed never bypasses the gate: Ruling 1 applies inside the Game profile exactly as elsewhere, and anything leaving the game is judged by Hugr Gate.

Ruling 3 (every banked slice is merged to main and the push verified in the same banking) is a build-process ruling; it binds the roadmap and contribution process rather than this policy, and is recorded here only so no reader of this document misses that it exists.

### 7.3 Linux only

SnowFall is a Linux tool. Geometry, scaling, capture, accessibility, and input are specified for Wayland and X11: measured per-display scale with no borrowed default, documented origin and axis direction, explicit handling of displays placed left of or above the main display, and provenance for which display server or compositor a frame came from. Studied conventions from other platforms are background, not requirements.

### 7.4 Safety properties carried into every SnowFall specification

Whatever else a SnowFall specification decides, it must preserve:

- schema-first, versioned design, with undeclared fields rejected so drift fails loudly; a change that removes, renames, or redefines a field is a new major version at a new path, and every change starts in the schema with an example;
- loopback by default, remote only by explicit user opt-in over a secured connection;
- plan-only by default, and a never-acts mode that is enforced at the gate, not merely promised by the planner;
- target-bound accessibility, secure-field exclusion, and foreground-name hygiene;
- fail-closed private capture, fail-closed confirmations, and fail-closed gate behaviour;
- interruption that is attributable, scoped, and releases held input;
- and auditability: per-command safety judgements, observed evidence, and timing.

## 8. Review checklist

Before any SnowFall artefact is accepted, a reviewer confirms, from disk:

- [ ] A behaviour brief exists for it, in original wording, dated before the artefact.
- [ ] Its provenance record (Section 5.1) is present and matches the files on record.
- [ ] No copied code, schema text, documentation, comments, prompts, tests, or assets are present; a search for distinctive studied phrasing has been run.
- [ ] Any similarity to studied behaviour is at the level of Section 6.1, and any adopted limit or default carries a SnowFall reason.
- [ ] Open questions it depends on are resolved as SnowFall decisions in the specification, not silently inherited.
- [ ] It names Hugr Gate — and only Hugr Gate — as the decision layer, and its gate behaviour fails closed.
- [ ] No studied name is used except nominatively in prose, no endorsement or affiliation is implied, no assistant was prompted with studied source or decompiled material, and any admitted third-party component carries its preserved notices.
- [ ] It is Linux-specific where the platform matters, rather than carrying another platform's conventions.

A failed item is not a note for later. The artefact is revised or rewritten before it ships, and the revision is re-checked.

## 9. Amendments

This policy may be amended as SnowFall learns, but an amendment may not retroactively bless a taking that Section 6 forbids. If a future need genuinely requires an exception, the exception is proposed in writing, decided on the record, and recorded here with its reason and its limits — before the excepted material is used, never after.

---

*End of draft.*
