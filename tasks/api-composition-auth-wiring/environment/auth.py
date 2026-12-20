"""Session lookup and role guards."""

import datetime


class SessionStore:
    def __init__(self, records=None, now=None):
        self.records = dict(records or {})
        self.now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))


def authenticate(sessions, token):
    """Resolve a bearer token, honouring expiry and revocation."""
    if not token:
        return None
    record = sessions.records.get(token)
    if record is None:
        return None
    if record.get("revoked"):
        return None
    if record["expiresAt"] <= sessions.now():
        return None
    return {"userId": record["userId"], "role": record["role"]}


def require_role(role):
    def middleware(request, call_next):
        from web import Response

        identity = request.identity
        if identity is None:
            return Response(401, {"message": "Authentication required."})
        if identity["role"] != role:
            return Response(403, {"message": "Forbidden."})
        return call_next(request)
    return middleware
