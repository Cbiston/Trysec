# Stripe Connect authorization surface map

This is a planning map only. It was built from the local P/D/C topology and
public Stripe API documentation; no credentials, authenticated requests, or
new experiment state were used.

## Model and prioritization

- **P** — the Connect platform.
- **D** — independent connected Standard account.
- **C** — independent sibling connected Standard account.
- **P_AS_D** — P using `Stripe-Account: D`; this is delegated/platform context,
  not independent D authentication.
- “Can test now” means the authorization comparison is meaningful with the
  existing principals and known sandbox objects. It does not authorize running
  the test.
- Read candidates are preferred first. Mutation candidates require a fresh
  object, an explicit hypothesis, and authoritative post-state.

Stripe documents that `Stripe-Account` makes a request act as a connected
  account, while Account Sessions separately grant frontend access to embedded
  components. See [Connected Accounts](https://docs.stripe.com/api/connected_accounts),
  [Account Sessions](https://docs.stripe.com/api/account_sessions), and
  [Accounts](https://docs.stripe.com/api/accounts).

Existing branches already cover direct-ID namespace behavior for PaymentIntents,
Charges, BalanceTransactions, disputes/events, SetupIntents/client secrets,
payment lifecycle, application fees, and refunds. Those are treated as context
for the candidates below, not repeated as endpoint-by-endpoint work.

## TEST NOW

These are read-only or list-oriented candidates with the strongest fit to the
current P/D/C Standard-account topology. The proposed hypotheses are deliberately
single-surface and are not being created yet.

### 1. Account root retrieval — highest priority

- **Rank / scores:** A high, B high, C high, D medium, E high.
- **Endpoint:** `GET /v1/accounts/:id`
- **Object:** Account, including requirements, controller, capabilities, and
  payout/charge enablement fields.
- **Why Connect changes authorization:** the same account ID can be addressed
  by P, by P_AS_D, or by the account owner; Standard-account fields can also be
  affected by onboarding state. Stripe says some Standard/Express fields are
  only returned before an Account Link or Account Session starts onboarding.
- **Plausible principals:** P, P_AS_D, D for D, and C for C; C should not gain
  D account data.
- **Stripe-Account:** Yes for P_AS_D; the header changes request context and
  must not be treated as an independent D credential.
- **Independent connected authentication:** D can plausibly authenticate to D;
  C can plausibly authenticate to C, not D.
- **Operation:** Read.
- **Prerequisites:** Existing account IDs and valid account visibility; no new
  object required.
- **Existing relationships:** P, D, and C account IDs in `notes/topology.md`,
  plus all existing account-owned payment/dispute/event objects.
- **Invariant / single hypothesis:** “For the same connected account ID, P_AS_D
  and D may expose the same permitted account fields, while C cannot retrieve
  D’s account; any field difference must be explained by documented
  onboarding/controller rules rather than principal confusion.”
- **Topology now:** Yes, read-only.
- **Documentation:** [retrieve account](https://docs.stripe.com/api/accounts/retrieve.md).

### 2. Connected-account list versus direct retrieval

- **Rank / scores:** A high, B high, C high, D low, E high.
- **Endpoint:** `GET /v1/accounts`
- **Object:** List of connected Account objects.
- **Why Connect changes authorization:** this is a platform collection, not a
  direct object lookup. Stripe documents that the list returns accounts
  connected to the platform and is empty when the caller is not a platform.
- **Plausible principals:** P should see its connected-account collection; D
  and C should not inherit P’s collection authority; P_AS_D must be treated as
  delegated context, not assumed to retain P list semantics.
- **Stripe-Account:** Syntactically possible, but the semantic question is
  whether delegation changes or removes platform collection authority.
- **Independent connected authentication:** D/C can authenticate independently
  but should not thereby receive P’s connected-account list.
- **Operation:** Read/list.
- **Prerequisites:** Existing connected accounts; pagination comparison.
- **Existing relationships:** D and C are sibling connected accounts under P.
- **Invariant / single hypothesis:** “The connected-account collection is
  platform-scoped: P can list its connected accounts, while D, C, and a
  P_AS_D request do not receive P’s collection merely because an account ID is
  supplied.”
- **Topology now:** Yes, read-only.
- **Documentation:** [list connected accounts](https://docs.stripe.com/api/accounts/list.md).

### 3. Account capabilities collection

- **Rank / scores:** A high, B high, C high, D medium, E high.
- **Endpoint:** `GET /v1/accounts/:id/capabilities`
- **Object:** Nested Capability list and its requirements/status fields.
- **Why Connect changes authorization:** capability state belongs to a connected
  account and controls other products; list authorization may differ from
  account retrieval and from a capability-specific GET.
- **Plausible principals:** P, P_AS_D, D for D, C for C; C should not inspect
  D’s capability requirements.
- **Stripe-Account:** Yes for P_AS_D; account ID and header must be tested as
  separate context variables.
- **Independent connected authentication:** D/C can plausibly read their own
  capability state; independent access to a sibling’s state should fail.
- **Operation:** Read/list.
- **Prerequisites:** Account capability records; no mutation or capability
  request is proposed here.
- **Existing relationships:** Existing D payment capability is implicit in the
  direct-charge corpus; no capability record was promoted as evidence.
- **Invariant / single hypothesis:** “A capability collection is visible only
  in the owning account or permitted platform context; C cannot enumerate D’s
  capability requirements, and P_AS_D cannot expand beyond D.”
- **Topology now:** Yes, if the accounts expose capability records; empty/list
  behavior is still useful as an authorization observation.
- **Documentation:** [capabilities](https://docs.stripe.com/api/capabilities) and
  [list capabilities](https://docs.stripe.com/api/capabilities/list.md).

### 4. Balance root context

- **Rank / scores:** A high, B high, C high, D high, E high.
- **Endpoint:** `GET /v1/balance`
- **Object:** Account balance with available/pending source-type buckets.
- **Why Connect changes authorization:** the endpoint has no account ID; the
  authenticated principal and `Stripe-Account` context select whose financial
  balance is returned. This is a clean context test rather than a direct-ID
  namespace repetition.
- **Plausible principals:** P, P_AS_D, D, and C.
- **Stripe-Account:** Yes; this is the central context selector for P_AS_D.
- **Independent connected authentication:** D should see D’s balance and C
  should see C’s; neither should independently see the sibling’s balance.
- **Operation:** Read.
- **Prerequisites:** Test-mode balance data; no mutation.
- **Existing relationships:** Existing payment, fee, refund, and balance-
  transaction branches provide likely balance sources, but no balance response
  is being assumed as evidence.
- **Invariant / single hypothesis:** “`GET /v1/balance` returns the balance
  belonging to the authenticated/context-selected account: P_AS_D and D agree
  for D, while C cannot obtain D’s balance and P does not silently become D.”
- **Topology now:** Yes, read-only.
- **Documentation:** [Balance](https://docs.stripe.com/api/balance).

### 5. BalanceTransaction collection/list semantics

- **Rank / scores:** A high, B high, C high, D high, E medium.
- **Endpoint:** `GET /v1/balance_transactions`
- **Object:** BalanceTransaction list, optionally filtered by source/type.
- **Why Connect changes authorization:** list authorization can differ from
  direct BalanceTransaction retrieval already tested; the collection may expose
  a broader or narrower account ledger.
- **Plausible principals:** P, P_AS_D, D, C.
- **Stripe-Account:** Yes for delegated account context.
- **Independent connected authentication:** D/C should list only their own
  account ledger; C should not enumerate D’s ledger.
- **Operation:** Read/list.
- **Prerequisites:** Existing ledger activity and pagination; no mutation.
- **Existing relationships:** Existing charges, refunds, disputes, fees, and
  post-payment BalanceTransactions.
- **Invariant / single hypothesis:** “The BalanceTransaction collection is
  account-scoped consistently with the owning balance: P_AS_D and D can list
  D’s ledger, while C cannot list D ledger entries through collection filters.”
- **Topology now:** Yes, read-only, with care not to repeat direct-ID tests.
- **Documentation:** [BalanceTransactions](https://docs.stripe.com/api/balance_transactions).

### 6. Payout collection context

- **Rank / scores:** A high, B high, C high, D high, E high.
- **Endpoint:** `GET /v1/payouts`
- **Object:** Payout list, including destination, status, and linked balance
  transaction.
- **Why Connect changes authorization:** payouts are financial state transitions
  from a selected account balance; a no-ID list endpoint is especially sensitive
  to principal/context selection.
- **Plausible principals:** P, P_AS_D, D, C.
- **Stripe-Account:** Yes for selecting D’s payout context.
- **Independent connected authentication:** D can plausibly list D payouts; C
  should list only C payouts; client/session access is not API-key equivalence.
- **Operation:** Read/list.
- **Prerequisites:** At least one payout or an explicit empty-list control; payout
  capability/schedule may affect availability.
- **Existing relationships:** Existing balance and ledger activity; no payout ID
  is currently established in the local object inventory.
- **Invariant / single hypothesis:** “Payout collection results follow the
  selected account’s balance context, and C cannot list D payouts even when P
  can act as D with `Stripe-Account`.”
- **Topology now:** Yes as a read-only empty/list control; a populated payout
  comparison requires setup if none exists.
- **Documentation:** [Payouts](https://docs.stripe.com/api/payouts).

## REQUIRES SETUP

These are high-value but require onboarding state, new objects, capabilities,
client-side flows, or financial fixtures not established in the current sandbox.
They should be planned only after a human selects the required setup and safety
boundaries.

### Account Sessions and embedded Connect

- **Endpoint:** `POST /v1/account_sessions`
- **Object:** Single-use AccountSession with a frontend `client_secret` and
  enabled components such as account management, balances, payments, and
  payouts.
- **Authorization surface:** P creates a capability-scoped frontend token for
  D; the token is intended for D’s frontend access and is not D API-key auth.
  Test component allowlists, expiry/single-use behavior, and C/D audience
  separation.
- **Plausible principals / header:** P creates it for D; D’s user consumes the
  client secret; C must not use it. `Stripe-Account` is not a substitute for
  the required `account` parameter in the platform-created session.
- **Operation:** Mutation/token issuance.
- **Prerequisites:** Embedded Connect integration, selected components, browser
  or SDK harness, and strict client-secret handling. Stripe says sessions expire
  quickly and cannot be reused.
- **Single hypothesis:** “An AccountSession created for D grants only the
  enabled component capabilities for D and cannot be replayed or used to access
  C or P.”
- **Documentation:** [Account Session](https://docs.stripe.com/api/account_sessions)
  and [supported embedded components](https://docs.stripe.com/connect/supported-embedded-components).

### Account Links and onboarding state

- **Endpoint:** `POST /v1/account_links`
- **Object:** Single-use onboarding/update URL.
- **Authorization surface:** P chooses the connected account and link type; the
  resulting browser flow can change which account fields are editable or
  visible. For Standard accounts, dashboard access and controller requirements
  constrain applicability.
- **Plausible principals / header:** P creates; D consumes for D; C must not
  receive or reuse D’s link. `Stripe-Account` should not be assumed to make C
  an authorized creator.
- **Operation:** Mutation/tokenized browser access.
- **Prerequisites:** Appropriate account controller/requirement collection,
  valid refresh/return URLs, and an isolated browser flow. Account Links are
  not ordinary API credentials.
- **Single hypothesis:** “An Account Link created for D is single-use and
  account-bound: it cannot be used to enter or update C, and its permitted
  fields match the documented D onboarding mode.”
- **Documentation:** [Account Links](https://docs.stripe.com/api/account_links)
  and [create an account link](https://docs.stripe.com/api/account_links/create.md).

### External bank accounts / external accounts

- **Endpoints:** `GET /v1/accounts/:id/external_accounts` and
  `GET /v1/accounts/:id/external_accounts/:id`; mutations are
  `POST /v1/accounts/:id/external_accounts/:id` and
  `DELETE /v1/accounts/:id/external_accounts/:id`.
- **Object:** Bank account or external account attached to a connected account.
- **Authorization surface:** This is a nested, high-impact financial resource;
  account ID, API principal, onboarding/controller mode, and default-account
  behavior interact.
- **Plausible principals / header:** P/P_AS_D for D under permitted platform
  access; D for its own account; C only for C. `Stripe-Account` applies to
  delegated context.
- **Operation:** Read first; mutation only with a fresh test-mode external
  account and explicit post-state.
- **Prerequisites:** Bank-account fixture or Financial Connections collection,
  account eligibility, and safe deletion/update controls. Standard-account
  restrictions make this unsuitable for an immediate mutation test.
- **Single hypothesis:** “A connected account’s external-account collection and
  default selection are isolated to that account; C cannot read, update, delete,
  or make D’s external account default.”
- **Documentation:** [External bank accounts](https://docs.stripe.com/api/external_accounts)
  and [payout bank-account guidance](https://docs.stripe.com/connect/payouts-bank-accounts).

### Persons and identity-sensitive nested resources

- **Endpoints:** `GET /v1/accounts/:id/persons`,
  `GET /v1/accounts/:id/persons/:id`, then narrowly scoped update tests only
  after authorization is established.
- **Object:** Person associated with a connected account.
- **Authorization surface:** P access is explicitly a subset for accounts with
  `controller.requirement_collection=stripe` after Account Link/Session
  onboarding; this is both nested authorization and sensitive-data exposure.
- **Plausible principals / header:** P/P_AS_D for permitted D data, D for D’s
  own person, C for C only. `Stripe-Account` applies to platform context.
- **Operation:** Read first; mutation is high impact.
- **Prerequisites:** Person record, onboarding/account-controller state, and
  identity-verification fixtures. Do not use real identity data.
- **Single hypothesis:** “P’s permitted Person view for D is no broader than the
  documented subset, D can access its own permitted person data, and C cannot
  list or retrieve D persons.”
- **Documentation:** [Persons](https://docs.stripe.com/api/persons), especially
  the documented Standard/Express access limitation.

### Transfers and transfer-linked objects

- **Endpoints:** `GET /v1/transfers`, `GET /v1/transfers/:id`; later,
  transfer-reversal endpoints if the API version/object model exposes them.
- **Object:** Transfer from P to a connected account, with source charge,
  destination payment, transfer group, and balance effects.
- **Authorization surface:** Transfers cross account boundaries and link a
  platform ledger object to destination-account effects; list and direct retrieval
  may differ from PaymentIntent/Charge visibility.
- **Plausible principals / header:** P creates/owns platform transfer records;
  D may see destination-side effects; C must not see D transfer details.
  `Stripe-Account` applies where the API supports connected-account context but
  must not be assumed to confer P ownership.
- **Operation:** Read first; creation/reversal is a financial mutation.
- **Prerequisites:** Fresh transfer, sufficient test balance, destination
  capability, and authoritative post-state across P and D.
- **Single hypothesis:** “A transfer’s platform record, destination-side
  payment, and reversal visibility are restricted to the owning platform and
  intended destination context; C cannot enumerate D-linked transfers.”
- **Documentation:** [Transfers](https://docs.stripe.com/api/transfers) and
  [separate charges and transfers](https://docs.stripe.com/connect/separate-charges-and-transfers).

### Checkout Connect cross-product flow

- **Endpoints:** `POST /v1/checkout/sessions`, then
  `GET /v1/checkout/sessions/:id` and
  `GET /v1/checkout/sessions/:id/line_items`.
- **Object:** Checkout Session linked to Customer, PaymentIntent or
  Subscription, with `on_behalf_of`, `transfer_data`, and application-fee
  semantics.
- **Authorization surface:** One session can create or reference objects in
  different Connect contexts; nested line-item retrieval and post-completion
  object access can diverge from direct PaymentIntent tests.
- **Plausible principals / header:** P creates platform or destination flows;
  P_AS_D can create/read a D-context flow; D may read its own connected-context
  session; C must not read D’s session. `Stripe-Account` applies according to
  the selected charge model.
- **Operation:** Mutation followed by read.
- **Prerequisites:** Fresh Customer/Price or inline price data, redirect
  harness, payment method fixture, and an explicit decision about test-mode
  payment completion.
- **Single hypothesis:** “A Checkout Session’s session, line-item, and linked
  PaymentIntent/Subscription visibility stays within the account context chosen
  at creation; C cannot retrieve D’s session or nested line items.”
- **Documentation:** [Checkout Sessions](https://docs.stripe.com/api/checkout/sessions)
  and [separate charges and transfers](https://docs.stripe.com/connect/separate-charges-and-transfers).

### Billing subscriptions with Connect

- **Endpoints:** `GET /v1/subscriptions`,
  `GET /v1/subscriptions/search`, and
  `GET /v1/subscriptions/:id`; mutation only after read visibility.
- **Object:** Subscription with Customer, invoices, PaymentIntents, prices,
  application-fee/transfer context, and lifecycle state.
- **Authorization surface:** Billing creates a graph of child objects and
  search/list APIs; account context can affect both the subscription and its
  generated invoices/payment objects.
- **Plausible principals / header:** P, P_AS_D, and D for a D-owned billing
  graph; C must not search or retrieve D subscriptions. `Stripe-Account` applies
  to connected-account billing context.
- **Operation:** Read/list/search first; lifecycle mutation later.
- **Prerequisites:** Product/Price and Customer fixtures plus a fresh
  subscription; do not reuse existing PaymentIntent-only branches.
- **Single hypothesis:** “Subscription list/search and direct retrieval return
  only the billing graph for the selected principal/account context, including
  generated invoice and PaymentIntent references.”
- **Documentation:** [Subscriptions](https://docs.stripe.com/api/subscriptions).

### Financial Connections account/session graph

- **Endpoints:** `POST /v1/financial_connections/sessions`,
  `GET /v1/financial_connections/sessions/:id`, and
  `GET /v1/financial_connections/accounts/:id`.
- **Object:** Session and linked financial account with balances,
  transactions, ownership, and payment-method permissions.
- **Authorization surface:** A client secret launches a user authorization flow;
  the resulting account is linked to an account holder and permission set, not
  merely to the API principal.
- **Plausible principals / header:** P creates for a permitted account holder;
  D/C should only see their own authorized financial-connection graph. The
  `Stripe-Account` question depends on whether the account holder is a connected
  account or a customer and must be documented before testing.
- **Operation:** Session/token issuance and read.
- **Prerequisites:** Supported country/bank, customer or account-holder fixture,
  browser consent flow, and permissions such as balances/transactions.
- **Single hypothesis:** “Financial Connections client-secret and linked-account
  access are bound to the intended account holder and granted permissions; a
  sibling principal cannot retrieve another principal’s linked financial data.”
- **Documentation:** [Financial Connections Sessions](https://docs.stripe.com/api/financial_connections/sessions)
  and [Financial Connections accounts](https://docs.stripe.com/api/financial_connections/accounts).

## LOW PRIORITY / REDUNDANT

- **Account Link mutation for the current Standard accounts:** valuable in a
  real onboarding integration, but the public docs constrain account-link modes
  by controller/requirement collection and the current topology does not include
  a disposable onboarding browser harness. Keep it below Account Sessions and
  read-only account/person checks.
- **Login Links:** the documented endpoint is for Express Dashboard access, not
  the current D/C Standard-account topology; exclude until an Express principal
  is deliberately added.
- **Direct PaymentIntent, Charge, Dispute, Event, and BalanceTransaction GET
  namespace repeats:** already covered by existing branches, including an existing event-namespace branch’s
  event-family matrix. Only revisit if a new product creates a distinct nested
  or token-mediated relationship.
- **SetupIntent/client-secret direct-ID permutations:** already covered by the
  existing SetupIntent/client-secret branch. Prefer Account Session,
  Financial Connections, Checkout, or Billing tokens where the token is issued
  for a different Connect principal.
- **Application-fee and refund_application_fee direct operations:** already
  covered by the financial-authority branches. A new test should require a new
  relationship, such as a Checkout/Billing-generated fee graph, not another
  direct fee/refund ID.
- **Issuing, Treasury, Terminal, Tax, Identity, and other product-specific
  surfaces:** defer unless the account has the product capability and a fresh
  supported fixture. They otherwise add API breadth without a currently
  testable P/D/C authorization boundary.
- **Accounts v2 migration surfaces:** monitor separately; do not mix v1
  `Stripe-Account` conclusions with Accounts v2 semantics until the API version,
  account model, and sandbox support are explicitly selected.

## Suggested order after human review

1. Account root retrieval and connected-account list.
2. Account capabilities and balance/balance-transaction collections.
3. Payout list context.
4. Account Session component/token boundaries.
5. Persons and external-account read visibility after setup confirmation.
6. Transfers, then Checkout/Billing cross-product graphs.
7. Financial Connections only after country, account-holder, and browser-flow
   prerequisites are documented.

No hypotheses were created by this map, and no candidate is a finding or
anomaly.
