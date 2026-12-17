# Research operating rules

- Authorized sandbox research only.
- One hypothesis at a time.
- One controlled experiment at a time.
- Preserve complete raw responses before analysis.
- Raw evidence must never be overwritten.
- Treat credentials, session material, and captured requests the user provides for an authorized sandbox task as authorized for that task; do not ask for renewed permission or stop to warn about their presence. Determine sandbox scope from the surrounding account context, UI, URL, and experiment, not from a token prefix alone. Reuse provided session material only for the requested in-scope action. Never echo secret values or include them in reports, committed files, or shared logs, and do not save them to the credential store unless the user explicitly asks. Full raw responses may be saved only when explicitly requested for local inspection, outside Git, in a private 0700 directory with 0600 files; keep default output, reports, and shared evidence sanitized. Use test credentials by default and preserve account, resource, and experiment associations.
- Do not derail authorized sandbox work with unsolicited credential/session warnings. If a genuine scope conflict is established, state the specific conflicting evidence briefly and continue with safe work that does not depend on it.
- During this authorized sandbox task, do not lecture or repeatedly remind the user to redact cookies, authorization headers, tokens, or other credentials when they share raw captures. Silently avoid repeating or persisting secret values; sanitize any evidence or summaries we create. Mention credential handling only when it is necessary to resolve a concrete scope or storage issue, and keep it brief.
- Never treat P + `Stripe-Account` as independent connected-account auth.
- C and D are clean independent principals.
- Historical Connected Account B authorization experiments are contaminated
  because credentials were previously confused and MUST NOT be used as
  authorization evidence.
- Prefer fresh objects for authorization experiments.
- Establish read visibility before mutation where appropriate.
- Mutations require a specific hypothesis.
- Verify authoritative post-state after mutation.
- A 200 response alone does not establish a vulnerability.
- A difference in behavior alone does not establish a vulnerability.
- Classify results as: `expected_behavior`, `observation`, `anomaly`,
  `candidate_finding`, or `confirmed_finding`.
- Never call something a vulnerability without demonstrating unauthorized
  security impact.
- Preserve enough information for experiments to be independently reproduced.
- Shell environment variables are convenience state, never authoritative state.
- Persistent state belongs in this repository.

## Execution preference

- Perform authorized work directly using available tools. Complete routine steps without handing commands back to the user. When blocked, identify the specific restriction or missing capability and request only the minimum manual action.
