# XSS impact: cookies and session protection

Applications may use cookies to maintain a signed-in session. If JavaScript can read a session cookie, exposure may let an attacker misuse the session. Cookie theft is only one possible XSS impact; injected code may also perform actions available through the victim's page.

## Protections and limits

- **HttpOnly** prevents JavaScript from reading that cookie's value. It does not prevent XSS code from running or necessarily stop it from making authenticated requests through the page.
- The victim may not be signed in, or a session may expire before it can be misused.
- Additional session checks can limit the usefulness of a copied session value.

## Source

- [PortSwigger: Exploiting cross-site scripting vulnerabilities](https://portswigger.net/web-security/cross-site-scripting/exploiting)
