# Reflected XSS: testing workflow

Use this workflow only on systems you are authorized to test.

1. **Find entry points.** Check request parameters in the URL and body, path data, and relevant headers.
2. **Use a unique marker.** Submit a short random alphanumeric value and search the response for it. A unique marker makes reflection easy to identify.
3. **Identify every reflection context.** Determine whether the value appears in HTML text, an attribute, a JavaScript string, or another context. The context determines how the browser parses it.
4. **Check transformations.** See whether the application encodes, filters, truncates, or changes the input.
5. **Test a context-appropriate harmless proof.** In Burp Repeater, modify the request and inspect the response. A reflected marker is not proof of code execution.
6. **Verify in a browser.** Confirm that the candidate actually executes in the intended authorized environment; a response that looks promising in Repeater may behave differently in a browser.

PortSwigger's example proof is `alert(document.domain)`, which visibly indicates execution and identifies the domain. The payload must fit the reflection context; do not assume one payload works in every context.

## Source

- [PortSwigger: How to find and test for reflected XSS](https://portswigger.net/web-security/cross-site-scripting/reflected)
