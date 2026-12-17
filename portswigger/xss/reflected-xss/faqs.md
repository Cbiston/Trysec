# Reflected XSS: common questions

## Reflected XSS vs stored XSS

- **Reflected:** input arrives in a request and is included unsafely in that request's immediate response.
- **Stored:** input is saved by the application and included unsafely in a later response, often when another user views the affected page.

The difference is where the input persists and when it reaches the victim's browser: immediately from a crafted request, or later from stored application content.

## Reflected XSS vs self-XSS

In self-XSS, the victim has to submit attacker-supplied input themselves, often by pasting it into their own browser. It cannot normally be triggered remotely just by sending a crafted URL or cross-domain request, so PortSwigger generally considers it a low-impact issue.

## Source

- [PortSwigger: Reflected XSS — FAQs](https://portswigger.net/web-security/cross-site-scripting/reflected)
