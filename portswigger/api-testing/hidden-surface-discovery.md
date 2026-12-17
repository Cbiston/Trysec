# Discovering hidden API endpoints and parameters

## Hidden endpoints

Once an API route pattern is known, test for related undocumented routes that use the same structure. Burp Intruder can place a wordlist at the likely function/path segment (for example, after `/update`) and try common API action names such as `delete` and `add`.

Build wordlists from common API naming conventions and terms relevant to the application's resources and workflows, based on initial recon. Keep endpoint checks within the authorized scope and rate limits. Compare status, response shape, and behavior; a route responding is a lead that requires validation.

## Hidden parameters

Undocumented parameters may be supported by an API and may alter its behavior. Candidate discovery methods include:

- **Burp Intruder:** replace existing parameter names or add candidate parameters using a general wordlist. Include names suggested by application behavior, resource names, and initial recon.
- **Param Miner BApp:** automatically guesses parameter names based on scope context. The Academy page describes up to 65,536 parameter names per request; tune its use to the engagement's rules and rate limits.
- **Content discovery:** locate unlinked resources that are not reachable through visible navigation; these may include endpoints and parameters.

For each candidate, compare against a baseline and distinguish accepted syntax from a meaningful behavior change. Verify any security impact separately; parameter discovery alone is not a vulnerability.
