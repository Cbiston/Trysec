# Exploiting unsafe handling of resource imports

## Vulnerability pattern

Some applications use request headers that may be unkeyed to build URLs for imported resources, such as externally hosted JavaScript. If an attacker can influence the relevant header, the application may generate a script URL pointing to a host controlled by the attacker. If the response containing that URL is cached under a key shared with other users, their browsers may load and execute the attacker controlled script when they visit the matching page.

## Academy example

The Academy shows `X-Forwarded-Host` being used to construct the host portion of an imported JavaScript resource URL. The request's normal `Host` remains the site, while the forwarded host changes the generated script source. This only becomes a cache poisoning path if the header is unkeyed and the resulting response is cached and reused for requests with the same key.

## Conditions to validate

1. The application uses a request input to construct an imported resource URL.
2. The candidate input is unkeyed by the cache.
3. The imported resource can be made to point to an attacker controlled location.
4. The response is stored and later served to a clean request with the matching cache key.
5. The browser loads the resource in the context of the affected site.

Changing a URL in the response is not enough to prove impact. Confirm each step only in a controlled Academy lab or explicitly authorized test environment. Never point tests at real users or deploy a harmful script.

## Defensive lesson

Avoid deriving script and other resource origins from untrusted request headers. Use fixed, trusted origins and a restrictive Content Security Policy. Ensure cache behavior cannot share a response influenced by one requester with unrelated users.

## Source

- [PortSwigger Web Security Academy: Exploiting cache design flaws](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws) — “Using web cache poisoning to exploit unsafe handling of resource imports”.
