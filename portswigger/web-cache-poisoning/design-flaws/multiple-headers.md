# Using multiple headers

## Core idea

Some applications are not vulnerable through one unkeyed input alone, but become vulnerable when multiple unkeyed inputs are combined. Each input may affect a different part of the response, and together they can create a harmful response that the cache stores under a key shared with ordinary requests.

## Academy example: HTTPS redirect

The Academy shows a site enforcing HTTPS by redirecting requests that appear to use another protocol. A request to `/random` with `X-Forwarded-Proto: http` receives a redirect to the same host and path over HTTPS. This behavior alone is not necessarily vulnerable.

Combined with an earlier issue where an unkeyed header can influence dynamically generated URLs, an attacker may be able to alter the redirect destination and cause a cacheable response to send users to a malicious URL. The important lesson is to evaluate interactions between inputs and response-generation logic, not just each header in isolation.

## Testing approach

1. Identify candidate unkeyed inputs independently and record which response elements each one affects.
2. Form a specific hypothesis about how two or more inputs could combine to change a redirect or other cacheable response.
3. Change one input at a time, then combine them, comparing responses and cache behavior with controlled cache keys.
4. Confirm that a clean request sharing the key receives the altered response before treating the chain as demonstrated.

Use harmless markers and authorized labs. Avoid following unexpected redirects during analysis; inspect the `Location` header directly.

## Defensive lesson

Validate and normalize forwarded headers at the trusted proxy boundary. Applications should not blindly trust client-supplied protocol or host metadata when building redirect destinations. Review combinations of proxy headers and cache behavior, and ensure cache keys or bypass rules safely account for response-varying inputs.

## Source

- [PortSwigger Web Security Academy: Exploiting cache design flaws](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws) — “Using multiple headers to exploit web cache poisoning vulnerabilities”.
