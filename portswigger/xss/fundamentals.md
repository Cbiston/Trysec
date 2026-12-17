# XSS fundamentals

## What XSS is

Cross-site scripting (XSS) occurs when a website causes a browser to execute attacker-controlled JavaScript as part of the website's page. The code runs in the victim's browser and is associated with the vulnerable site's origin.

XSS is about untrusted input being interpreted as executable content. Seeing input reflected in a page is not enough by itself; context and encoding determine whether it executes.

## Same-origin policy

An origin is the combination of **scheme, host, and port**. For example, `http://localhost:3001` differs from `http://localhost:3002` (port) and `https://localhost:3001` (scheme).

The browser generally prevents JavaScript from one origin reading private page data belonging to another origin. But SOP does not isolate a page from script already running in that page. If Commerceland at `http://localhost:3001` has XSS, that injected code runs as part of that origin and may interact with page data and actions available to the signed-in user.

SOP does not block every cross-origin request. CORS is a separate server-controlled mechanism that can allow selected cross-origin response reads.

## Main XSS types

- **Reflected:** request input is unsafely included in the immediate response.
- **Stored:** input is saved by the site and later included in a page.
- **DOM-based:** unsafe handling occurs in browser-side JavaScript.

The labels describe how input reaches the vulnerable browser context. In each case, the important question is whether the browser treats attacker-controlled data as code or markup.

## Why `alert()` is used in labs

A popup is a visible proof that JavaScript executed; XSS is not inherently about popups. `alert(document.domain)` can also show the origin associated with the executing script. Use harmless proof-of-execution checks in authorized labs.

## Source

- [PortSwigger: What is cross-site scripting?](https://portswigger.net/web-security/cross-site-scripting)
