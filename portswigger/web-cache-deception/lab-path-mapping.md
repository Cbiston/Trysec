# Academy lab: Exploiting path mapping for web cache deception

## Status

Solved in the PortSwigger Web Security Academy on 2026-11-10. The final lab page displayed “Solved” and “Congratulations, you solved the lab!” Study notes below record the successful method and evidence. No API keys or login credentials are retained here.

## Goal and prerequisites

The lab asks the learner to obtain the API key belonging to a simulated victim user. Required concepts are regex-based URL-to-resource mapping and discrepancies between cache and origin path parsing. Use only the lab-provided environment and accounts. Do not reuse these procedures or any lab secrets against real services.

Credentials and the victim's API key are intentionally omitted from this note. Store any captured lab secrets only in the Academy interface as needed to complete the exercise; do not paste them into shared notes.

## Successful methodology

1. Log in to the learner account through Burp's browser and inspect the raw response for the account API key. The rendered page may not show all response data.
2. In Proxy HTTP history, send the account endpoint request (the screenshot uses `GET /my-account`) to Repeater.
3. Append an arbitrary path segment and send the request. The walkthrough says the same account data remains in the response, indicating that the origin abstracts the path to the account endpoint.
4. Add a static extension to the added segment (the example uses `.js`). The first response showed `X-Cache: miss` and `Cache-Control: max-age=30`; a repeat within that freshness window showed `X-Cache: hit`. This supported the hypothesis that the cache used the full suffixed path and applied a static-extension rule.
5. In the Academy exploit-server interface, configure a redirect to the candidate URL. Use an arbitrary path segment that has not been requested by the learner, then click **Store** before **Deliver exploit to victim**.
6. Request that exact victim-specific URL in Repeater promptly. The successful trial returned `X-Cache: hit` and the account response identified the account as `carlos`; the retrieved API key was submitted directly to the Academy solution control and is intentionally not recorded here.
7. The lab displayed “Solved.”

## Confirmed lab evidence

- Same account response after appending a path segment: evidence of origin-side path abstraction for this endpoint.
- Miss followed by hit for the suffixed path: evidence that a response was stored and then served from cache for that key.
- The final victim-specific URL returned `X-Cache: hit` and Carlos’s account response, demonstrating the lab's intended cross-user disclosure impact. The lab accepted the victim API key and showed its solved state. Secret values are omitted.

The Academy walkthrough also warns that origin path abstraction can differ by endpoint. The lab demonstrates a deliberately vulnerable setup and is not evidence about any production service.

## Sources

User-provided screenshots of the Web Security Academy lab `Exploiting path mapping for web cache deception` and its solution, reviewed 2026-11-09.
