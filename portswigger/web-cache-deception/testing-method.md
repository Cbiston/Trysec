# Testing for web cache deception

## 1. Map the dynamic resource

Choose a resource that returns user-specific content, such as a profile page, and establish its ordinary authenticated response. Use only accounts and data controlled by the assessment.

Record:

- request method and path;
- authentication context and cookies;
- response body fields that are private;
- cache-related request and response headers;
- whether the normal response is explicitly cacheable.

Do not use real users' private data as a test marker.

## 2. Establish cache behavior

Send a baseline request, then repeat it with the same identity and compare responses. Note cache indicators such as Age, X-Cache, CF-Cache-Status, Via, and Cache-Control when present. Header names and values vary by deployment. An X-Cache miss followed by hit can support that the first response was stored; dynamic may indicate bypass, while refresh may indicate revalidation. Cache-Control: public with positive max-age only suggests cacheability, since the cache may override origin directives. Compare response times as a secondary clue, never as sole evidence.

Use a harmless unique marker or a controlled account-specific value when possible. Keep the same URL for cache-hit comparisons; use a separate cache-busting control only when needed to distinguish origin responses from cached responses. For each independent probe, use a unique cache key so a response cached by an earlier probe does not contaminate the result. A changing query string may work if query parameters participate in the target cache key; verify this assumption. Burp Param Miner can add dynamic cache busters, and its generated requests can be reviewed in Logger.

## 3. Form one URL interpretation hypothesis

Test one cache-rule family at a time:

- Static extension: does an added extension make the cache classify a dynamic route as a static asset? Check whether the origin uses REST-style routing that maps the path to a resource and ignores a trailing segment, while the cache uses traditional file-style mapping and matches the suffix. For example, treat `/user/123/profile/wcd.css` only as a testable interpretation hypothesis; first establish what the controlled origin actually returns.
- Static directory: does placing or appending a path under a cacheable directory change cache classification?
- File name: does a filename-like path component trigger a static-file rule while the origin still resolves the dynamic resource?

Before testing, predict how the cache may map the URL to a resource, process delimiters, and normalize the path, then compare that prediction with the origin's behavior. A controlled sequence is: request the baseline endpoint, append an arbitrary path segment and compare its response, then add a static extension and check cache behavior. Test one extension at a time; Academy examples include .js, .css, .ico, and .exe. An unchanged origin response suggests path abstraction, while cache evidence tests the cache-rule hypothesis; neither alone proves unauthorized disclosure. Repeat per endpoint because origin routing may differ. Inspect raw proxy responses because sensitive fields may not be visible in the rendered page. Avoid browser-followed redirects when they could remove the session or invalidate local data and mask the result. Burp Scanner and the Web Cache Deception Scanner BApp can help identify candidates, but validate findings manually with controlled data and identities.

### Delimiter test sequence

For a suspected delimiter, compare the baseline endpoint with (a) the path plus arbitrary trailing text and (b) the path with one candidate delimiter before that text. Matching the baseline suggests the origin may truncate or parse at the delimiter; matching the arbitrary-text control suggests it may be ordinary path data. First rule out redirects, which can make responses look identical. Then append one static extension and test cache behavior. The browser may encode characters such as `{`, `}`, `<`, and `>`; `#` begins a fragment and is not sent in the HTTP request path. Also consider decoding order: a cache may apply its rule to an encoded path and decode before forwarding, while the origin may decode before route parsing. Inspect the raw request and establish what each accessible layer receives. Use one character per request, and keep Intruder enumeration inside the authorized lab or scope.

## 4. Verify the deception chain

For an authorized test, use two controlled identities or a victim account and a separate unauthenticated requester:

1. Warm the candidate URL only from the controlled victim session.
2. Verify that the origin response contains the victim's harmless private marker.
3. Request the exact same URL from the independent requester with victim credentials omitted.
4. Check whether the victim-specific marker is returned and whether cache evidence supports a cache hit.
5. Compare with the normal profile URL and a fresh/cache-busted control.

Do not classify a result as cache deception unless a separate requester can retrieve victim-specific content from the cache. Merely storing a response or observing a cache hit for public content is insufficient.

## 5. Preserve and classify

Preserve full raw requests and responses before analysis. Keep sanitized summaries separate. Record the cache, origin, URL, identity, response markers, cache headers, and controls. Use one hypothesis and one controlled experiment at a time. Stop if the behavior could expose data outside the controlled accounts.

Possible classifications: expected_behavior, observation, anomaly, candidate_finding, or confirmed_finding. A confirmed finding requires demonstrated unauthorized disclosure and reproducible evidence.

## Academy sections to study

1. Web caches and cache keys.
2. Constructing an attack.
3. Exploiting static extension cache rules.
4. Exploiting static directory cache rules.
5. Exploiting file name cache rules.
6. Prevention.

Record each lab's exact setup and solved-state evidence in a separate lab note. Do not treat Academy lab behavior as evidence about Stripe or another real target.
