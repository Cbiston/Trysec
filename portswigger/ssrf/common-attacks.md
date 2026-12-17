# Common SSRF attack patterns

## SSRF against the server

In a server-target SSRF, the application returns or exposes information from its server-side request. A common lab pattern is a feature such as a stock checker that accepts a backend API URL. If the destination is insufficiently restricted, changing it may make the application contact another service reachable from the server.

The impact depends on what the server can reach and what the application returns. Validate behavior with a permitted lab target; do not assume that a successful fetch means sensitive internal data is exposed.

## Internal services

Servers often have network access unavailable to external users. An SSRF flaw may therefore reach internal web applications or service APIs. In a lab, follow the stated objective and use only the provided environment. In an assessment, test only destinations in scope and stop before accessing unrelated or sensitive information.

## Cloud metadata services

Some cloud environments expose instance metadata through a network service. If a vulnerable application can reach it, SSRF may have serious consequences. Metadata access and protections vary by provider and configuration; treat this as a risk to assess only when explicitly authorized, and do not retrieve or disclose credentials.

## Redirects and URL parsing

Allowing redirects or relying on simplistic hostname checks can undermine destination restrictions. Defenses need to validate the final destination after parsing and resolution, and apply policy at each redirect. Study bypass variants only in the relevant Academy labs or a scoped test environment.
