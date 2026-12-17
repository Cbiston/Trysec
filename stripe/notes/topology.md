# Example research topology

- P is the Connect platform: `acct_example_platform`.
- C is an independent connected sibling/control: `acct_example_connected_c`.
- D is an independent connected merchant/research principal:
  `acct_example_connected_d`.
- U is an independent Connect platform/control unrelated to P, C, and D:
  `acct_example_unrelated_u`. Dashboard verification on 2026-10-19 confirmed
  two enabled connected test fixtures under U: `acct_1ULyt2PXScbJvT7o` and
  `acct_1ULyt2PXScfme15k`.

These are placeholders for local configuration. Set the corresponding
`STRIPE_*_ACCOUNT_ID` environment variables or edit a private ignored
configuration when conducting authorized sandbox research.

`P + Stripe-Account:D` means P acting on behalf of D. It is not independent
authentication as D. C and D remain clean independent principals. U authenticates only with its
independent secret; its own connected-account collection is a separate
authorized topology and must not be conflated with P's collection. `P + Stripe-Account:U`, if
tested, is a delegated/retargeted-context experiment and must not be recorded
as independent U authentication; the recorder does not define `P_AS_U`.

The recorder's optional `--stripe-account-target` field preserves the
authenticating principal, requested target, and resolved `Stripe-Account`
header separately. Constructing that header records an attempted context only;
it does not establish authorization for the target.
