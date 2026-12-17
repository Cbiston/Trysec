# Payment Link creation request: parameter inventory

## Capture context

- Method and path: `POST /v1/payment_links`
- Host: `dashboard.stripe.com`
- Operation label: `DirectCreatePaymentLinkMutation`
- Mode: `Stripe-Livemode: false` (test mode)
- Account context: `Stripe-Account` selected the test account. This is delegated Dashboard context, not independent authentication as that account.
- Content type: `application/x-www-form-urlencoded`
- The captured request included browser/session credentials. They are intentionally omitted here; this note records parameter names and relevant test context only.
- API version: `2025-06-30.basil`
- Operation metadata: service `manage-srv`, project `payment_links`, operation `DirectCreatePaymentLinkMutation`.
- The response was `HTTP/2 200 OK`, with `Stripe-Should-Retry: false`, request ID `req_oeYG0rsbOqAXvK`, and an idempotency key present. Credential and cookie values are omitted.
- The response confirms creation and returns `id=plink_1UZNskHtfw3izPe44gogNf9H`, `object=payment_link`, and `created=1794112746` (Unix timestamp). An authoritative follow-up retrieval was not included, so persisted configuration is not yet independently verified.
- A second controlled request repeated the query-array parameter, adding `include_only[]=active` while retaining `include_only[]=id,created,object`; the form body was unchanged. It returned `HTTP/2 200 OK`, request ID `req_h12RvifeCrp0kS`, and a newly created Payment Link `plink_1UZQNtHtfw3izPe4gVgYMrfI` with response fields `id`, `object`, `active=true`, and `created=1794122365`. No authoritative retrieval was included for this object either.

## Query parameters

| Parameter | Captured value | Initial interpretation |
|---|---|---|
| `include_only[]` | First request: `id,created,object`; second request also repeated it with `active` | Requests response fields. In the second capture, the repeated array parameter added `active` to the returned fields. |

## Form-body parameters

| Parameter | Captured value | Initial interpretation |
|---|---|---|
| `after_completion[type]` | `hosted_confirmation` | Post-payment completion behavior. |
| `allow_promotion_codes` | `false` | Promotion codes disabled. |
| `automatic_tax[enabled]` | `true` | Automatic tax enabled. |
| `billing_address_collection` | `auto` | Address collection mode. |
| `consent_collection[terms_of_service]` | `none` | Terms-of-service consent collection setting. |
| `customer_creation` | empty | Empty form value; effective default/meaning needs response or documentation confirmation. |
| `invoice_creation[enabled]` | `false` | Invoice creation disabled. |
| `line_items[0][price]` | `price_1UV9iOHtfw3izPe4BWFsB9Dt` | First line item references this test Price ID. |
| `line_items[0][quantity]` | `1` | First line item quantity. |
| `managed_payments[enabled]` | `false` | Managed payments disabled. |
| `payment_method_types` | empty | Empty form value; effective default/meaning needs response or documentation confirmation. |
| `phone_number_collection[enabled]` | `false` | Phone collection disabled. |
| `restrictions[completed_sessions][limit]` | `1` | Limits completed checkout sessions to one. |
| `subscription_data` | empty | Empty form value; effective default/meaning needs response or documentation confirmation. |
| `tax_id_collection[enabled]` | `false` | Tax ID collection disabled. |
| `transfer_data` | empty | Empty form value; effective default/meaning needs response or documentation confirmation. |

## Functional grouping of captured body fields

- **Line item:** `line_items[0][price]`, `line_items[0][quantity]` — selected Price and quantity.
- **Checkout completion:** `after_completion[type]` — hosted confirmation behavior.
- **Payment limit:** `restrictions[completed_sessions][limit]` — one completed session maximum.
- **Tax and billing collection:** `automatic_tax[enabled]`, `billing_address_collection`, `tax_id_collection[enabled]`.
- **Customer and payment options:** `customer_creation`, `payment_method_types`, `phone_number_collection[enabled]`, `allow_promotion_codes`, `consent_collection[terms_of_service]`.
- **Invoice and subscription configuration:** `invoice_creation[enabled]`, `subscription_data`.
- **Transfer configuration:** `transfer_data`.
- **Managed payments:** `managed_payments[enabled]`.

The empty values were transmitted as empty form fields, so they are not equivalent to parameters omitted from the request. Their effective behavior is not established by this response projection.

## Parameter-discovery notes

- The request uses bracket notation for nested form fields and an indexed `line_items` array.
- The `include_only[]` query parameter is a separate query-string surface from the form body.
- The response projection includes only `id`, `created`, and `object`; it does not confirm the saved values of the submitted configuration fields.
- The response’s `HTTP/2 200 OK` and returned object ID establish that a Payment Link was created, not that every submitted option was interpreted as expected.
- Repeating `include_only[]` with `active` produced an additive response projection: the second response contained `id`, `object`, `active`, and `created`. This is an observed parameter-parsing/response-shaping behavior for these requests.
- Both captures created distinct Payment Link objects. The second request therefore tested a persistent create operation as well as the selector; no checkout was performed.
- This is a creation mutation. Any parameter-variation experiment must have one specific hypothesis and account for creating another persistent test Payment Link.
- This inventory is a baseline observation, not evidence of a vulnerability. Determine accepted semantics from the response and an authoritative read-back before interpreting any parameter behavior.

## Relationship to the Stripe hypothesis graph

- **HYP-061 — Payment Link payment-limit enforcement** is the closest existing hypothesis because this request sets `restrictions[completed_sessions][limit]=1`. It remains the parent question; this capture alone does not test enforcement.
- **HYP-070 — Payment Link URL parameter handling** concerns `client_reference_id` on the hosted Checkout URL. It is a separate surface and should not be used to classify this Dashboard create request.
- A conflicting duplicate-value comparison for `restrictions[completed_sessions][limit]` could be considered under HYP-061 as a parser/enforcement question, but it is **not by itself evidence of server-side parameter pollution**.
- The repeated `include_only[]` comparison is likewise a parameter-parsing observation. The returned field set matches the requested selectors; no unexpected data, unauthorized access, or security impact was demonstrated.
- Server-side parameter pollution requires evidence that user-controlled input is embedded in a downstream request to an internal API without adequate encoding. The captured `DirectCreatePaymentLinkMutation` request identifies a Dashboard handler, but does not establish such a downstream request or parameter flow.
- Do not register an SSPP hypothesis for this endpoint until a concrete user-input-to-downstream-parameter path is identified. Any later parser comparison must still use one controlled test-mode object and authoritative read-back.

## Read-back captures for the repeated-selector Payment Link

The following are read-only Dashboard requests in the same test-account context. They retrieve the Payment Link created by the second POST (`plink_1UZQNtHtfw3izPe4gVgYMrfI`).

### Line-item collection

- Request: `GET /v1/payment_links/{id}/line_items`
- Query parameter families: repeated `expand[]` selectors for `data.price.product.tax_code`, `data.price.currency_options_list`, and `data.price.tiers`; repeated `include_only[]` selectors for the requested line-item/Price/Product fields; `limit=10`.
- Result: `200 OK`, one line item, `has_more=false`.
- Verified values: quantity 1; Price `price_1UV9iOHtfw3izPe4BWFsB9Dt`; Product `prod_VWC6S8xOsNR9KL`, named `Bug Bounty Product`; currency USD; unit amount 100 minor units ($1.00); one-time Price.
- Request ID: `req_MxSrtSPqTni2Nc`.

### Payment Link retrieval

- Request: `GET /v1/payment_links/{id}`
- Query parameter families: repeated `expand[]` selectors for nested related objects, plus repeated `include_only[]` selectors for Payment Link, line-item, customer, transfer, tax, and related fields.
- Result: `200 OK`; the response includes the requested expanded Payment Link representation.
- Verified values: `active=true`; `created_via=dashboard`; currency USD; computed total 100 minor units; automatic tax enabled; one line item at quantity 1; completed-session restriction `limit=1`, `count=0`; test mode.
- Request ID: `req_dqgPNE84DuholR`.

These read-backs confirm the saved configuration of the second created link and agree with the captured create body. They do not verify the first Payment Link (`plink_1UZNskHtfw3izPe44gogNf9H`), whose state remains unread. The observed `expand[]`/`include_only[]` arrays shape the returned representation; these requests do not test duplicate-parameter pollution or demonstrate a downstream internal request. No checkout was performed.

## Read-only `include_only[]` comparison

Two `GET /v1/payment_links/{id}` requests were sent for the same test-mode Payment Link with the same account context and no `expand[]` parameters. The only changed input was the `include_only[]` selector:

| Request | Query selector | Response fields |
|---|---|---|
| Baseline | `include_only[]=id` | `id` |
| Variant | `include_only[]=id&include_only[]=active` | `id`, `active=true` |

- Baseline request ID: `req_AYm4ipbJWZQXlJ`.
- Variant request ID: `req_tEoxpsOiiMdzSl`.
- Both responses were `200 OK` and referred to the same Payment Link ID.
- Classification: `observation` — repeated selector values are additive for the returned field projection in this tested endpoint/context.
- This read-only comparison created or changed no object state. It establishes parameter parsing/response projection only; it does not show that the parameter is embedded into a downstream internal request, expose unauthorized data, or otherwise demonstrate SSPP impact.

## Encoded-separator probe

- Request: read-only `GET /v1/payment_links/{id}` with one `include_only[]` value containing an encoded `&` and a double-encoded second `include_only[]` key/value.
- Result: `400 Bad Request`, `property_does_not_exist`; request ID `req_8x7D1oBXrnTbWe`.
- The validator reported the decoded value `id&include_only%5B%5D=active` as one nonexistent property. The attempted embedded selector was not treated as a second selector in this request.
- Classification: `expected_behavior` for this specific encoding variant / `observation` of validation behavior. No object was created or changed.
- This is negative evidence against this one injection form, not proof that all encodings or request paths are safe. It provides no evidence of a downstream internal request or SSPP impact.
- A second read-only variant with the inner brackets singly encoded was also rejected as one nonexistent property: `id&include_only[]=active`. Response: `400 Bad Request`, `property_does_not_exist`; request ID `req_oP0wlZNhvTe6d4`. No object state changed.
- The single-encoding comparison is tracked as **HYP-071 / EXP-111**, closed as `expected_behavior` at medium confidence for the named endpoint, account context, and encoding only. It does not close broader SSPP research.

## Custom confirmation message baseline

- A fresh test-mode Payment Link was created with the Dashboard's `After payment` → `Show confirmation page` → `Replace default with custom message` option enabled and the plain-text value `Sandbox confirmation message`.
- The create request was `POST /v1/payment_links` (`DirectCreatePaymentLinkMutation`), form-urlencoded, in the selected test account context. The request body included `after_completion[type]=hosted_confirmation` and `after_completion[hosted_confirmation][custom_message]=Sandbox confirmation message`.
- The response was `200 OK`, request ID `req_HuLvaJevZay2t5`, and created Payment Link `plink_1UZW71Htfw3izPe4WGsVEiTe`. The response projection returned only `id`, `object`, and `created`.
- An authoritative Dashboard `GET /v1/payment_links/{id}` read-back returned `after_completion.hosted_confirmation.custom_message` exactly as `Sandbox confirmation message`, with `after_completion.type=hosted_confirmation`. Read-back request ID: `req_eJ9AGoX57NVsee`.
- Classification: `observation` — the merchant-editable string is accepted by the create endpoint and persists in the corresponding Payment Link field in this test account.
- This identifies a user-controlled source and verifies persistence. The browser-to-Dashboard request is still form-urlencoded; the capture does not reveal whether the value is later embedded into an internal JSON/XML request, the downstream serialization boundary, or any downstream parsed structure. No structured-data injection has been tested and no SSPP claim is supported by this baseline.
- The request also had `automatic_tax[enabled]=false`; the earlier baseline used `true`. Treat the two creates as separate configurations. No checkout was performed.

## Structured-data probe: custom confirmation message

- Tracked as **HYP-073 / EXP-112**. The control was the fresh baseline link `plink_1UZW71Htfw3izPe4WGsVEiTe`, whose persisted message was `Sandbox confirmation message`.
- A new test-mode Payment Link was created by changing only `after_completion[hosted_confirmation][custom_message]` to the form-decoded value `baseline","custom_message":"INJECTED`. The URL-encoded body value was `baseline%22%2C%22custom_message%22%3A%22INJECTED`.
- The response was `200 OK`, request ID `req_FkWdo3QIIFznys`, and returned new Payment Link ID `plink_1UZXj9Htfw3izPe4fki20YQJ`. The `include_only[]` projection returned only `id`, `object`, and `created`; therefore the create response does not reveal the stored custom message or any parsed structure.
- The authoritative read-only GET returned the full literal value `baseline","custom_message":"INJECTED` under `after_completion.hosted_confirmation.custom_message`; request ID `req_MhDqYsntV9KppE`. The response did not show only `INJECTED` or a duplicate property taking effect.
- Classification: `expected_behavior` for this one controlled probe. The string round-trip is consistent with the value being treated as a string, but it does not reveal whether an internal JSON request exists or prove broad SSPP safety. No checkout was performed.

## Direct REST path handling: encoded dot-segment

- Tracked as **HYP-074 / EXP-113**. A read-only GET targeted the user's own test-mode Payment Link, with `%2e%2e` inserted at the resource-path boundary: `/v1/payment_links/%2e%2e/payment_links/{id}` and `include_only[]=id`.
- Response: `HTTP/2 400 Bad Request`, `Server: nginx`, `Content-Type: text/html`, generic nginx error page, and no Stripe `Request-Id`.
- Interpretation: consistent with rejection at an edge layer before the Payment Link API handler. Classification: bounded `expected_behavior` for this one path variant, low confidence. No object was changed.
- This is direct HTTP path handling, not evidence of SSPP: no server-side code path embedding user-controlled input into a second request was identified. No alternate encodings or traversal variants were tested.

## Additional normal-create control for `active`

- A later Dashboard `POST /v1/payment_links` used the ordinary form body and did not include an `active` parameter. It created test-mode link `plink_1UZZHBHtfw3izPe4qhj17H9f`; create response request ID `req_60WCwIKsu69laq`.
- Authoritative read-back returned `active=true`; request ID `req_3RMv5f0Pw5z0zd`. The line-items read-back confirmed the expected $1.00 test product at quantity 1; request ID `req_FuDnH66gyHtWaF`.
- This is a normal-create control only. It does not test HYP-075 because `active=false` was absent from the POST body. No checkout was performed.

## `active=false` create-field probe

- Tracked as **HYP-075 / EXP-114**. A duplicate of the normal test-mode create request added only `active=false` to the form body; all other submitted fields and the response projection were retained.
- Stripe rejected the request with `invalid_request_error`, `message_code=unknown_parameter`, `param=active`, and message `Received unknown parameter: active`. Response request ID visible in the error details: `req_1bX1pn0ATQJMLC`.
- No Payment Link was created, so no post-state read-back applies. Classification: `expected_behavior` for `active` on `DirectCreatePaymentLinkMutation`. This does not establish behavior on Payment Link update endpoints or broader mass-assignment safety.

## Payment Link edit-flow baseline: visible promotion-code setting

- Tracked as **HYP-076 / EXP-115** on clean test-mode Payment Link `plink_1UZZHBHtfw3izPe4qhj17H9f`.
- The user changed the Dashboard-visible `allow_promotion_codes` setting from `false` to `true`. `POST /v1/payment_links/{id}` with operation `DirectUpdatePaymentLinkMutation` returned `200 OK`; request ID `req_a5xhq5PTdYsu6c`.
- The form body included the changed `allow_promotion_codes=true` and multiple unchanged/empty properties, including after-completion type, application fee fields, automatic tax, billing address collection, consent collection, custom fields, customer creation, invoice creation, line items, name collection, on-behalf-of, payment-intent setup usage, phone collection, restrictions, shipping, submit type, subscription, tax ID collection, and transfer data. This is a broad normal UI serialization for the tested edit; it is not evidence that arbitrary properties are mass-assigned.
- The authoritative read-only GET returned `allow_promotion_codes=true`; request ID `req_Ht96SS3s4gNplf`. Classification: `observation`. No checkout was performed.
