# Delivering XSS through web cache poisoning

## Vulnerability pattern

A simple cache-poisoning pattern occurs when an unkeyed request input is reflected into a response without context-appropriate output encoding, and that response is cacheable. The cache may store the response under a key that does not include the input, then serve it to later requests that use the same key.

## Academy example

The Academy illustrates a request where `X-Forwarded-Host` affects an Open Graph image URL in the HTML response. If that header is unkeyed, a crafted value can influence the reflected URL while leaving the cache key unchanged. If the resulting response is cached, other users requesting the matching URL may receive the injected markup.

The example demonstrates a chain of conditions, not a general property of the header:

1. The application uses the header to generate response content.
2. The value is reflected in an HTML context without safe encoding.
3. The cache does not include the header in its key.
4. The response is stored and reused for requests with the same key.

If any condition is absent, this specific poisoning path does not work. A header being unkeyed or reflected alone is not enough.

## Testing and evidence

In an authorized lab, use a harmless marker first and inspect the raw response to identify the reflection context and encoding. Separately establish whether the candidate header is unkeyed and whether the response is cacheable. Then verify with a clean request using the same cache key that the changed response is actually served. Use unique cache keys for exploratory probes on shared systems.

## Defensive lesson

Encode untrusted data for its output context, avoid using unnecessary request headers to construct HTML, and ensure shared cache behavior cannot serve a response influenced by one requester's unkeyed input to other users.

## Source

- [PortSwigger Web Security Academy: Exploiting cache design flaws](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws) — “Using web cache poisoning to deliver an XSS attack”.
