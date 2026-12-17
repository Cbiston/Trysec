# Academy lab: query-string pollution

## Lab: query-string pollution — observations

Target: PortSwigger Web Security Academy lab “Exploiting server-side parameter pollution in a query string”. The lab objective is to recover the administrator password-reset token, log in as `administrator`, then remove `carlos`.

### Password-reset baseline

- Browser action: submit a password-reset request for `administrator`.
- Endpoint: `POST /forgot-password`.
- Baseline response: HTTP 200 JSON with an email result and a masked address. The request and response are kept in Burp history. Do not copy session cookies or CSRF tokens into these notes.
- Control: changing only the username to `administratorx` returns HTTP 400 with `Invalid username`. This confirms the endpoint validates the username and gives a reliable error signal for later parser tests.

Next probe: inject an encoded ampersand in the username (`administrator%26x=y`) while leaving the CSRF field and other request details unchanged. Record whether the response changes to a parameter-validation error.


### Encoded ampersand probe

- Probe: `username=administrator%26x=y` in `POST /forgot-password`.
- Result: HTTP 400 with `Parameter is not supported`.
- Interpretation: evidence that the server-side request parser treated the encoded `&x=y` as a separate parameter, then rejected the unsupported parameter. This confirms parameter injection behavior in the lab; it does not by itself complete the exploit.

Next probe: set the username to `administrator%23` and observe whether truncating the internal query produces a missing-field error.


### Encoded-fragment truncation probe

- Probe: `username=administrator%23`.
- Result: HTTP 400 with `Field not specified`.
- Interpretation: the internal request appears to require a `field` parameter, and the encoded `#` truncates the query before it is present. This is an error-based inference about the internal API structure.

Next probe: inject `field=x` and then truncate, using `username=administrator%26field=x%23`. An `Invalid field` response would indicate that the API recognizes the injected parameter but rejects its value.


### Recognized field parameter

- Probe: `username=administrator%26field=x%23`.
- Result: HTTP 400 with `Invalid field`.
- Interpretation: the injected `field` parameter is recognized; `x` is rejected as an unsupported field value.

Next, enumerate supported field names using Burp Intruder’s built-in **Server-side variable names** list. Place the payload position only around the candidate value in `username=administrator%26field=§x§%23`; preserve the rest of the request. Compare response status and body to identify valid candidates. The lab instructions indicate `username` and `email` are valid; the reset-token field is needed for the exploit. Do not copy session or CSRF values into these notes.


### Burp Community fallback for field enumeration

The Academy procedure refers to the built-in Server-side variable names list, but Burp Community Edition labels “Add from list” as Pro-only. Changing Intruder attack type does not provide that Pro payload list.

Fallback: keep a Simple list and manually add a small set of names suggested by the application flow or observed JavaScript (for this lab, `username`, `email`, and `reset_token`). Use the existing single payload position around the `field` value, and compare each response. A direct Repeater request for one candidate at a time is also suitable when the candidate set is small.

### Lab observation: identifying the reset-token field

In the Academy query-string lab, Intruder tested `field` candidates `username`, `email`, and `reset_token` in the injected request. All three returned HTTP 200, so status alone did not distinguish them. Response lengths differed: the `reset_token` response was longest (Burp showed 423 bytes received / length 212), while `email` was shorter (290 / 162). This is a useful response-differential clue; inspect the candidate response body to confirm the token field rather than treating 200 as proof. Do not retain the reset token, CSRF value, or session cookie in methodology notes.

### Completed lab: query-string parameter pollution

**Outcome:** Solved the PortSwigger Academy lab by obtaining administrator reset flow access through server-side parameter pollution, resetting the administrator password, logging in, and deleting `carlos`.

**Reproducible reasoning chain:**

1. Capture the password-reset `POST /forgot-password` request for `administrator` and establish the normal response (HTTP 200, `type=email`, masked email result).
2. Change the username to an invalid value; `Invalid username` confirms the value is reaching username validation.
3. Inject URL-encoded `&x=y` into the username. `Parameter is not supported` indicates the injected pair is parsed as a separate parameter.
4. Inject `%23` to truncate the server-side query. `Field not specified` reveals that the internal request expects a `field` parameter after the username.
5. Inject `&field=x%23`. `Invalid field` indicates the field parameter is recognized and validated.
6. Enumerate candidate field names with Intruder. Compare response status, body, and length; HTTP 200 alone was not conclusive. `username` and `email` returned other valid responses, while `reset_token` returned JSON with `type: reset_token` and a token in `result`.
7. Inspect the related `forgotPassword.js` client code to learn that the reset endpoint consumes `reset_token` in `/forgot-password?reset_token=...`.
8. Use the returned token in that endpoint, set a new administrator password, authenticate as administrator, and delete `carlos` in the lab admin panel.

**What this teaches:** Treat parser errors as clues about the internal API’s parameter schema; test truncation and injection as separate hypotheses; enumerate newly discovered parameter values; compare response bodies and lengths; verify impact through the full intended action. Keep raw tokens, cookies, CSRF values, and passwords out of shared methodology notes.

**Classification:** `expected_behavior` for the intentionally vulnerable Academy lab. This is a training result, not evidence about Stripe or any real target.
