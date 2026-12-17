# Academy lab: exploiting a mass-assignment vulnerability

**Objective:** Buy the Lightweight “l33t” Leather Jacket by exploiting an unintended checkout field. Classification: `expected_behavior` for this intentionally vulnerable lab.

## Workflow and evidence

1. Log in with the lab's own account, add the jacket to the basket, and attempt to place the order. Note the insufficient-credit result as the baseline.
2. In Burp HTTP history, compare the `GET` and `POST` requests for `/api/checkout`.
3. Inspect the GET response JSON. The lab's example includes a `chosen_discount` object that is absent from the POST request. This is a candidate hidden field suggested by an object returned by the API.
4. Send `POST /api/checkout` to Repeater and add `chosen_discount` with a benign numeric `percentage` value (the lab begins with 0). Observe whether the field is accepted.
5. Change the percentage to an invalid string such as `"x"`. A type-validation error indicates that the field is recognized and expected to be numeric; this is evidence of processing, not yet proof of impact.
6. In the authorized lab, set `chosen_discount.percentage` to `100` and send the request. Verify the order succeeds and the lab marks as solved.

Example structure from the Academy walkthrough:

```json
{
  "chosen_discount": { "percentage": 0 },
  "chosen_products": [
    { "product_id": "1", "quantity": 1 }
  ]
}
```

## Methodology takeaways

- Compare related request and response objects to find properties omitted from the normal client request.
- Add one candidate property at a time; use a harmless value, then an invalid type to learn whether validation processes it.
- Confirm the property changes authoritative checkout behavior and verify the complete purchase. Do not infer a finding merely because an unknown property is accepted or causes an error.
- In real assessments, test only with explicit authorization and low-impact accounts/objects. A discount or price change must be demonstrated to cause unauthorized financial impact before classifying it as a vulnerability.

**Re-run observation:** The checkout `GET /api/checkout` response contains `chosen_discount: {"percentage":0}` alongside the selected jacket, exposing a field not present in the normal checkout POST. This is the candidate mass-assignment field. Next inspect the corresponding `POST /api/checkout` and compare its JSON body before adding the candidate field.

**Re-run comparison:** The fresh `GET /api/checkout` response contains `chosen_discount.percentage: 0` and the selected product. The ordinary `POST /api/checkout` body contains `chosen_products` only; its response redirects to `INSUFFICIENT_FUNDS`. This confirms the checkout baseline and the field difference. Next add the candidate discount object to the POST while preserving the selected product body.

**Re-run probe:** Adding `chosen_discount: {"percentage":0}` caused no validation error, but the response still redirected to `INSUFFICIENT_FUNDS`. This shows the field is accepted syntactically; zero discount does not alter the purchase outcome. Next change the percentage to the invalid string `"x"` to test whether the field is parsed and type-validated.

**Probe correction:** The first invalid-type attempt used single quotes around `x`, producing invalid JSON and an `Unexpected '\''` parse error. This is a syntax failure, not evidence of field validation. Retest with valid JSON string syntax (`"percentage":"x"`) before interpreting the result.

**Re-run validation:** With valid JSON syntax, `"chosen_discount":{"percentage":"x"}` returned HTTP 400 stating that `chosen_discount.percentage` must be a number. This confirms the hidden property is recognized and type-validated. Next set the numeric percentage to `100` (without quotes) and verify the resulting checkout/order state.

**Re-run exploit response:** Setting numeric `chosen_discount.percentage` to `100` returned HTTP 201 with `Location: /cart/order-confirmation?order-confirmed=true`. Follow/open the confirmation route and verify the lab's solved state to complete end-to-end evidence.

**Completion verified:** The Academy page displayed **Solved** after the HTTP 201 order-confirmation redirect. The browser still showed a cart URL/error message for `INSUFFICIENT_FUNDS` and an empty cart, so record the authoritative lab status separately from that stale/intermediate cart UI. Classification: `expected_behavior` for the Academy lab.
