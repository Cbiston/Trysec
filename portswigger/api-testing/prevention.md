# API security prevention

## General API controls

- Secure API documentation when it is not intended to be public, and keep published specifications accurate and current so legitimate testers can see the attack surface.
- Allowlist permitted HTTP methods for each endpoint.
- Validate the expected content type for every request and response.
- Use generic external error messages where detailed parser or implementation errors would disclose useful information; retain diagnostic detail in protected server logs.
- Apply protections consistently across all API versions, including older or non-production versions that remain reachable.

## Prevent mass assignment

Allowlist the properties each operation is permitted to update. Block or, preferably, never bind sensitive properties such as roles, permissions, account status, or pricing controls from user-controlled request bodies. Use explicit request schemas/DTOs and authorization checks for sensitive changes rather than binding arbitrary request fields to internal objects.

## Prevent server-side parameter pollution

Construct internal URLs and structured payloads with context-aware libraries rather than string concatenation. Validate inputs against expected formats and encode them for the destination context. Keep routing and authorization decisions independent of attacker-controlled path/query fragments.
