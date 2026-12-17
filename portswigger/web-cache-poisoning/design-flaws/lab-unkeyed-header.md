# Lab: Web cache poisoning with an unkeyed header

**Status:** Not yet recorded as solved locally.  
**Academy objective:** Poison the cache so the visitor's browser executes `alert(document.cookie)`.

## Finding

The lab uses the `X-Forwarded-Host` request header to build an absolute URL for a JavaScript resource at `/resources/js/tracking.js`. The header is unkeyed, so changing it can affect the response without changing the cache key. The lab response is cacheable; replaying the request can produce `X-Cache: hit`.

## Solution outline

1. Open the lab home page through Burp and send its `GET` request to Repeater.
2. Add a cache-buster query parameter, for example `?cb=1234`, to get a fresh response while testing.
3. Add an arbitrary `X-Forwarded-Host` value and send the request. Confirm the response uses it in the absolute JavaScript import URL.
4. Replay the request and check for `X-Cache: hit` to verify the response is being served from cache.
5. In the Academy exploit server, set the file path to `/resources/js/tracking.js`, put the lab's required proof-of-concept payload in the body, and store the exploit.
6. Remove the cache-buster from the home-page request and set `X-Forwarded-Host` to your own exploit-server hostname, in the form `YOUR-EXPLOIT-SERVER-ID.exploit-server.net`.
7. Replay until the response reflects the exploit-server URL and shows `X-Cache: hit`.
8. Load the poisoned home page to simulate the visitor. The Academy notes that the cache expires every 30 seconds; repeat the poisoning request if the visitor has not hit the poisoned response before expiry.

## Evidence and interpretation

- The response's script URL changes when `X-Forwarded-Host` changes.
- The cache serves the response again with `X-Cache: hit`.
- A clean browser request to the same cache key loads the replacement script and triggers the lab's proof of impact.

The cache-hit header alone does not prove successful exploitation. Confirm that the clean visitor request receives the response containing the controlled script URL and that the lab registers as solved.

## Source

- [PortSwigger Web Security Academy lab: Web cache poisoning with an unkeyed header](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws/lab-web-cache-poisoning-with-an-unkeyed-header)
