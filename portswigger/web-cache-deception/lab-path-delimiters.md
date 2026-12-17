# Academy lab: Exploiting path delimiters for web cache deception

## Status

Solved in the PortSwigger Web Security Academy on 2026-11-10. The final lab page displayed “Solved” and “Congratulations, you solved the lab!” The successful method and evidence are summarized below; no API keys or credentials are retained.

## Goal and scope

The lab asks for the API key belonging to the simulated user Carlos. It demonstrates how an origin delimiter can be treated as ordinary path text by a cache, allowing the cache to apply a static extension rule to a dynamic account response. Use only the Academy lab environment. Credentials and API keys are intentionally omitted.

## Successful discovery sequence

1. Log in to the learner account and identify `GET /my-account` in Burp history.
2. Send it to Repeater. Append an arbitrary path segment (example: `/my-account/abc`). The lab returns 404, indicating this endpoint does not abstract that path to `/my-account`.
3. Remove the slash and append arbitrary text directly (example: `/my-accountabc`). This is a 404 control for identifying characters that do not delimit the account route.
4. Send the latter request to Intruder. Place the payload position between `/my-account` and `abc`; use a Sniper attack with the Academy's delimiter-character list. Disable automatic URL encoding for the candidate characters so the test actually sends them as intended, and inspect requests/responses.
5. Sort results by status. In this run, `;` and `?` returned 200 with the learner's account data, suggesting the origin treats them as delimiters. Other tested characters returned 404.

## Cache discrepancy checks

Use Repeater to append an arbitrary string and `.js` after each candidate delimiter. In this run, `/my-account;abc.js` produced cache evidence (`X-Cache: miss` followed by `hit`), while Intruder results identified `;` and `?` as origin delimiters:

- `/my-account?abc.js` has no cache evidence in the Academy walkthrough, suggesting the cache also treats `?` as a delimiter.
- `/my-account;abc.js` first returns `X-Cache: miss`, then `X-Cache: hit` on a repeat, indicating that the cache treats `;` as ordinary path text and applies a `.js` extension rule, while the origin routes the request as `/my-account`.

Confirm this behavior in the active lab instance; use the exact same URL for the miss/hit comparison and respect the short cache lifetime.

## Successful exploit stage

The exploit server navigated the simulated victim to a fresh URL using the semicolon delimiter and `.js` extension. After the victim visit, the matching Repeater request returned `X-Cache: hit` and an account response identifying Carlos. The key was submitted only in the Academy solution control, and the Academy displayed the solved state. The secret is not recorded here.

## Evidence standard

The successful result was a victim-specific account response served from cache for the matching URL, followed by the Academy solved state. A 200 response for the learner's own account, an origin delimiter alone, or a cache miss is not completion. The delimiter and cache behavior are specific to the lab; do not generalize them to other endpoints or services without testing.

## Source

User-provided screenshots of the PortSwigger Web Security Academy lab `Exploiting path delimiters for web cache deception` and its solution walkthrough, reviewed 2026-11-10.
