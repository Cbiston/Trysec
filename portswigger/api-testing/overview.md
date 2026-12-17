# API testing methodology

API testing maps and validates the interfaces through which applications exchange data. The Academy topic focuses on APIs not fully used by the front end, especially REST and JSON APIs, and includes server-side parameter pollution. API weaknesses can affect confidentiality, integrity, and availability.

## Workflow

1. [Recon](recon.md): identify API endpoints and map how to interact with them.
2. [API documentation](api-documentation.md): locate and review human-readable and machine-readable specifications.
3. [Endpoint interaction](endpoint-interaction.md): map supported methods and content types with controlled requests.
4. [Hidden surface discovery](hidden-surface-discovery.md): find undocumented routes, parameters, and unlinked content.
5. [Mass assignment](mass-assignment.md): identify and validate unintended object-field binding.
6. [Prevention](prevention.md): API method, schema, error, version, and mass-assignment controls.
3. Continue with endpoint identification, hidden parameters, and vulnerability-specific testing.

## Worked Academy labs

- [Exploiting an API endpoint using documentation](labs-api-documentation.md): route reduction, documentation discovery, and documented DELETE operation.
- [Finding and exploiting an unused API endpoint](labs-unused-endpoint.md): OPTIONS method discovery, PATCH schema/auth behavior, and end-to-end price-change verification.
- [Exploiting a mass-assignment vulnerability](labs-mass-assignment.md): hidden checkout field discovery and impact verification.

## Vulnerability methodology

- [Server-side parameter pollution](../parameter-pollution/overview.md): focused techniques, worked labs, and evidence standards.

Keep Academy exercises separate from real-target evidence. A lab result is training methodology, not a finding about another service.
