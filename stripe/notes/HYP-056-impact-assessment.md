# HYP-056 — Impact assessment

Assessment date: 2026-11-05

## Evidence established

- EXP-101 and EXP-102 show that JavaScript at a controlled unrelated HTTPS origin, with browser credentials omitted, can read the Checkout session initialization response for the supplied C and D test sessions after declined test attempts.
- Both responses matched their respective test accounts and contained an attached `requires_payment_method` PaymentIntent plus a `client_secret`.
- No session belonging to an uncontrolled principal was accessed. No secret was used. No unauthorized payment, data access, or other impact was demonstrated.

## Documented capability and intended checkout access

Stripe's [PaymentIntent object reference](https://docs.stripe.com/api/payment_intents/object) says the client secret can be used to complete a payment from a frontend, and should not be exposed to anyone other than the customer. Stripe also describes hosted Checkout as a Stripe-hosted payment page to which the merchant redirects the customer in its [Checkout overview](https://docs.stripe.com/payments/checkout). Stripe's [API key guide](https://docs.stripe.com/keys) says publishable keys are safe to expose in client-side applications and cannot perform sensitive account operations by themselves.

## Impact analysis

The cross-origin read defeats the browser same-origin boundary for the exact session URL: an unrelated origin can programmatically obtain structured session data and the PaymentIntent client secret without cookies. The secret is capable of client-side payment completion, so it is security-sensitive.

However, the tested input was the full public Checkout session URL/identifier. A person who already has that URL can open the hosted Checkout page, which is intentionally designed to let the buyer view and complete the payment. The present evidence does not show that the cross-origin JSON read provides a capability or customer data unavailable to an ordinary holder of that same URL. Nor does it show how an attacker obtains another customer's session URL or that the secret enables an action beyond the Checkout flow.

## Assessment

Keep this as a replicated `anomaly`; do not mark it a confirmed finding yet. The behavior is technically meaningful because it exposes a payment-capable client secret across origins, but the reportability and severity hinge on whether the origin bypass creates material impact beyond bearer access to the hosted Checkout URL. The current C/D replications establish reproducibility, not unauthorized impact.

The field-only comparison has now been completed. Any proposed payment-state mutation would require its own narrow hypothesis and authorization; do not use either captured client secret.

## Field-only comparison (EXP-103)

One additional read-only fetch inventoried JSON paths and value types only (577 entries; no values captured). Representative fields included `payment_intent.client_secret`, failed-card summary, account/configuration identifiers, experiment assignment names, `rqdata`, `site_key`, and `token_notification_url`. The supplied Checkout screenshot shows the buyer-facing product/price, contact, card, name, and country fields. Some response fields are not visible as form labels, but the response is consumed by Stripe's hosted Checkout frontend for the same public session. This still does not show a capability beyond ordinary access by a holder of that Checkout URL or establish unauthorized impact. Keep the result an observation/anomaly and HYP-056 inconclusive.

## Referer leak check (EXP-104)

Burp MCP searched existing Proxy HTTP history for requests whose Referer began with `https://buy.stripe.com/`. Of 94 matches, every Referer was origin-only; none included a Checkout path or session ID. All matching destinations were Stripe subdomains. This does not support a Referer-based URL disclosure in the captured history; other URL disclosure channels remain untested.

## Disposition

The user chose to stop this branch. HYP-056-A-A-A is closed at the user's direction without a finding. This disposition records a research stop; it does not establish that the behavior is definitively expected or safe.
