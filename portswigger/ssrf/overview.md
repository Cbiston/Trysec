# SSRF overview

Server-side request forgery (SSRF) occurs when an application can be induced to make a server-side request to a destination chosen or influenced by a user. The server may be able to reach systems and network locations that the user’s browser cannot.

## Typical request flow

An application feature accepts a URL or other destination, the backend fetches it, and the application uses or returns the result. Common examples include stock checks, URL previews, image imports, webhook validation, and document conversion.

The PortSwigger example shown in the supplied screenshot is a stock-check feature. The browser sends a `stockApi` URL to `/product/stock`; the application then requests that URL to retrieve stock information. The key testing question is whether the destination can be changed to an unintended host or service.

## Main forms

- **Server-target SSRF:** the response or another visible behavior reveals the result of the server-side request.
- **Blind SSRF:** the request is made, but its response is not returned to the user. Detection may rely on a controlled external interaction or a measurable side effect.

## Potential impact

Depending on network placement and application behavior, SSRF can expose internal services, reach administrative interfaces, retrieve sensitive data, or interact with cloud metadata services. These outcomes are possibilities to validate in an authorized lab; the presence of a URL-fetching feature alone does not establish impact.

## Evidence standard

Record the feature and parameter that influence the destination, the controlled destination used, the observed server-side interaction, and the response or side effect. Do not infer access to internal data from a changed status code or timing difference alone.
