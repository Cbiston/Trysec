# Interacting with API endpoints

Once an endpoint is identified, use Burp Repeater and Intruder to observe its behavior and map additional attack surface. Review errors and responses carefully; they can reveal request requirements or useful implementation details.

## Identify supported HTTP methods

An endpoint may behave differently across HTTP methods. Test methods relevant to the resource, such as:

- `GET` — retrieve a resource.
- `PATCH` — apply partial changes.
- `OPTIONS` — ask which request methods are supported.
- `DELETE` — delete a resource.

Burp Intruder's built-in **HTTP verbs** list can cycle through methods. First use Repeater for controlled comparisons, then automate a bounded method check if useful. Use low-priority objects to avoid unintended changes to important records or creation of excessive data. Record method, status, response shape, and any state change; a method being accepted does not alone establish a vulnerability.

## Identify supported content types

Endpoints may parse the same data differently depending on its media type. In an authorized test, compare supported formats to identify:

- Errors that reveal useful request/schema information.
- Differences that expose flawed defenses.
- Parser or validation inconsistencies, such as safer handling of JSON than XML.

To test a format, update the `Content-Type` header and reformat the request body to match. The Burp **Content type converter** BApp can convert request data between XML and JSON. Change one factor at a time and compare responses against a baseline. Verify any security impact rather than treating a parser difference as a finding by itself.
