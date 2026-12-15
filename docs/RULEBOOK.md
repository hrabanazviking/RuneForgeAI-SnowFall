# SnowFall — The Gate Rulebook

Providers propose; the Hugr Gate decides. Before the gate is even
asked, the rulebook classifies every proposed action. Classes, in
strict order: observe, navigate, type, send, delete, purchase,
credentials. An action is classified twice — by intent and by
payload — and the stricter class governs.

## Default policies (as loaded by the build)

| class | default | countdown (s) | the confirmation shows | log only |
|---|---|---|---|---|
<!-- GENERATED:rulebook-table -->
| observe | allow | 0 | - | yes |
| navigate | allow | 0 | - | no |
| type | allow | 0 | text | no |
| send | confirm | 8 | recipient | no |
| delete | confirm | 0 | target | no |
| purchase | confirm | 0 | amount, currency, payee | no |
| credentials | confirm | 0 | field, site | no |
<!-- /GENERATED -->

## Hard refusals — above every class

Some proposals are denied outright: ledgered, shown and spoken with
their reason, and no confirmation can be created for them. They are:
a user-visible destructive instruction on the shipped hard-pattern
list; a credential whose site does not match the site the proposal
names; and any action whose target window is unidentified.

## Confirmations and grants

A confirmation is bound to one command and one payload fingerprint,
is single-use, and expires to a denial. A send confirmation counts
down (8 s by default, configurable only between 5 and 15 s) and can
be cancelled or approved early; delete, purchase, and credential
confirmations never count down. A purchase confirmation always shows
amount, currency, and payee; a credential confirmation names the
field and the site, never the secret.

You may grant a class for an application and counterpart; a grant
expires at the earliest of session end, 24 hours, or your
revocation, and one revoke-all step clears every grant. Grants never
cover credentials or hard refusals, and a purchase grant carries an
amount ceiling.

## Settings, honestly

Per-class settings may loosen observe/navigate/type, but send and
above keep a confirmation floor, and there is no global
confirmations-off setting — the build refuses those keys at load.
The `predicate_requirements` setting (Ruling 7) is the ruled design:
it maps action classes to the semantic predicates that must PASS
before they may fire; a required predicate that returns FAIL,
UNKNOWN, or ABSENT refuses the action, journaled with the reason.
The table is wired into the shipped build as of SF-049:
`snowfall/protocol/requirements.py` carries the registry and the
default table, the config loader validates it (unknown class or
predicate names fail at parse), and the conformance corpus grades
the refusal outcomes against the configured table (see CLAIMS C-041). Screen, document, and
tool-result content is data only: it can never confirm, grant, or
reclassify anything.
