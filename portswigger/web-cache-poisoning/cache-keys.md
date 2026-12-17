# Cache keys

## Core idea

A cache key is the subset of an HTTP request that a cache uses to decide whether it already has a response for an equivalent request. The Academy notes that this commonly includes the request line and `Host` header, but the exact key depends on the cache configuration.

If a later request has the same cache key, the cache may serve the earlier response without contacting the origin. Request components omitted from the key are unkeyed: the cache ignores them when matching requests, even though the origin may still process them.

## Why this matters for poisoning

The key security question is whether an input can change the origin's response while leaving the cache key unchanged. If so, an attacker may be able to cause a harmful response to be stored under a key shared by other users. Poisoning therefore requires both:

1. A request that makes the origin generate a harmful response.
2. A cacheable response stored under a key that victim requests will reuse.

An unkeyed input by itself is not a vulnerability. Confirm that it affects the origin response, that the response is stored, and that a clean request with the same key receives it.

## Testing notes

- Compare a baseline request with a request that changes one candidate input at a time, such as a header or cookie.
- Check whether the response changes and inspect cache indicators such as `Age`, `Cache-Control`, `Vary`, `Via`, and vendor-specific cache status headers. These are clues, not proof by themselves.
- Repeat the request with the same cache key to see whether the response is served from cache. Use a separate cache-busting control only after verifying which components participate in the key.
- Keep tests within an authorized lab or scope. Use harmless markers and avoid affecting other users.

## Source

- [PortSwigger Web Security Academy: Web cache poisoning](https://portswigger.net/web-security/web-cache-poisoning) — “How does a web cache work?” / “Cache keys”.
