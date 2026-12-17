# REST path pollution

## Testing model

A backend may build an internal REST path from user-controlled input, so the parameter is a path segment rather than a query value. Example shape:

- External request: `/edit_profile.php?name=peter`
- Constructed internal request: `/api/private/users/peter`

Map which external input becomes which internal path segment. In an authorized lab, test whether URL-encoded traversal sequences such as `../` alter the resulting internal path. Example input `peter%2f..%2fadmin` may produce `/api/private/users/peter/../admin`; if the server-side client or backend normalizes dot segments, that can resolve to `/api/private/users/admin`.

Treat normalization as a hypothesis to verify: intermediate proxies, HTTP clients, frameworks, and the destination API may decode or normalize at different stages. Compare response behavior and, where available, confirm the actual downstream path or resulting access. Encoding and a changed response alone do not prove unauthorized impact. Record exact transformations and keep tests within the explicitly authorized lab or target scope.
