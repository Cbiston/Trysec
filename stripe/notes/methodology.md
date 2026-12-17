# Experimental model

Every controlled experiment should record the following chain:

`Principal -> Action -> Object -> Result -> Authoritative post-state`

The four authorization contexts are:

1. **P** — the platform acting as itself.
2. **P acting as D** — P authenticates as P and uses `Stripe-Account:D`;
   this is delegated/platform context, not independent D authentication.
3. **D independent** — D authenticates with D's own credentials.
4. **C independent** — C authenticates with C's own credentials.
5. **U independent** — U is an independent Connect platform/control unrelated
   to P, C, or D. U authenticates with its own credentials and has a separately
   verified connected-account collection; this must not be conflated with P's
   collection.

Start with read visibility where appropriate, use fresh objects for
authorization experiments, and verify authoritative post-state after any
mutation.


## Durable recording model

The terminal is an execution interface, not persistent memory. The repository is the authoritative research memory. ChatGPT performs hypothesis reasoning, interpretation, and strategy; Codex performs local implementation, experiment recording, evidence preservation, and reproducibility tooling.

Future experiments begin with a durable `research experiment start`, write request metadata before any execution, preserve raw responses immutably, and generate sanitized derivatives. Post-state is recorded separately after a mutation. `/tmp` is scratch space only; future experiments must not depend on it for evidence or state.

## Hypotheses, experiments, observations, and derived hypotheses

The research chain is:

```text
Hypothesis -> Experiment -> Observation -> Derived hypothesis
```

A hypothesis is a falsifiable question defined before testing. An experiment is
a controlled procedure used to investigate it. An observation is a structured,
evidence-backed fact or difference noticed during that experiment. A derived
hypothesis is a new falsifiable question motivated by an observation. Notes
remain free-form research notes; observations do not replace them.

An interesting observation is not automatically a security vulnerability. Its
factual summary and interpretation are recorded separately, and any security
classification requires later evidence and review. Creating an observation or
branching a hypothesis never changes coverage status; coverage remains an
explicit, evidence-driven operation.

## Coverage versus hypotheses

A hypothesis asks one scoped research question. A coverage gap identifies an
authorization behavior that has not yet been adequately tested. Closing a gap
is not a security finding and does not imply that a surface is secure.

Coverage is multidimensional: a record may declare resource/surface, operation,
principal or delegated context, authorization mechanism, relationship, and
relevant lifecycle state. Dimensions that do not apply are recorded as `N/A`;
undeclared paths remain untested rather than being inferred.

Coverage state is private in ignored `state/coverage.json`; the public
`config/coverage-schema.json` contains only reusable taxonomy and enums.
Coverage assertions link existing hypothesis IDs, experiment IDs, and optional
evidence references. The CLI rejects dangling references and requires a completed
experiment to close a gap. Historical experiments are not imported into coverage
automatically.

The intended lifecycle is:

```text
GAP-011 -> HYP-023 -> EXP-036 -> evidence -> conclusion
         -> GAP-011 CLOSED; surface remains PARTIAL if GAP-012 remains open
```

Choose the next experiment from the highest-priority open gap whose prerequisites
and capabilities are available. Do not calculate or publish a global percentage:
coverage dimensions are not equally weighted, and `TESTED` is a bounded research claim rather than a security score.

Coverage gaps are first-class target-linked records. Taxonomy-backed gaps must
name the exact target; titles and descriptions are never used to infer linkage.
The explicit `research coverage migrate-gaps` command repairs the legacy
AccountSession lifecycle gap without changing its historical timestamps or
experiment/evidence records.

## Historical reconciliation

`research coverage reconcile` is a read-only inventory of experiment metadata.
It merges live experiment directories with reconstructed historical records by
experiment ID, preferring live metadata when both sources contain the same ID.
It does not infer coverage from titles, hypotheses, endpoints, dates, or
proximity. Only explicit surface/target experiment references count as
represented.

The output helps a researcher review an experiment, identify the actual
authorization property established, and then make an explicit `coverage update`
or `gap create` decision. It is not a security assessment and does not change
coverage state.

## Historical reconstruction review

Historical reconstruction is non-authoritative. Historical review assists human
reconciliation and does not itself establish coverage. The read-only
`research history review` layer reports grouping confidence, per-artifact
authentication context, evidence filenames and logical IDs, controls, unresolved
questions, contamination metadata, and explicit coverage references.

`READY` is possible only when preserved evidence and explicit artifact provenance
appear sufficient for a bounded human claim. `NEEDS_REVIEW` is conservative when
provenance is `not_explicit`; high-confidence grouping or hypotheses do not
override weak artifact provenance. `P_AS_D` is delegated platform context, not
independent D authentication. `CONTAMINATED` and `INSUFFICIENT` are review aids,
not security conclusions.

The reviewer never promotes LOG records, updates coverage state, or changes
reconstruction data.
