# Academy lab: exploiting an API endpoint using documentation

**Outcome:** The Academy page showed the lab as solved after Carlos was deleted. Classification: `expected_behavior` for an intentionally vulnerable training lab.

## Reproducible workflow

1. Log in to the lab's own account and update the email address to generate normal API traffic. Do not retain the lab credentials in shared notes.
2. In Burp HTTP history, find the profile update request, `PATCH /api/user/{username}`, and send it to Repeater.
3. Replay the request to `/api/user/{username}` and observe that the response exposes credentials for that lab user. Treat this as sensitive lab data; do not copy values into notes.
4. Remove the username segment, leaving `/api/user`. The missing-identifier error confirms the route shape changed and provides a clue that `/api` may be a parent endpoint.
5. Remove `/user`, leaving `/api`. The response contains API documentation.
6. In Burp, use **Show response in browser**, open the resulting URL in Burp's browser, and inspect the interactive API documentation.
7. Use the documented `DELETE` operation for the user resource with `carlos` as the identifier, send the request, and verify the lab reports success.

## Methodology takeaways

- Start from a legitimate observed endpoint, then inspect parent/base paths when responses suggest nested routing.
- Error messages can reveal required path components; compare responses after removing one segment at a time.
- Interactive API documentation can expose methods and parameters not linked from the normal front end.
- Confirm the documented operation and its effect in the authorized lab. Do not treat documentation exposure alone as proof of a vulnerability; assess what sensitive operations or data it enables.

## Re-run checkpoint

On a fresh run, updating the lab user's email generated `PATCH /api/user/wiener` (HTTP 200 JSON with that user's username and updated email). This is the baseline request to send to Repeater before probing parent routes. Personal email values, cookies, and session identifiers are intentionally omitted.

**Re-run observation:** Replaying the baseline request succeeded with HTTP 200 profile JSON. Removing `/wiener` to request `PATCH /api/user` returned HTTP 400 `Malformed URL: expecting an identifier`, confirming the endpoint expects a user identifier path segment. Next probe the parent `/api` route for documentation.

**Re-run observation:** Trimming the path to `/api/user` produced `Malformed URL: expecting an identifier`. The first `/api/` attempt returned `Not found`; removing the trailing slash returned HTTP 302 with `Location: /api/`. This confirms the base path canonicalizes to a trailing slash. Follow the redirect to inspect the documentation response.

**Re-run discovery:** Using **Show response in browser** on the `/api` response opened the interactive REST API documentation at `/api/`. It lists `GET`, `DELETE`, and `PATCH` operations for `/user/{username}`. The final lab action is to invoke the documented `DELETE` operation with username `carlos` and verify success.

**Re-run completion verified:** Academy displayed **Solved** after the interactive documentation's `DELETE /api/user/carlos` operation returned HTTP 200. Classification: `expected_behavior` for the training lab.
