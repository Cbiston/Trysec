# Automated testing and prevention

## Automated testing

PortSwigger's Academy notes two tools that can help identify server-side parameter pollution or related server-side injection:

- **Burp Scanner:** reports suspicious input transformations during an audit. A transformation means user input was received and changed before further processing; it does not by itself establish a vulnerability. Manually investigate with the query, path, or structured-data methods in these notes and demonstrate security impact.
- **Backslash Powered Scanner BApp:** can identify server-side injection candidates and classifies inputs as **boring**, **interesting**, or **vulnerable**. Investigate interesting results manually; treat scanner labels as triage, not final evidence.

## Prevention

The visible Academy guidance recommends defining an allowlist for characters that do not need encoding, then encoding all other user input before including it in a server-side request. Validate that all input matches the expected format and structure. Apply encoding for the specific output context and serialization format (URL query, path segment, JSON string, XML, etc.); generic escaping at the wrong layer is insufficient. Prefer structured URL and JSON construction APIs over string concatenation, and validate that user input cannot select or override internal parameters or routes.

**Evidence reminder:** Automated findings and observed transformations are leads. Confirm the exact source-to-sink flow, parsing behavior, and security impact before classifying a real target as vulnerable.

