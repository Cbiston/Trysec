# Lab: Web cache poisoning with an unkeyed cookie

**Status:** Not yet recorded as solved locally.  
**Academy objective:** Poison the cache with a response that executes `alert(1)` in the visitor's browser.

## Finding

The lab excludes cookies from its cache key. The first home-page response sets a `fehost` cookie (the Academy example shows `fehost=prod-cache-01`). On a subsequent request, the cookie value is reflected inside a double-quoted JavaScript object in the response. This creates a path to influence a cacheable response through an unkeyed cookie.

## Solution outline

1. With Burp running, load the lab home page and inspect the first response in Proxy > HTTP history. Note the `fehost` cookie value set by the server.
2. Reload the home page and inspect where the `fehost` cookie value appears in the response. The lab reflects it inside a double-quoted JavaScript object.
3. Send the home-page request to Repeater and add a unique cache-buster query parameter.
4. Change the `fehost` cookie value to an arbitrary string and confirm it is reflected in the response.
5. Replace the value with a string that breaks out of the quoted value and runs the lab's proof-of-concept, for example:

   ```http
   Cookie: fehost=someString"-alert(1)-"someString
   ```

6. Replay the cache-busted request until the response contains the payload and indicates a cache hit (`X-Cache: hit`).
7. Load the corresponding URL in the browser to confirm the alert executes.
8. Remove the cache-buster and replay the poisoned request so the lab's simulated visitor receives the payload. Repeat as needed until the lab is marked solved.

## Evidence and interpretation

- The origin response reflects the modified `fehost` cookie in the JavaScript object.
- The cache key remains the same because cookies are excluded.
- A later response for the same cache key contains the injected value and is marked as a cache hit.
- The visitor's browser executes the harmless lab alert, and the Academy marks the lab solved.

Use only the Academy lab and its harmless proof-of-concept. A reflected cookie or cache hit by itself is not proof that the lab's complete poisoning chain succeeded.

## Source

- [PortSwigger Web Security Academy lab: Web cache poisoning with an unkeyed cookie](https://portswigger.net/web-security/web-cache-poisoning/exploiting-design-flaws/lab-web-cache-poisoning-with-an-unkeyed-cookie)
