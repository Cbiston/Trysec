# XSS impact: CSRF defenses

## CSRF by itself

Cross-site request forgery tricks a logged-in user's browser into sending a request the user did not intend. A CSRF token helps a site reject many forged requests.

## Why XSS changes the threat

XSS runs code inside the vulnerable site's page. That code may be able to read page content or responses, including a CSRF token, and then make an authenticated request as the user. Traditional CSRF is often one-way (cause a request but cannot read its response); XSS can provide two-way access within the site's origin.

Therefore CSRF tokens alone do not protect an application from XSS. Preventing script injection is essential. The Academy describes a possible chain in which a stolen token is used for an email change, followed by a password-reset flow; whether that chain works depends on the site's account protections.

## Current Academy lab

**Exploiting XSS to bypass CSRF defenses — not yet marked solved.** The lab uses stored XSS in blog comments. First inspect the normal email-change flow on your own lab account: identify the request path, email parameter, and hidden token field. Then use the lab instructions to understand how a script executing on the same origin can access the page and its token.

## Source

- [PortSwigger: Exploiting cross-site scripting to bypass CSRF protections](https://portswigger.net/web-security/cross-site-scripting/exploiting)
