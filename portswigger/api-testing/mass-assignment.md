# Mass assignment (auto-binding)

Mass assignment occurs when a framework automatically binds request parameters to fields on an internal object. If developers do not restrict which fields can be updated, the API may accept hidden properties that were never intended to be user-editable.

## Identify candidate fields

Compare the documented or observed update request with objects returned by related API endpoints. For example, an ordinary `PATCH /api/users/` request may update only `username` and `email`, while `GET /api/users/123` returns additional fields such as `id` and `isAdmin`. Those extra object fields are candidates for testing, not proof that they are writable.

## Test field binding

In an authorized environment:

1. Establish a baseline update request and response.
2. Add one candidate field to the update body at a time, using a benign or invalid value first.
3. Compare status, response body, and subsequent object state. Different behavior for an invalid value can indicate that the field is recognized and validated; a successful response alone does not prove the value was applied.
4. If appropriate within the lab/scope, test a valid value and verify the authoritative state and resulting access. For a suspected privilege field, confirm access to the protected functionality rather than relying only on a response echo.

Treat object fields, validation differences, and response changes as clues. A vulnerability requires demonstrating that an unauthorized user can modify a protected property and that this causes concrete security impact. Use only approved test accounts and low-impact objects.
