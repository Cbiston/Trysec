# Lab: Web cache poisoning with multiple headers

**Status:** Not yet recorded as solved locally.  
**Academy objective:** Poison the cache so the visitor's browser executes `alert(document.cookie)`.

## Finding

The lab's JavaScript resource endpoint `/resources/js/tracking.js` is vulnerable only when multiple headers are combined. `X-Forwarded-Scheme` set to a value other than `https` triggers a redirect to the same resource over HTTPS. Adding `X-Forwarded-Host` changes the redirect's host, so the `Location` header can point to an attacker-controlled exploit server. If that redirect response is cached, later requests for the resource can be sent to the exploit server.

## Solution outline

1. Load the lab home page through Burp. In Proxy > HTTP history, find the `GET` for `/resources/js/tracking.js` and send it to Repeater.
2. Add a cache-buster query parameter and `X-Forwarded-Host: example.com`. The Academy notes this alone does not affect the response.
3. Remove `X-Forwarded-Host` and add `X-Forwarded-Scheme: http`. Confirm the response is a `302` and inspect its `Location` header: it redirects to the same URL over HTTPS.
4. Add `X-Forwarded-Host: example.com` back while keeping `X-Forwarded-Scheme: http`. Confirm `Location` now points to `https://example.com/` (with the requested resource path as appropriate).
5. On the Academy exploit server, set the file path to `/resources/js/tracking.js`, put the lab's proof-of-concept payload in the body, and store it.
6. In Repeater, set `X-Forwarded-Host` to your exploit-server hostname and keep `X-Forwarded-Scheme` set to a non-HTTPS value. Replay until the response points to the exploit server and shows `X-Cache: hit`.
7. To verify the cached resource, use Burp's **Copy URL** on the request and load it in Burp's browser. The returned script should contain the payload; the Academy notes that `alert()` will not execute in this resource-check step.
8. Remove the cache-buster and keep replaying the poisoning request to refresh the normal cache key.
9. Reload the lab home page to simulate the visitor. The home page imports the poisoned tracking script; the lab is solved when the proof-of-concept runs. Continue refreshing the poison before its cache entry expires if needed. The simulated user visits roughly once per minute.

## Evidence and interpretation

- `X-Forwarded-Scheme` alone triggers the HTTPS redirect.
- Combining it with `X-Forwarded-Host` changes the redirect destination.
- The cached JavaScript response is served from the exploit server, confirmed by the `Location`/response content and cache-hit indicator.
- The home page loads the poisoned resource and the Academy marks the lab solved after the visitor simulation is affected.

Test only in the Academy lab. A redirect or cache hit alone is not enough; verify the poisoned resource is delivered and the simulated visitor executes it.

## Source

- [PortSwigger Web Security Academy lab: Web cache poisoning with multiple headers](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws/lab-web-cache-poisoning-with-multiple-headers)
