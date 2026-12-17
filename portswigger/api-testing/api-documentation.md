# API documentation discovery and review

API documentation helps developers understand how to use and integrate with an API. It commonly appears in two forms:

- **Human-readable:** explanations, examples, and usage scenarios.
- **Machine-readable:** structured formats such as JSON or XML, designed for software to process for integration and validation.

Documentation may be public, especially for APIs intended for external developers. When available and in scope, review it early in recon. Extract endpoint paths, methods, parameter names and types, required versus optional fields, content formats, authentication requirements, and version information. Compare the specification with observed application traffic to find undocumented or inconsistent behavior.

For related schema-discovery techniques used in an authorized lab, see the [REST URL parameter-pollution lab](../parameter-pollution/labs/rest-url-lab.md).

## Discover documentation when it is not linked publicly

Documentation may still be reachable even when the site does not advertise it. In an authorized assessment:

1. Use Burp Scanner to crawl the API, or browse the application manually with Burp's browser and inspect requests for references to schemas or documentation.
2. Check common paths such as `/api`, `/swagger/index.html`, and `/openapi.json`.
3. When an API resource path is found, inspect its parent/base paths as well. For example, from `/api/swagger/v1/users/123`, check `/api/swagger/v1`, `/api/swagger`, and `/api`.
4. Use a controlled common-path list in Intruder if manual checks do not find the documentation. Keep the list and request rate within the engagement's scope and limits.

Record which paths were checked, response status/content type, and whether the result is a schema, UI, or ordinary application response. A reachable documentation endpoint is recon information; assess security impact separately.

## Analyze machine-readable specifications

For OpenAPI or other JSON/YAML documentation, Burp Scanner can crawl and audit the specification. The OpenAPI Parser BApp can parse OpenAPI documents. Postman or SoapUI may help exercise documented endpoints when appropriate. Treat generated requests and scanner output as starting points; verify methods, parameters, and authorization behavior against the live API.
