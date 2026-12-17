# Structured-data pollution

## Testing model

Server-side parameter pollution can affect structured formats such as JSON or XML, not only URL query strings and paths. Trace user-controlled input into the downstream request and determine whether it is encoded for the destination format.

**JSON request model:** A browser may submit a simple name value, while the server constructs a downstream JSON object such as `{"name":"peter"}`. If the input is inserted without correct JSON string escaping, a quote and delimiter sequence may break out of the `name` string and introduce an unexpected sibling property (the Academy example uses an `access_level` property). The risk depends on the exact decode/encode order: URL-decoded input must still be safely JSON-encoded before insertion. Compare a baseline with a harmless invalid property first, then assess whether the downstream parser accepted a new field. Do not infer privilege impact from a changed response alone.

Structured-format injection can also occur in responses when stored input is embedded into JSON/XML without context-appropriate encoding. Test response construction with controlled input and inspect whether the resulting structure remains valid and whether attacker-controlled data changes structure rather than only a string value. Similar reasoning applies to XML; use the dedicated XML/XXE material for format-specific behavior.

**Method:** Identify the source input, its transport encoding, each decoding step, the server-side serialization boundary, and the downstream parser. Confirm the actual parsed structure and security impact in an authorized environment. Keep probes scoped and avoid treating malformed JSON or a generic error as proof of exploitable injection.
