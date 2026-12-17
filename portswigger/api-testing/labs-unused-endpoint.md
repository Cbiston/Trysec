# Academy lab: finding and exploiting an unused API endpoint

**Objective:** Use an unused API capability to buy the Lightweight “l33t” Leather Jacket for zero cost. The Academy page says to use the lab's own account.

## Workflow and evidence

1. In the lab browser, open a product and capture its API price request, for example `GET /api/products/3/price`. Send it to Repeater.
2. Change the method to `OPTIONS`. The response discloses allowed methods (`GET` and `PATCH` in this lab), revealing an update capability not exposed in the ordinary UI.
3. Change the method to `PATCH`. An `Unauthorized` response indicates that updating the order/price requires authentication; it is not evidence that the method is unavailable.
4. Log in to the lab account, open the Lightweight “l33t” Leather Jacket, and capture its price request (`/api/products/1/price`). Send it to Repeater so the request has the authenticated session.
5. Change the method to `PATCH`. Use the error response to learn the required media type (`application/json`). Set the `Content-Type` accordingly and send an empty JSON object `{}`; the next error identifies the required `price` field.
6. Send `{"price":0}` as the JSON body. Reload the jacket page and verify that the displayed price is `$0.00`.
7. Add the jacket to the basket and place the order. Verify the Academy lab reports success.

## Methodology takeaways

- `OPTIONS` can reveal allowed methods and unused functionality.
- A `PATCH` response may reveal authentication and body-schema requirements in sequence; use each error to make one controlled request change.
- Repeat state-changing method tests with an authenticated, low-impact lab object. Here, the intentional price change is part of the Academy objective.
- Verify authoritative application state (displayed price), then verify the intended end-to-end impact (order completion). A successful PATCH alone is not the final proof.
- This is expected behavior in an intentionally vulnerable training lab, not evidence about a real target.

**Re-run observation:** `OPTIONS /api/products/2/price` returned HTTP 405 but included `Allow: GET, PATCH`. The `Allow` header is the useful method-discovery signal despite the 405 status. Next test `PATCH` and inspect its authentication/schema error.

**Re-run observation:** `PATCH /api/products/2/price` without an authenticated lab session returned HTTP 401 `Unauthorized`. The method is supported, but this state-changing action requires authentication. Continue by logging in and capturing the target jacket's authenticated price request (`GET /api/products/1/price`).

**Re-run observation:** Authenticated `PATCH /api/products/1/price` returned HTTP 400 with `Only 'application/json' Content-Type is supported`. The endpoint's validation disclosed the required media type. Next set `Content-Type: application/json` and send an empty JSON object `{}` to learn the required field.

**Re-run observation:** With `Content-Type: application/json` and body `{}`, the API returned HTTP 400: `'price' parameter missing in body`. This identifies the required JSON property. Next send `{"price":0}` and verify the jacket's displayed price after reloading its page.

**Re-run state verification:** `PATCH /api/products/1/price` with `Content-Type: application/json` and `{"price":0}` returned HTTP 200 JSON showing `"price":"$0.00"`. Reload the product page to verify the rendered state, then add the jacket to the basket and place the order to verify end-to-end impact.

**Completion verified:** The Academy order confirmation showed the jacket at `$0.00`, a `$0.00` total, and the lab marked **Solved** after checkout. Classification: `expected_behavior` for this training lab.
