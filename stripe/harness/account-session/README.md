# AccountSession balances observation harness

This is a minimal local harness for a balances-only Connect embedded-component
observation. It observes the Connect embedded `balances` component for the
connected account configured as principal D in `config/principals.json`. The Python server
creates a fresh AccountSession only when the browser calls `POST
/account-session`; it stores the complete server-side response under the local
harness evidence directory and returns only `client_secret` to the browser.
No payments, payout, onboarding, external-account, dispute, or other mutation
component is mounted or invoked. The balances component is loaded
observationally only; this harness does not create, capture, refund, or cancel
payments.

## Architecture

- `server.py` serves the static page, loads credentials through `bin/credentials.py`,
  and POSTs the configured D `account` plus
  `components[balances][enabled]=true` to Stripe. Set
  `STRIPE_CONNECTED_ACCOUNT_ID` to override the example account locally.
- `src/app.js` uses the official `@stripe/connect-js` package's
  `loadConnectAndInitialize` and documented `fetchClientSecret` callback, then
  creates only `stripeConnectInstance.create("balances")`.
- `public/` is served directly by the local Python server. There is no service
  worker, proxy, request interceptor, or request rewriting.

The platform secret is loaded and used only by `server.py`; it is never placed
in browser JavaScript, HTML, query parameters, browser logs, or frontend
environment variables. The browser receives only the publishable key from
`/config` and the AccountSession client secret from `/account-session`.

## Install and run

From this directory:

```sh
npm install
npm run build
python3 server.py
```

Open <http://127.0.0.1:8787/>. The server may be given another local port,
for example `python3 server.py 8788`.

## What to inspect

In browser DevTools, inspect Network for:

- `GET /config` (publishable key only)
- `POST /account-session` (the browser response contains only `client_secret`)
- Connect.js requests and the balances component's requests

The server-side raw AccountSession response is preserved locally in
`evidence/account-sessions/` when the endpoint is used. Do not commit that
directory; it can contain client secrets under the local no-redaction research
policy.

Reference: [Connect embedded components](https://docs.stripe.com/connect/get-started-connect-embedded-components), [balances component](https://docs.stripe.com/connect/supported-embedded-components/balances), [Account Sessions API](https://docs.stripe.com/api/account_sessions), and the official [`@stripe/connect-js` package](https://github.com/stripe/connect-js).

## EXP-037 lifecycle/frozen-secret mode

The default mode creates a fresh AccountSession whenever the browser requests
`POST /account-session`. That behavior is unchanged.

For the observational credential-lifecycle run, enable the opt-in in-memory
mode when starting the server:

```sh
ACCOUNT_SESSION_LIFECYCLE_MODE=1 python3 server.py
```

In this mode, the first `/account-session` request creates one AccountSession
and preserves its client secret only in process memory. Later requests return
the same cached value without creating another AccountSession. The local
`GET /diagnostics` endpoint reports request count, actual AccountSession
creation count, cache-return count, and whether lifecycle mode is enabled. It
never returns a client secret or platform secret. Non-secret lifecycle events
are appended to the local evidence directory.

Restarting the server resets the in-memory cache and therefore starts a new
run. No timer simulates expiry; any lifecycle behavior observed after a restart
or during the run is Stripe's real behavior. The complete raw response from the
single actual creation remains preserved under the local no-redaction evidence
policy.
