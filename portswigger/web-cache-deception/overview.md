# Web cache deception

## Core idea

Web cache deception occurs when a cache and the origin server interpret the same URL differently. The cache may classify a request as static because of a file extension, directory, or filename rule, while the origin routes it to a dynamic endpoint that returns private, user-specific content. If the cache stores that response under a URL an attacker can request, the attacker may retrieve the cached private response.

The attack chain is:

1. A victim, while authenticated, requests an ambiguous URL for a sensitive dynamic resource.
2. The cache treats the URL as cacheable static content.
3. The origin interprets it as a request for the victim's dynamic/private resource.
4. The cache stores the origin response.
5. A separate requester fetches the same cache key and receives the victim-specific response.

The Academy illustration uses a profile path with an added .js-looking suffix. This is an example of a cache/origin parsing discrepancy, not a universal payload.

## Deception versus poisoning

- Web cache deception: trick the cache into storing sensitive dynamic content that the origin returns. The security impact is unauthorized disclosure of that content.
- Web cache poisoning: manipulate cache-key handling or request inputs so a malicious response is stored and then served to other users.

Both involve caches, but the mechanism and evidence are different.

## Cache basics

A cache sits between clients and the origin. On a cache miss, it forwards the request to the origin and may store the response according to configured rules. On a cache hit, it serves a stored response without contacting the origin.

A cache key identifies which requests share a cached response. Cache rules determine which paths, file types, or responses may be stored. Differences in path parsing, normalization, cache keys, or cacheability rules can create the conditions for deception.

Useful response clues include Age, Cache-Control, Vary, Via, and vendor-specific cache status headers. For example, X-Cache: hit commonly indicates a cache-served response; miss commonly indicates an origin fetch and may be followed by a hit on a repeat request; dynamic commonly indicates content was generated dynamically and is unsuitable for caching; refresh commonly indicates stale content was revalidated. Exact values are implementation-specific. Cache-Control: public with max-age greater than zero suggests cacheability, but a cache may override it, so it does not prove the response was actually cached. A large response-time difference for the same request may be another clue, but timing alone is not proof. Confirm with repeated controlled requests and independent evidence.

## Cache keys and cache rules

A cache key is generated from parts of an HTTP request to decide whether it matches a stored response. Common elements are the URL path and query parameters; some caches may also use headers, content type, or other request properties. If two requests produce the same cache key, the cache may treat them as equivalent and serve the stored response.

Cache rules separately decide what may be stored and for how long. Static resources are common cache targets; dynamic user-specific responses should generally bypass shared caching or be isolated by a safe cache key. Keep these two questions distinct during testing:

1. Does the cache consider this request equivalent to an earlier request? That is cache-key behavior.
2. Does a cache rule classify the response as eligible for storage, and for what duration? That is cache-rule behavior.

The Academy examples of URL-based rules include:

- **Static extension rules:** match file extensions such as .css or .js.
- **Static directory rules:** match paths under a prefix such as /static or /assets.
- **File-name rules:** match well-known names such as robots.txt or favicon.ico.

Caches may also use custom rules based on query parameters or dynamic analysis. Do not assume every cache uses the same key or rule configuration.

## Constructing an attack

The Academy's general workflow is to identify a dynamic endpoint that returns sensitive data, find a difference in how the cache and origin map URLs, process delimiters, or normalize paths, then test whether that difference causes a dynamic response to be cached. Review raw responses in Burp because sensitive fields may not appear in the rendered page. GET, HEAD, and OPTIONS endpoints are useful candidates; state-changing requests are generally less likely to be cached.

When testing, avoid following browser redirects if they could remove the session or invalidate local data and hide the behavior. Inspect the response directly in the proxy.

Use a unique cache key for each probe. The Academy notes that the URL path and query parameters are commonly part of the key; a changing query string can act as a cache buster when that deployment includes it in the key. Confirm the actual key behavior rather than assuming every cache includes query parameters. Burp's Param Miner can add dynamic cache busters; review the resulting requests in Logger. For controlled validation, keep the victim and independent-requester sequence reproducible while ensuring each trial cannot accidentally reuse a previous trial's cached response.

## Static extension rules and path mapping

Static-extension cache rules commonly match suffixes such as .css and .js. A path-mapping discrepancy can arise when a cache uses traditional file-style mapping but the origin uses REST-style routing. In the Academy's illustrative pattern, `/user/123/profile/wcd.css` may be routed by the origin to `/user/123/profile`, with `wcd.css` treated as a non-significant trailing parameter, while a cache may interpret the full path as a `.css` file under the profile path. If the cache stores the dynamic profile response based on that extension, the response may be retrievable under the shared cache key.

This is only a candidate interpretation to verify on an authorized target. Framework routing and cache parsing differ, and a suffix alone does not establish cacheability or exposure.

### Testing path-mapping discrepancies

The Academy suggests checking origin and cache interpretation in sequence, using an authorized endpoint and controlled data:

1. Establish the base endpoint response.
2. Add an arbitrary path segment and compare the response. If it still contains the same controlled resource data, the origin may be ignoring that added segment.
3. Add a static extension to that path and check whether the response is stored. A cache hit may indicate that the cache considered the full suffixed path and applied a matching extension rule.
4. Check extensions individually; examples shown include `.js`, `.css`, `.ico`, and `.exe`.

A response that remains the same only suggests origin path abstraction. It does not alone establish cache storage. A cached response supports a cache-rule hypothesis but still does not establish unauthorized disclosure. Path abstraction may differ across endpoints, so record results per endpoint and validate any impact only with controlled identities and harmless data. The Academy also mentions Burp Scanner and the Web Cache Deception Scanner BApp as detection aids; scanner output should be manually validated.

## Delimiter discrepancies

Caches and origins can disagree about which URL characters separate a route from parameters, formats, or other path data. The Academy examples illustrate several framework-specific cases:

- **Spring matrix parameters:** Spring uses semicolons for matrix variables. An origin using Spring may treat `;` as a delimiter and route `/profile;foo.css` as `/profile`, while a cache that treats the semicolon as ordinary path text may see a `.css` suffix and apply a static-extension rule.
- **Rails format suffixes:** a Rails origin may treat a dot suffix as a requested response format. The Academy example says `/profile.css` can fail if no CSS formatter exists, while `/profile.ico` may fall back to the default HTML profile response if `.ico` is not recognized by the framework. A cache configured to store `.ico` responses could then misclassify that dynamic response.
- **Encoded null:** the example `/profile%00foo.js` describes OpenLiteSpeed treating `%00` as a delimiter, so the origin routes `/profile`; other frameworks may reject the encoded null. A cache such as Akamai or Fastly may interpret `%00` and the remainder as path text, creating a parsing difference.

These are examples, not portable payloads. Framework versions, server configuration, proxies, and decoding order affect behavior. The browser is another parser in the chain: it may percent-encode characters such as `{`, `}`, `<`, and `>`, while `#` starts a fragment that is not sent as part of the HTTP request path. As a result, some characters cannot be used literally as path delimiters from a browser. If a downstream cache or origin decodes an encoded form, behavior may differ, but verify the exact request that reaches each layer. Test one delimiter or encoding at a time on an authorized endpoint, observe the raw request/response at each accessible layer, and establish actual cache storage and cross-user impact before drawing conclusions.

### Testing delimiter discrepancies

The Academy's procedure compares responses in stages:

1. Record a baseline response for the target endpoint.
2. Append an arbitrary string to the path. If the response matches the base response, check for a redirect; an identical response caused by redirection means this endpoint is a poor candidate, so choose another.
3. Put one possible delimiter between the original path and the arbitrary string. If the response now matches the baseline, the origin may treat that character as a delimiter and ignore the trailing string. If it matches the arbitrary-string response instead, the origin may treat the character as ordinary path data.
4. For a character that appears to delimit at the origin, append a static extension and examine cache behavior. A cached response supports the hypothesis that the cache treats the delimiter as ordinary path text and applies an extension rule.

The Academy example uses `/settings/users/list` as a base, an arbitrary appended string, and a semicolon candidate. It then tests a suffixed path such as `/settings/users/list;aaa.js`, where the origin treats `;` as a delimiter while the cache may evaluate the full path. The reasoning is based on response comparisons and cache evidence; validate each stage rather than assuming the interpretation.

The Academy suggests testing ASCII characters and common extensions such as `.js`, `.css`, `.ico`, and `.exe`, and mentions Burp Intruder for controlled enumeration. If used in an authorized lab, ensure payload encoding does not silently transform the candidate delimiter; review Intruder's payload-encoding settings and inspect the actual requests. Do not run broad character enumeration against systems without explicit authorization.

## Delimiter decoding and processing order

Encoded delimiters can create a discrepancy even when cache and origin recognize the same delimiter character, if they decode at different stages:

- For `/profile%23wcd.css`, the Academy example has the origin decode `%23` to `#` and treat it as a delimiter, returning `/profile`. The cache recognizes literal `#` as a delimiter but does not decode `%23` before applying its extension rule; it sees a `.css` path and may store the origin response.
- For `/myaccount%3fwcd.css`, the cache example applies its extension rule to the encoded URL first, then decodes `%3f` to `?` before forwarding. The origin receives `/myaccount?wcd.css` and treats `?` as the query delimiter, routing to `/myaccount`.

These examples show that the order of cache-rule evaluation, percent-decoding, and forwarding matters. Capture the raw request and determine what each layer receives; do not infer downstream parsing from the browser's address bar alone.

## Academy testing areas

The Academy topic organizes examples around:

- static extension cache rules;
- static directory cache rules;
- file-name cache rules.

These are separate ways a cache may classify an ambiguous URL. Study and test each category independently. The solved path-mapping lab is recorded in [lab-path-mapping.md](lab-path-mapping.md). The solved path-delimiter lab and its evidence are recorded separately in [lab-path-delimiters.md](lab-path-delimiters.md).

## Evidence needed

A convincing demonstration should establish all parts of the chain using controlled accounts and harmless data:

- the victim's authenticated request reaches a dynamic origin resource;
- the cache stores the response for the tested URL;
- an independent unauthenticated or separate-account request receives that same victim-specific content;
- cache headers, request timing, or repeated controls support that the response came from the cache;
- a cache-busting control or a fresh URL helps distinguish cached content from a normal origin response.

A cacheable response alone, a changed status code, or an unusual URL is not enough. Verify the actual confidential-data disclosure and keep the test within the authorized scope.

## Defensive controls

- Bypass shared caching for authenticated or user-specific responses unless the cache key safely separates users.
- Apply cache rules to a strict allowlist of static resources rather than broad suffix or path heuristics.
- Make cache and origin agree on path parsing and normalization.
- Set explicit cache directives for sensitive dynamic responses, such as private or no-store, where appropriate.
- Validate the behavior from both the victim and independent requester perspectives.

## Source and scope

These notes summarize the PortSwigger Web Security Academy screenshots reviewed on 2026-11-09. The screenshots establish the topic definition, the deception/poisoning distinction, the cache-miss/cache-hit model, the cache-key and cache-rule distinction, the three cache-rule categories, the general attack-construction workflow including unique cache keys during testing, the static-extension example contrasting traditional and REST-style path mapping, and the two-stage path-mapping test with extension examples. Detailed lab procedures and results should be added only after studying or completing those sections.
