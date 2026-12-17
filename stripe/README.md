# Trysec multi-program security research workspace

This repository contains the shared Trysec engine and the existing Stripe
workspace. Additional targets use isolated workspaces selected with
`--program`; scope, experiments, evidence, leads, and credentials are kept
separate. Persistent state belongs in the selected workspace, not shell
variables.

## Program workspaces

`config/programs.json` is the program registry. Stripe remains the default and
continues using the repository root, preserving its established state and
credential location. Other targets use their own `programs/<id>/` directory
and `~/.config/trysec/<id>/` private credentials.

```bash
bin/research --program deriv status
bin/research lead list --program deriv
```

The first command for a program creates only missing empty state files and a
scope record marked pending. It does not import or copy Stripe state. Settle
scope before adding assets or running target-specific requests. A program must
have an explicit adapter before the Stripe API request commands can operate in
that context; external captures can be imported into a program experiment.

Leads are per-program records with bug-class tags, a separate scope status, and
a lifecycle from `new` through `researching`, `in_scope`/`excluded`, and linked
`hypothesis`/`experiment` work. Add individual assets during reconnaissance;
use repeated `--observation` and `--evidence` fields for short sanitized facts
and references to separately preserved evidence. Never paste raw requests,
cookies, or authorization values into lead fields.

```bash
bin/research --program deriv lead add \
  --title "Payment asset cache behavior" \
  --asset "e360-assets.deriv.com/payment-methods/paymentMethodDusupayBrand.webp" \
  --source "Burp history capture" \
  --bug-class web-cache \
  --observation "Response had Cf-Cache-Status HIT and Age 3296." \
  --observation "Cache-Control public, max-age=2678400; image asset." \
  --evidence "Burp history response reviewed 2026-11-13" \
  --note "Public image response; caching observed, impact not established."
```

Adding a lead records it as `new` with scope pending. It does not claim the
asset is in scope; use `lead update LEAD-NNN --status in_scope` only after
checking the program scope.

## Layout

- `AGENTS.md` — operating rules and safety boundaries.
- `config/` — non-secret research identities and Stripe metadata.
- `~/.config/trysec/stripe/` — private local credential profiles and
  experiment-specific client-secret associations; never commit this directory.
- `config/coverage-schema.json` — public coverage taxonomy and status definitions.
- `state/` — the object registry, hypotheses, and findings.
- `experiments/` — controlled experiment plans and records.
- `evidence/raw/` — immutable raw evidence; never commit credentials.
- `evidence/sanitized/` — reviewable evidence safe for analysis or sharing.
- `imports/` — material intentionally imported for review.
- `notes/` — methodology, topology, and research log.
- `bin/`, `tools/` — small local helpers and utilities.

No API requests or security testing are performed by this foundation.


## Durable experiment workflow

The terminal is only an execution interface; the repository is persistent research memory. Start future work with `research experiment start`, record requests and authoritative post-state with the recorder workflow, and close or abort the experiment when reviewed.

ChatGPT handles hypothesis reasoning, interpretation, and research strategy. Codex handles local implementation, experiment recording, evidence preservation, and reproducibility tooling. Raw responses are immutable and sanitized outputs are derived copies. `/tmp` is scratch space only and is not authoritative evidence.

Example:

```text
research hypotheses

# Show open hypotheses and their parent links
research hypotheses
research hypothesis tree HYP-056

Derived hypotheses are created from an evidence-backed observation. The
registry stores `parent_id`, `derived_from_observation`, and
`derived_from_experiment`; `research hypothesis tree HYP-NNN` renders the
lineage and keeps related branches visible without changing the active
experiment pointer.

Future experiments can be queued without violating the one-active-experiment
rule:

```text
research experiment plan HYP-NNN --title "Area one" --title "Area two"
research experiment activate EXP-NNN
```

Planned experiments are persisted with lifecycle `planned`; activation is the
only step that makes one the current controlled experiment.
research experiment start HYP-NNN --title "Fixture binding control"
research request EXP-NNN --principal C --name control --method GET 
  --path /v1/example --dry-run --fixture tests/fixtures/resource_missing.json 
  --fixture-status 404
research post-state EXP-NNN --principal C --name post-state --method GET 
  --path /v1/example --dry-run --fixture tests/fixtures/resource_missing.json 
  --fixture-status 404
research experiment close EXP-NNN --classification observation 
  --conclusion "Recorded fixture result; interpretation remains human-controlled."
```

The recorder never persists credentials, classifies HTTP status codes as security conclusions, or automatically replays interrupted requests.

### Private credential handling

The credential helper uses the test profile by default and never uses a live
credential as a test fallback. Existing locally available test credentials can
be migrated without printing values:

```bash
python3 bin/credentials.py migrate
python3 bin/credentials.py status --profile test
```

If a credential is missing, enter it once through hidden input:

```bash
python3 bin/credentials.py enroll --profile test CONNECTED_C_SECRET
```

Reusable API credentials are separate from experiment-specific PaymentIntent
client secrets. Associate an object secret without printing it:

```bash
python3 bin/credentials.py record-client-secret \
  --experiment EXP-090 --resource pi_... --principal C
```

External captures such as Burp observations can be imported explicitly without
pretending that the recorder transmitted them:

```text
research experiment evidence import EXP-NNN \
  --source imports/burp/account-session.json \
  --label account-session-claim
```

The importer preserves exact bytes under the experiment's
`external-evidence/` directory and records SHA-256 plus
`provenance=external_capture`, `recorder_generated=false`, and
`transmission_by_recorder=false`. It does not create a normal request record,
close an experiment, or resolve a hypothesis.

## Research coverage and gap tracking

Coverage records which authorization surfaces and declared dimensions have been
examined; it is not a vulnerability database or a security-completeness score.
The reusable taxonomy is public in `config/coverage-schema.json`. Runtime coverage
state is private in ignored `state/coverage.json`.

Initialize the private coverage state explicitly, then inspect it with:

```text
research coverage init
research coverage summary
research coverage gaps
research coverage show account_sessions
research coverage migrate-gaps
research coverage add-target accounts \
  --id account_configurations \
  --title "Account configuration boundaries"
```

`coverage add-target` creates an `UNTESTED` target with empty evidence,
hypothesis, experiment, path, gap, and dimension fields. It derives the parent
surface status using the same aggregation rules as other coverage mutations and
does not infer coverage from the new target.

An obsolete target may be removed only while it is still completely empty and
`UNTESTED`:

```text
research coverage remove-target accounts --id account_configurations
```

Removal validates the entire target before the atomic state write and refuses
any target with evidence, hypothesis, experiment, gap, path, dimension, or
other research-state fields. It never removes history or migrates coverage.

Add or update coverage only with explicit references to existing hypotheses,
experiments, and (when used) evidence references:

```text
research coverage update account_sessions \
  --target account_session_audience_binding \
  --status TESTED \
  --hypothesis HYP-NNN \
  --experiment EXP-NNN \
  --evidence path/to/committed-artifact.raw
```

Coverage statuses are `UNTESTED`, `PARTIAL`, `TESTED`, `DEFERRED`, and
`NOT_APPLICABLE`. `TESTED` means only that the declared target dimensions have
adequate linked evidence; it does not mean secure. `PARTIAL` records meaningful
coverage with known remaining paths. A gap is a bounded authorization behavior
that has not been adequately tested, not a finding.

Coverage relationships are normalized rather than free text:

- `owner`: the principal or account context that owns or controls the tested object.
- `destination/recipient`: a principal or account that receives the economic or resource effect of an object or operation, without implying ownership or API authority over the originating object.
- `sibling connected account`: another connected account that is neither the tested object's owner nor its destination/recipient.
- `unrelated account`: an independently authenticated account without the tested relationship.

Create and manage gaps explicitly:

```text
research coverage gap create --surface account_links --title "Browser binding" \
  --description "Account Link browser-flow account binding is untested." \
  --priority high --reason "No controlled browser-flow experiment yet."
research coverage gap close GAP-NNN --reason "Covered by reviewed experiment." \
  --hypothesis HYP-NNN --experiment EXP-NNN
research coverage gap defer GAP-NNN --reason "Required capability is unavailable."
```

Taxonomy-backed gaps require an explicit `--target` identifying the exact
coverage target; the CLI rejects unknown or cross-surface targets. The one
legacy AccountSession gap can be migrated explicitly with
`research coverage migrate-gaps`. The migration is narrowly validated and
idempotent; it changes only the structural target linkage.

A gap can guide the next hypothesis without implying a vulnerability. For
example:

```text
GAP-011 -> HYP-023 -> EXP-036 -> evidence -> conclusion
         -> GAP-011 CLOSED; surface remains PARTIAL while GAP-012 is open
```

The system never converts an entire surface to `TESTED` because one experiment
exists, and it does not infer historical coverage from nearby IDs or prose.

## Historical coverage reconciliation

Use the read-only inventory to review completed and incomplete experiments
without inferring coverage assignments:

```text
research coverage reconcile
research coverage reconcile --unreconciled
research coverage reconcile --represented
research coverage reconcile --experiment EXP-NNN
```

The inventory deduplicates live `experiments/EXP-*/experiment.json` records
against reconstructed `state/experiments.json` records, preferring live
metadata for duplicate IDs. It reports only explicit surface/target coverage
references. Native response artifacts are displayed as logical `REQ-NNN` IDs
and imported evidence as `EXT-NNN` IDs. It never changes coverage state.

The review workflow is:

```text
coverage reconcile
    -> human reviews experiment
    -> human identifies the authorization property established
    -> coverage update / gap create
    -> explicit coverage-state change
```

Reconciliation is an inventory aid, not a security assessment.

## Historical reconstruction review

Historical reconstruction is non-authoritative. Historical review assists human
reconciliation and does not itself establish coverage. Use the read-only review
layer to inspect reconstructed `LOG-*` branches before making any explicit
coverage decision:

```text
research history review
research history review LOG-020
research history review --status NEEDS_REVIEW
research history review --status READY
research history show LOG-020
```

The reviewer combines reconstruction grouping, branch-audit metadata, per-artifact
reconstruction records, imported evidence filenames, explicit hypothesis links,
and read-only coverage references. It never promotes reconstructed records,
updates coverage, or rewrites reconstruction data. `P_AS_D` remains delegated
platform context and is never treated as independent D authentication.

Review workflow:

```text
coverage/history review
    -> human reviews provenance and evidence
    -> human identifies the bounded authorization property
    -> coverage update / gap create
    -> explicit coverage-state change
```

## Bounded concurrency recorder

The recorder includes a two-request concurrency path for approved test-mode research:

```text
python3 bin/research.py concurrent-reversal EXP-NNN \
  --transfer-id tr_test \
  --amount-a 60 --amount-b 60 \
  --request-id-a REQ-A --request-id-b REQ-B \
  --idempotency-key-a trysec-a --idempotency-key-b trysec-b \
  --allow-test-mode-mutation \
  --verify-post-state --expected-amount 100
```

The command requires a `sk_test_` credential, the explicit `--allow-test-mode-mutation` flag, and `TRYSEC_ALLOW_TEST_MODE_MUTATION=I_UNDERSTAND` for the real Stripe API host. It performs exactly two requests, never retries, records independent timing and raw evidence, and treats transport failures as ambiguous. Use a local mock `--base-url` for infrastructure tests.
