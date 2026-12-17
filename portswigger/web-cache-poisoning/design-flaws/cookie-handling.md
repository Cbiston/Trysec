# Exploiting cookie-handling vulnerabilities

## Vulnerability pattern

Applications often use cookies to vary response content. For example, a language preference cookie may cause the origin to return a localized page. If the cookie affects the response but is omitted from the cache key, the cache may serve one user's variant to later users requesting the same URL and host.

## Academy example

The Academy illustrates a request for `/blog/post.php?mobile=1` with `Cookie: language=pl`. The origin returns a Polish version, while the hypothetical cache key includes the request line and `Host` but not the cookie. If that response is cached, users requesting the same URL may receive the Polish version regardless of their own preference.

This is a cache-key mismatch: the origin varies content on a value the cache ignores. Cookie-based poisoning is relatively uncommon compared with header-based poisoning, and legitimate traffic can sometimes poison a cache accidentally, making the issue noticeable and likely to be resolved quickly.

## Testing notes

- Identify cookies that may influence response content, such as locale, theme, or device preferences.
- Compare responses with one cookie value changed at a time.
- Establish whether that cookie is part of the cache key and whether the response is actually cached.
- Verify whether a clean request with a different or absent cookie receives the earlier variant.

Use controlled accounts and harmless, non-sensitive variants in an authorized lab or test environment. A response difference alone does not prove cache poisoning.

## Defensive lesson

If a cookie changes shared response content, either include the relevant value in a safely designed cache key or bypass shared caching for those responses. Avoid broad cache-key exclusions that disregard cookies the application uses to select content.

## Source

- [PortSwigger Web Security Academy: Exploiting cache design flaws](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws) — “Using web cache poisoning to exploit cookie-handling vulnerabilities”.
