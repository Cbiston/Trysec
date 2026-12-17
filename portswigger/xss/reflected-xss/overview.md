# Reflected XSS: overview

Reflected XSS occurs when an application receives data in an HTTP request and includes it unsafely in the immediate response.

## Request-to-browser flow

Example request:

```text
/search?term=gift
```

The page may reflect the value as:

```html
<p>You searched for: gift</p>
```

Reflection alone is not a vulnerability. It becomes XSS if the value is inserted without suitable handling for its context, so the browser interprets it as markup or script instead of text.

1. An attacker crafts a URL containing input.
2. A victim's browser requests that URL.
3. The site reflects the input unsafely in the response.
4. The browser may execute the injected code in the site's origin.

The payload is reflected in the response to that request; it is not normally saved for later. The victim usually must be induced to visit the crafted URL.

## Impact and delivery

Code running in the site's page may perform actions and access or modify information available to that user. Reflected XSS usually requires an external lure, such as a link in a message. Stored XSS can be delivered from content inside the vulnerable site, so PortSwigger describes reflected XSS as generally less severe; actual impact depends on the application and delivery likelihood.

## Source

- [PortSwigger: Reflected XSS](https://portswigger.net/web-security/cross-site-scripting/reflected)
