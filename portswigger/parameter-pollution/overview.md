# Server-side parameter pollution methodology

Focused notes from PortSwigger Web Security Academy. Use the topic pages for technique and `labs/` for worked lab observations. Keep this index short; add new material to the relevant page.

## Topic guides

- [Fundamentals](fundamentals.md): terminology, scope, evidence standards, and test questions.
- [Query strings](query-strings.md): truncation, parameter injection, recognized keys, and duplicate-key behavior.
- [REST paths](rest-paths.md): path-segment construction, traversal, normalization, and route discovery.
- [Structured data](structured-data.md): JSON/XML request and response construction.
- [Automated testing and prevention](tools-and-prevention.md): scanner triage and defensive encoding guidance.

## Worked labs

- [Query-string pollution lab](labs/query-string-lab.md): reset-token field discovery and completed exploit chain.
- [REST URL pollution lab](labs/rest-url-lab.md): API definition discovery, version pivot, and completed exploit chain.

## Research discipline

These Academy labs are intentionally vulnerable training targets. Their results are `expected_behavior` for the lab and are not findings about real services. For real authorized assessments, follow [Fundamentals](fundamentals.md): establish parser behavior, then demonstrate unauthorized impact before classifying a vulnerability.

## Applying the method in an authorized sandbox

Keep target-specific captures, credentials, object IDs, and conclusions in that target's research repository. These Academy notes contain reusable procedure only.

1. **Map one operation before testing it.** Record the method, route, host, auth context, content type, query parameters, body fields, path values, and relevant headers. Organize fields by the resource action (create, read, update, deactivate/delete) and record which are user-controlled versus UI-generated.
2. **Preserve a baseline.** Capture the unmodified request and complete response, then record the authoritative post-state when the operation changes an object. A success status or returned field alone does not establish that the submitted configuration persisted.
3. **Change one parameter behavior at a time.** Keep the rest of the request fixed. Test duplication separately from delimiter injection, encoding changes, or nested-structure changes. For a create/update request, account for the persistent test object before sending a variant.
4. **Separate parser behavior from SSPP.** A repeated array selector that adds a field to the response is a parameter-parsing/response-projection observation. It becomes SSPP only when user-controlled input is shown to alter a downstream server-side request to an internal API through unsafe construction or encoding.
5. **Establish impact.** Compare the downstream behavior with a benign control and verify any changed object state or access using an authoritative read. A response difference, accepted parameter, or internal-operation label alone is not proof of SSPP or unauthorized impact.
6. **Classify and preserve the result.** Record `expected_behavior`, `observation`, `anomaly`, `candidate_finding`, or `confirmed_finding`, with the exact request variant, principal, object, response, and post-state needed to reproduce it. Never overwrite raw evidence; keep sanitized summaries separate.
