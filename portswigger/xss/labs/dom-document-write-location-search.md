# Lab: DOM XSS in `document.write` from `location.search`

**Status:** solved.

The Academy identifies `location.search` as the source and `document.write` as the sink.

## What that means

1. `location.search` exposes the URL query string to browser-side JavaScript.
2. The page's script takes data from that source.
3. The data reaches `document.write`, which parses its argument as HTML and writes it into the document.
4. If untrusted query data is not safely handled, the browser may interpret it as markup or script.

The lesson is to trace the actual client-side data flow from source to sink. A query parameter merely appearing in the URL is not enough to establish DOM XSS; the vulnerable behavior is its unsafe use by JavaScript.

## Safer coding lesson

Do not pass untrusted values to HTML-parsing sinks. If the goal is to display text, use a text-oriented API such as `textContent` so the browser treats the value as text.

## Source

- [PortSwigger: DOM XSS in `document.write` sink using source `location.search`](https://portswigger.net/web-security/cross-site-scripting/dom-based/lab-document-write-sink)
