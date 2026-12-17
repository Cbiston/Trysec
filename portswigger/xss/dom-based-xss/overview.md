# DOM-based XSS: sources and sinks

DOM-based XSS happens when browser-side JavaScript handles untrusted data in an unsafe way. The vulnerability can occur even if the server response itself does not contain the dangerous input as executable markup.

## Source → processing → sink

- A **source** is where data enters client-side code. Examples include `location.search` (the URL query string), `location.hash`, or data from the page.
- A **sink** is where code sends data to an operation that can interpret it as HTML or JavaScript. `document.write` is one example.
- **Processing** is any validation, transformation, or encoding between them.

The key question is whether there is an executable path from attacker-controlled source data to a dangerous sink without appropriate protection. A source or sink alone does not prove a vulnerability; trace the data flow between them and determine how the sink interprets it.

## Simple mental model

Think of the URL query as a package entering the page (`location.search`). Client-side code may inspect or transform it, then place it somewhere. If it passes the raw value to `document.write`, the browser may parse the value as HTML. If that HTML contains executable script in the current context, the browser can run it as part of the page's origin.

Safe handling means keeping untrusted data as data. Prefer text-oriented DOM APIs such as `textContent` when inserting plain text, rather than HTML-parsing sinks such as `document.write` or `innerHTML`.

## How it differs from reflected and stored XSS

Reflected and stored XSS describe input being unsafely included in server-generated responses. DOM-based XSS focuses on unsafe data flow in client-side code. In some real cases these categories can overlap; classify the flaw by tracing where the unsafe interpretation occurs.

## Source

- [PortSwigger: DOM-based XSS](https://portswigger.net/web-security/cross-site-scripting/dom-based)
