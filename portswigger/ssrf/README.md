# Server-side request forgery (SSRF)

- [Overview](overview.md): what SSRF is, how the server-side request flow works, and impact.
- [Server-target SSRF](server-target.md): stock-check URL flow and the localhost admin example.
- [Testing method](testing-method.md): a controlled workflow for finding and validating SSRF.
- [Common attacks](common-attacks.md): server-target SSRF, internal services, and cloud metadata risks.
- [Blind SSRF](blind-ssrf.md): detecting requests when the application does not return their contents.
- [Prevention](prevention.md): destination validation, network controls, and safe request handling.

Use PortSwigger Web Security Academy labs for active practice. Keep lab observations separate from real-target evidence, and only test systems you are authorized to assess.
