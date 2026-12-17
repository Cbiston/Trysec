# Preventing web cache poisoning

## Review whether caching is needed

Disabling caching is the most direct prevention where it is practical. If caching is needed, restrict it to responses that are safe to share, such as carefully defined static resources. Be precise about what qualifies as static and ensure request input cannot make the origin return attacker-controlled content in place of a genuine resource.

Review CDN and other third-party defaults as part of the threat model. Understand which request headers and other inputs they support, and whether those inputs affect the origin response without affecting the cache key. Disable headers or features the application does not need.

## Configure keys and requests safely

- If an input must affect the response, ensure the cache accounts for it safely. If excluding a component from the key for performance, consider rewriting the request so the origin does not process that component in a way that changes the response.
- Do not accept “fat GET” requests (GET requests with a body) unless they are explicitly required and safely handled. Some third-party technologies may allow them by default.
- Review cache behavior after configuration or dependency changes; implementation quirks can change whether a response is shared.

## Fix underlying vulnerabilities

Patch client-side vulnerabilities even when they do not initially appear exploitable. Unexpected cache behavior or implementation quirks may create a new path to exploit them later.

## Source

- [PortSwigger Web Security Academy: Web cache poisoning](https://portswigger.net/web-security/web-cache-poisoning) — “How to prevent web cache poisoning vulnerabilities”.
