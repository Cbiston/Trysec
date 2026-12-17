# SSRF prevention

- Prefer fixed, application-defined destinations over accepting complete user-supplied URLs.
- If user-selected destinations are required, parse URLs with a maintained library and allow only the schemes, hosts, and ports the feature needs.
- Resolve hostnames and validate the resulting addresses against an explicit policy. Account for IPv4, IPv6, alternate representations, and changes between validation and connection.
- Disable redirects where possible. If redirects are required, validate every redirect target using the same policy.
- Apply outbound network controls so application servers cannot reach sensitive internal ranges or metadata services unless required.
- Set connection, read, and total timeouts; limit response size and accepted content types; avoid forwarding credentials or internal headers to fetched destinations.
- Keep errors generic to users and log enough sanitized detail for investigation.
- Test the complete fetch path, including proxies, DNS resolution, redirects, and any background workers that perform requests.
