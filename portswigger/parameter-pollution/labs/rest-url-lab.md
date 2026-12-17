# Academy lab: pollution in a REST URL

## Workflow

This Academy lab uses the same password-reset flow but injects path segments into an internal API URL. The description says the goal is to authenticate as `administrator` and delete `carlos`.

**Workflow and interpretation:**

1. Trigger an administrator password reset in the lab. In Burp history, identify `POST /forgot-password` and `/static/js/forgotPassword.js`; send the POST to Repeater and establish a stable baseline response.
2. Vary the username with URL-encoded path/query delimiters to test whether it is inserted into a server-side URL path. The lab guide's clues are: encoded `#` and encoded `?` lead to `Invalid route`; `./administrator` preserves the original response; `../administrator` produces `Invalid route`. These response changes support the path-insertion hypothesis and help infer routing/normalization behavior.
3. Use traversal incrementally to locate the API definition. The guide indicates that traversing outside the API root changes the response to `Not found`; trying `openapi.json` at that level reveals an API endpoint template: `/api/internal/v1/users/{username}/field/{field}`. Treat route errors as mapping clues; keep track of each traversal depth and response.
4. Reconstruct the discovered route through the vulnerable username input. First test an invalid `field` value and note the validation error. Then test `email` as the field; the original reset response indicates a recognized field.
5. The JavaScript reveals the reset page expects `passwordResetToken` in `/forgot-password?passwordResetToken=${resetToken}`. The lab notes this parameter name differs from the query-string lab.
6. Inject the `passwordResetToken` field into the discovered internal endpoint. If the application pins an older API version and rejects that field, use the lab's discovered `/api/` path prefix to traverse to the required version and request the administrator's token field.
7. Use the returned token at the reset endpoint, set a new administrator password, log in, then delete `carlos` in the admin panel.

**Method notes:** Distinguish route construction from query-string injection. Discover API schemas from exposed definitions when route errors point to one. Verify the exact endpoint template, API version, and accepted field through controlled response comparisons. Record response evidence and transformations, but do not retain transient tokens, cookies, CSRF values, or passwords in shared notes. This workflow is specific to the authorized Academy lab; a token response alone is not a real-world finding without demonstrating unauthorized impact.

**Current run observation:** The REST URL lab's baseline `POST /forgot-password` with `username=administrator` returned HTTP 200 JSON: `type=email` with a masked normal-user address. This is the comparison point for delimiter/path probes. No CSRF or session values are retained.

**Current run probe:** Setting the reset request username to `administrator%23` returned HTTP 404 with `Invalid route. Please refer to the API definition`. This is a route-level clue that the input is incorporated into a server-side URL path; it also points toward an API definition as a discovery source. Next controlled probe: replace `%23` with `%3F` and compare.

**Current run probe:** Replacing the username suffix with encoded `?` (`administrator%3F`) also returned HTTP 404 `Invalid route. Please refer to the API definition`. Next compare a relative path value, `./administrator`, against the baseline route.

**Current run probe:** Username `./administrator` returned the baseline HTTP 200 email response (same masked normal-user result). This supports relative-path normalization to the original route. Next controlled comparison: change it to `../administrator` and compare route behavior.

**Current run probe:** Username `../administrator` returned HTTP 404 `Invalid route. Please refer to the API definition`, unlike `./administrator`, which matched baseline. A parent traversal therefore changes the internal route. Next, the lab guide uses `../%23`, then increases traversal depth until the response indicates the API root has been crossed.

**Current run probe:** `../%23` still returned HTTP 404 `Invalid route`, so the single parent traversal had not reached a different API-root boundary. Continue incrementing traversal depth one segment per request; the Academy guide indicates `../../../../../%23` produces `Not found`, marking traversal outside the API root.

**Current run probe:** Two parent segments (`../../%23`) still returned HTTP 404 `Invalid route`. Continue one segment deeper with `../../../%23`, recording the first response transition from `Invalid route` to `Not found` as the API-root boundary clue.

**Current run probe:** Three parent segments (`../../../%23`) still returned HTTP 404 `Invalid route`. Test the fourth level (`../../../../%23`); if unchanged, test the fifth (`../../../../../%23`), which the lab guide identifies as the transition to `Not found`.

**Current run probe:** At the deeper traversal value ending in `%23`, Burp showed HTTP 500 from the wrapper, whose JSON error contained the downstream API's HTML `Not Found` page. This differs from the earlier `Invalid route` response and indicates the request passed the prior route validation and reached a different downstream path/root. For the next lab probe, keep the traversal depth and replace the truncated suffix with `openapi.json%23` to look for the API definition. Interpret the nested downstream error separately from the wrapper status.

**Current run discovery:** Appending `openapi.json%23` at the traversal depth returned an error wrapper containing the OpenAPI document. It revealed the internal route template `/api/internal/v1/users/{username}/field/{field}`. Next validate the route shape with `administrator/field/foo%23`; an invalid-field response is the expected clue that the `{field}` segment is recognized.

**Current run validation:** `administrator/field/foo%23` produced HTTP 400 and an explicit message that this API version only supports the `email` field. This confirms the injected route is being processed and exposes a version-specific field restriction. Next test `administrator/field/email%23`; compare with the baseline.

**Current run validation:** `administrator/field/email%23` returned the baseline HTTP 200 response (`type=email`, masked normal-user address), confirming `email` is accepted by the current API version. Next inspect `/static/js/forgotPassword.js` in Burp history to identify the reset endpoint's exact token parameter name before testing a token field.

**Workflow note:** If `/static/js/forgotPassword.js` is absent from Burp HTTP history, check Proxy history filters. This user's history was configured to hide specific extensions, which can hide JavaScript assets. Temporarily disable that filter or allow `.js`, reload `/forgot-password`, then locate the script request.

**Current run JavaScript finding:** `/static/js/forgotPassword.js` reads `reset-token` from the current page URL, then redirects to `/forgot-password?passwordResetToken=${resetToken}`. This distinguishes the incoming URL parameter (`reset-token`) from the reset endpoint parameter (`passwordResetToken`). Test the latter as the injected API `field`; the current API version may reject it, which would motivate version discovery/change.

**Current run version clue:** Injecting `administrator/field/passwordResetToken%23` returned HTTP 400: “This version of API only supports the email field for security reasons.” The field name is recognized from the client flow, but the pinned API version blocks it. The Academy workflow changes the internal route version using `../../v1/users/administrator/field/passwordResetToken%23`; compare that response to verify the version change and token-field behavior.

**Current run success:** Changing the injected route to `../../v1/users/administrator/field/passwordResetToken%23` returned HTTP 200 JSON with `type=passwordResetToken` and a token result. This confirms the API-version path change bypassed the older version's email-only field restriction in the Academy lab. Use the returned value at `/forgot-password?passwordResetToken=...`; then set a new administrator password, log in, and delete `carlos`. Token value intentionally omitted.

**Completion verified:** Academy displayed “Solved” and “User deleted successfully!” after the REST URL/API-version-pollution chain. Classification remains `expected_behavior` for this intentionally vulnerable training lab; it is not evidence about any real service.
