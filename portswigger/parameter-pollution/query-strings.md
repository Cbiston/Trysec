# Query-string testing

## Model

The Academy recommends placing query syntax characters such as `#`, `&`, and `=` in a user-controlled input, then observing the application response. Test one character or encoding variation at a time.

### Example flow

A browser request searches for a username and includes a return path, for example `GET /userSearch?name=peter&back=/home`. The application then makes an internal request such as `GET /users/search?name=peter&publicProfile=true`. If the username is concatenated into that internal query without correct encoding, query syntax in the username may change how the internal request is parsed.

### What to observe

- Whether a delimiter remains part of the input value or creates a separate internal parameter.
- Whether a fragment marker truncates or changes the internal query.
- Whether an existing parameter can be overridden or a new one introduced.
- Whether the response provides a reliable indication of the internal parameter or resulting behavior.
- Whether any behavior exposes data or changes access beyond the intended user search.

Treat this as a data-flow question: browser input → application processing → internal API query → observable behavior. A response difference alone is not proof of unauthorized impact.


## Truncating an internal query with a fragment marker

The Academy describes URL-encoding `#` as `%23` in the supplied value, then adding a recognizable suffix after it. Encoding matters: a literal `#` in a browser URL begins the client-side fragment and is not sent to the server. When encoded, the application may decode it and place `#` into its internal request.

### Example and interpretation

In the Academy example, a search value includes `peter%23foo`. The resulting internal URL is shown with `name=peter#foo&publicProfile=true`. A downstream URL parser may treat everything after `#` as a fragment, removing both `foo` and the later `publicProfile` parameter from the query.

Use the response as an indirect signal:

- A response for the base user (`peter`) can indicate that the internal query was truncated at `#`.
- An “invalid name” response that includes or reflects the suffix (`foo`) can indicate that the suffix remained part of the username, suggesting truncation did not occur.

If truncation removes a required condition such as `publicProfile=true`, the Academy notes that the altered internal request may return non-public profiles. This is the security-impact step: verify whether data that should be restricted is actually disclosed, rather than treating truncation alone as a finding.

## Safe test sequence

1. Establish the normal search response for a known public record.
2. Add an encoded fragment marker and a unique suffix to the user-controlled value.
3. Observe whether the suffix is treated as part of the value or whether parsing appears to truncate it.
4. If behavior changes, verify what downstream parameter or restriction was removed and whether the response exposes data outside the intended access level.


## Injecting an additional internal parameter

The Academy describes URL-encoding `&` as `%26` in user input to try to create a second parameter in the server-side request. In its example, a browser search value containing `peter%26foo=xyz` can produce an internal query shaped like `name=peter&foo=xyz&publicProfile=true`. The `=` supplies a value for the injected parameter.

### Interpret cautiously

An unchanged response may mean the extra parameter was parsed but ignored; it does not prove that injection failed. Continue with controlled tests to determine whether the internal API recognizes the parameter and whether changing it affects behavior or access.

Record separately:

- Whether the raw user value was encoded in the browser request.
- How the application decoded and assembled its internal request.
- Whether the added parameter was recognized, ignored, or rejected.
- What observable behavior changed, if any.
- Whether that change demonstrates concrete unauthorized impact.

Test one injected parameter at a time and use harmless values first. Do not infer a vulnerability from successful parsing alone.


## Injecting a recognized parameter

After confirming that query syntax can alter the internal request, the Academy recommends trying a second parameter that the internal API actually recognizes. First identify candidate parameter names (the page points to its separate “Finding hidden parameters” guidance), then inject one candidate at a time.

The example adds `email=foo` to the internal search query by placing `peter%26email=foo` in the browser-side username value. The resulting internal request is shaped like `name=peter&email=foo&publicProfile=true`. Observe the response for evidence that the API parsed or acted on the added parameter.

Keep the stages distinct: syntax injection, parameter recognition, behavior change, and security impact. Only the last stage supports a vulnerability conclusion, and it must be demonstrated within the authorized lab.


## Overriding an existing parameter

To test duplicate-key handling, inject a second parameter with the same name as the original. The Academy example changes a search input so the internal request contains `name=peter&name=carlos`.

The page emphasizes that the outcome depends on the server-side parser. Its examples are:

- PHP may use the last value (`carlos`).
- ASP.NET may combine both values (`peter,carlos`), potentially producing an invalid-name result.
- Node.js / Express may use the first value (`peter`), producing an unchanged result.

These examples are not a substitute for testing the target stack: record which value the application actually uses. An unchanged response may mean the first value won; a changed response may indicate last-value or combined-value behavior.

If overriding the original parameter is possible, the page describes testing whether a meaningful value can change access (its example uses an administrator username). In a real assessment, do this only in an authorized environment and verify actual access impact. Duplicate parsing by itself is not a vulnerability.
