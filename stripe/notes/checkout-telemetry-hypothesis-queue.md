# Checkout telemetry hypothesis queue

These are candidate questions, not conclusions. Only one is opened at a time.

## Open

### HYP-066 — Checkout telemetry data exposure

Can Stripe Checkout telemetry expose sensitive session, customer, merchant, or reusable authorization data to an unauthorized origin or cross-session observer?

### Passive observation — Amazon Pay widget telemetry

- Surface: Amazon Pay embedded widget loaded from Stripe Checkout.
- Endpoint: `POST /cs/uedata` on `apay-us.amazon.com`.
- Observed data classes: button timing/resize metrics, widget placement, sandbox flag, seller identifier, country/currency context, experiment/cohort metadata, and Amazon Pay session-state material.
- Classification: `observation`.
- Interpretation: telemetry/widget initialization only; no payment authorization, PaymentIntent confirmation, or Stripe fulfillment state was observed. Active testing would require separate authorization for Amazon Pay.

## Queued candidates

1. **Checkout URL-fragment leakage** — Does telemetry receive a Checkout URL fragment containing reusable session or authorization material, and can that material be used outside the originating browser session?
2. **Cross-session telemetry correlation** — Can one customer/session's telemetry identifiers or data be correlated with another customer's Checkout state?
3. **Telemetry origin and acceptance boundary** — Does the telemetry endpoint accept attacker-controlled cross-origin data in a way that causes unauthorized disclosure, account impact, or persistent storage?
4. **Telemetry integrity and parser handling** — Can malformed or unexpected telemetry fields alter security-relevant server-side state, logs, or fraud decisions?
5. **Third-party propagation** — Does Stripe send sensitive Checkout state to analytics, CAPTCHA, wallet, or CDN providers beyond what is necessary for the flow?

The queue is exploratory; each item requires a concrete, authorized experiment and an authoritative impact check before classification as a finding.
