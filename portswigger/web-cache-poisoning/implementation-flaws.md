# Web cache poisoning: implementation flaws

Implementation flaws come from quirks in how a particular cache builds keys, parses requests, or decides whether to store a response. The attack depends on a mismatch between the cache's interpretation and the application's interpretation; verify each behavior on the target rather than assuming it is universal.

## Cache probing reminders

- Use a cache oracle such as `X-Cache`, `Age`, response changes, or timing. A `hit` only says a response was served from cache; it does not by itself prove the cache key or poisoning behavior.
- Change one input at a time. Compare both the cache status and the response body.
- A cache-buster is useful only if it is actually keyed. Verify this before using it. Examples in the Academy labs included a unique query parameter and, in a different lab, the `Origin` header.
- Entries can expire (`Cache-Control: max-age=...`) or be refreshed by regular visitor traffic. Watch `Age`; if it drops, a clean response may have repopulated the key.

## Unkeyed query string

Some caches ignore the entire query string when building a key, even though the application processes and reflects it. A response generated for `/?marker=value` can then be served for `/` if both requests map to the same cache key.

In the Academy lab **Web cache poisoning via an unkeyed query string**, the home page reflected the URL in a canonical link. A harmless query was reflected on a cache miss, while a cached response could be served without regard to the query. The lab payload broke out of the quoted URL and injected a script:

```text
/?evil='/><script>alert(1)</script>
```

The lab was solved after the payload response was cached under the ordinary home-page key and the simulated visitor loaded it. The response had to be checked without the cache-buster; a hit containing the payload on an isolated cache-buster key was not enough.

## Unkeyed query parameter

Some caches include most query parameters but exclude specific ones, often tracking parameters such as `utm_content`. Param Miner can help identify supported parameters; validate findings by comparing responses and cache status.

In the Academy lab **Web cache poisoning via an unkeyed query parameter**, `utm_content` was supported and reflected in the canonical link, but excluded from the key. A stable keyed parameter such as `cb` helped isolate the probe: first cache a response for `?cb=VALUE`, then add `utm_content` while keeping the same `cb`. The cache could return the earlier response as a hit, showing that `utm_content` did not change the key. On a miss, the origin response reflected `utm_content`.

The reflected value could break out of the canonical URL and inject `alert(1)`. The final poisoning request omitted the cache-buster so it shared the ordinary home-page key. The lab solved after the simulated visitor received the poisoned response.

## Parameter cloaking

Parameter cloaking exploits disagreement about query delimiters or parsing rules. The cache may remove an excluded parameter while the application still interprets data placed inside that parameter as additional input.

### Extra delimiter hidden inside an excluded parameter

In the Academy **Parameter cloaking** lab, the cache excluded `utm_content` and treated a semicolon appended to it as part of that excluded parameter. The backend (Rails) also treated semicolons as parameter delimiters. This allowed a duplicate `callback` parameter to be hidden inside `utm_content`:

```text
/js/geolocate.js?callback=setCountryCookie&utm_content=probe;callback=alert(1)
```

The cache saw the keyed callback `setCountryCookie` and excluded the `utm_content` value. The backend split on `;`, saw a second `callback`, and used its final value, `alert(1)`. The JSONP response then invoked `alert(1)` with the country data. The victim's normal request for the script matched the poisoned cache key, and the Academy marked the lab solved.

### Duplicate keyed parameter after an excluded parameter

The reverse mismatch can also be useful. A cache may split on `&` but not `;`, while an application treats both as delimiters. A duplicate keyed parameter can then be placed after a semicolon within an excluded parameter. If the application gives precedence to the final duplicate, it uses the injected value while the cache key retains the earlier benign value. This is framework- and cache-specific.

## Fat GET requests

A fat GET is a GET request with a body. Some servers process parameters from that body, while a cache may build its key only from the request line. If the body can change the origin response without changing the key, a response may be stored under a misleading URL. A related case occurs when a cache treats POST and GET as equivalent for keying and serves a response generated from a POST body to GET visitors. These behaviors are uncommon and implementation-dependent.

### Academy lab: Web cache poisoning via a fat GET request

**Status:** Solved.

The page imports `/js/geolocate.js?callback=setCountryCookie`. The endpoint returns JSONP, so the callback name controls the JavaScript function invoked with the country data. A duplicate `callback` supplied in the GET body overrides the URL callback at the application, while the cache key remains based on the URL:

```http
GET /js/geolocate.js?callback=setCountryCookie HTTP/2
Content-Type: application/x-www-form-urlencoded

callback=alert(1)
```

The origin response invoked `alert(1)` while the cache key still matched the ordinary `setCountryCookie` script URL. The victim's regular page visit loaded the poisoned JSONP response, and the Academy marked the lab solved.

## Dynamic content in resource imports

Imported resources such as JavaScript and CSS are usually treated as static, but their responses may still reflect query-string input. If an importing page constructs a resource URL from reflected input, cache poisoning can inject content into the imported resource and affect every page that loads it.

For CSS imports, injected CSS may expose sensitive page data through CSS-based side channels. A related parsing edge case can occur when an imported resource omits a doctype: some browsers may sniff a reflected error response as CSS and process CSS content in it. The exact behavior depends on browser parsing, response headers, and cache behavior. A reflected error or a stylesheet cache hit alone does not establish that the browser will execute or interpret the content as intended; verify it in the lab browser.

## Evidence checklist

Before concluding that a cache-key flaw is exploitable, establish each link:

1. The application accepts or reflects the candidate input.
2. The cache ignores it, or parses it differently from the application.
3. The manipulated response is cacheable and is stored.
4. A normal request sharing the key receives the manipulated response.
5. In a lab, the Academy's simulated victim visits and the status changes to **Solved**.

## Sources

- [PortSwigger Web Security Academy: Exploiting cache implementation flaws](https://portswigger.net/web-security/web-cache-poisoning/exploiting-implementation-flaws)
- [PortSwigger Web Security Academy lab: Web cache poisoning via an unkeyed query string](https://portswigger.net/web-security/web-cache-poisoning/exploiting-implementation-flaws/lab-web-cache-poisoning-via-an-unkeyed-query-string)
- [PortSwigger Web Security Academy lab: Web cache poisoning via an unkeyed query parameter](https://portswigger.net/web-security/web-cache-poisoning/exploiting-implementation-flaws/lab-web-cache-poisoning-via-an-unkeyed-query-parameter)
- [PortSwigger Web Security Academy lab: Parameter cloaking](https://portswigger.net/web-security/web-cache-poisoning/exploiting-implementation-flaws/lab-web-cache-poisoning-parameter-cloaking)
