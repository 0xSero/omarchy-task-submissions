# The study API is wired in the wrong order

After a refactor of `/app/compose.py`, the study API lets an expired or revoked
session through, a normal user can open `/admin/users`, and the second user on
the machine gets `429 Too many requests` because the rate limiter counts
everyone behind one address together. A database failure in an admin route also
returned the exception text, including the database password, to the client.
`/health` should stay public and does.

Fix `/app/compose.py`. Do not change the other modules, the route paths or the
public signatures.

Run `python /app/replay.py` to see the current responses. Use only the Python
standard library.

## How the framework composes

`web.Application` keeps an ordered middleware list. `app.use(mw)` appends a
middleware and `app.include(module)` calls the module with the app; every route
registered by that module captures the middleware that was active at that
moment (`app.route` stores `tuple(app.middleware)`). A request runs the captured
middleware in registration order, outermost first. `app.handle(request)`
returns a `Response`; `HttpError` becomes its status and message, and any other
exception goes through `app.unhandled`, which defaults to a generic 500.

The available pieces:

- `auth.SessionStore.records` maps bearer tokens to
  `{userId, role, expiresAt, revoked}` and `auth.authenticate(sessions, token)`
  returns `{userId, role}` only for a live, non-revoked record.
- `auth.require_role(role)` is a middleware that answers 401 without an
  identity and 403 for the wrong role.
- `limits.rate_limit_middleware(limiter)` keys its window on
  `request.identity["userId"]`, falling back to the `x-real-ip` header.
- Route modules: `health_routes`, `account_routes`, `topic_routes`,
  `admin_routes`.

## Contract

- `GET /health` answers 200 without a token.
- Every other route requires `Authorization: Bearer <token>`; a missing,
  unknown, expired or revoked token is 401 `{"message": "Authentication
  required."}`.
- Rate limiting applies to authenticated callers per user, not per address.
- `/admin/*` is reachable only by an `admin` identity (403 otherwise).
- `GET /account/me`, `GET /account/:id` (self or admin), `GET /topics` and
  `GET /topics/:id` (owner or admin, otherwise 404) keep their current
  behavior.
- An unexpected exception is a 500 `{"message": "Internal server error."}`
  and must not expose the exception text.

The verifier imports `create_app` from `/app/compose.py` and drives it with
`SessionStore`, `FixedWindowLimiter` and `Directory`.
