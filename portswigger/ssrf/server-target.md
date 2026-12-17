# SSRF attacks against the server

## Stock-check example

A shopping application may let a user check whether an item is in stock at a particular store. The browser submits a URL for the backend stock API to the application's `/product/stock` endpoint. The application then makes the HTTP request to that URL, retrieves the stock status, and returns the result to the user.

Conceptually, the browser request contains a parameter like:

```http
POST /product/stock HTTP/1.0
Content-Type: application/x-www-form-urlencoded

stockApi=http://stock.weliketoshop.net:8080/product/stock/check?productId=...
```

The SSRF condition arises when the caller can change the destination supplied in `stockApi` and the server performs the resulting request.

## Local administrative endpoint example

The Academy example changes the supplied destination to:

```text
http://localhost/admin
```

The application server fetches `/admin` and returns its contents. The endpoint may normally restrict access to authenticated users, but trust the request because it originates from the local machine. The SSRF makes the request appear to come from that trusted location, bypassing the endpoint's usual network-based access restriction.

This demonstrates the central trust-boundary issue: a server-side URL fetch can use the application's network position and privileges. The resulting impact depends on what the server can reach and what the vulnerable feature exposes.

## Testing notes

- Identify a feature that causes the backend to fetch a user-influenced URL.
- Establish a normal request and then, only in an authorized lab, change the destination to the lab's specified local endpoint.
- Confirm both the server-side fetch and what data or behavior becomes visible in the feature's response.
- Do not generalize a lab result into a claim that another system exposes an admin endpoint; validate each target within its authorized scope.
