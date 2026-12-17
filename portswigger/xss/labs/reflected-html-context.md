# Lab: reflected XSS into HTML context with nothing encoded

**Status:** solved.

The search feature reflects the search term into ordinary HTML body content without encoding it. The Academy solution uses this harmless proof-of-execution input:

```html
<script>alert(1)</script>
```

After submitting it in the search box, the browser parses the reflected `<script>` element and executes `alert(1)`. The solved banner confirms execution.

## What this demonstrates

- The search term is an entry point and is reflected in the immediate response.
- The reflection is in an HTML context.
- Nothing is encoded in this lab, so the browser interprets the input as markup.
- The alert proves execution; ordinary reflection alone would not.

This payload applies to this lab's specific context. Attribute and JavaScript-string contexts require separate analysis and appropriate defenses.

## Source

- [PortSwigger lab: Reflected XSS into HTML context with nothing encoded](https://portswigger.net/web-security/cross-site-scripting/reflected/lab-html-context-nothing-encoded)
