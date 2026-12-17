# SSRF testing method

1. **Map URL-fetching features.** Look for stock checks, URL previews, imports, webhook tools, remote images, PDF generation, and parameters or JSON fields that contain URLs, hosts, or callback locations.
2. **Capture a baseline.** Record the normal request, response, and behavior. Identify which input appears to control the backend destination.
3. **Change one factor at a time.** In an authorized lab, substitute a harmless, controlled destination and observe whether the application makes a server-side request. Keep the route, method, and other inputs constant.
4. **Determine what is observable.** Check whether the fetched response is reflected, whether only an error or status is exposed, or whether the behavior is blind. For blind cases, use an interaction endpoint you control and correlate a unique token with the request.
5. **Assess reachability safely.** Use only destinations and services explicitly permitted by the lab or engagement. Avoid probing unrelated internal hosts or retrieving sensitive data.
6. **Verify and document.** Repeat the minimal request, preserve the relevant request and response, and describe only the demonstrated impact. Separate a confirmed server-side fetch from any unverified claim about what the server could access.

## Useful observations

- Does the application accept a full URL, hostname, path, or encoded destination?
- Does it resolve names, follow redirects, or accept alternate URL forms?
- Does the response contain fetched data, a fetch error, or no visible result?
- Does the server make an interaction to a controlled endpoint, and can that interaction be tied to the test input?

This workflow is for PortSwigger labs and explicitly authorized assessments. Do not use public or third-party services as arbitrary callback targets.
