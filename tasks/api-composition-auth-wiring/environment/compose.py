"""Composition root for the study API."""

from account_routes import account_routes
from admin_routes import admin_routes
from auth import SessionStore, require_role
from health_routes import health_routes
from limits import FixedWindowLimiter, rate_limit_middleware
from store import Directory
from topic_routes import topic_routes
from web import Application, Response


def auth_middleware(sessions):
    def middleware(request, call_next):
        header = request.headers.get("authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        request.identity = sessions.records.get(token)
        if request.identity is None:
            return Response(401, {"message": "Authentication required."})
        return call_next(request)
    return middleware


def create_app(config=None, db=None, sessions=None, limiter=None):
    config = config or {}
    db = db if db is not None else Directory()
    sessions = sessions if sessions is not None else SessionStore()
    limiter = limiter if limiter is not None else FixedWindowLimiter()

    app = Application()
    app.include(health_routes(db))
    app.use(rate_limit_middleware(limiter))
    app.use(auth_middleware(sessions))
    app.include(account_routes(db))
    app.include(topic_routes(db))
    app.include(admin_routes(db))
    app.use(require_role("admin"))
    app.unhandled = lambda error: Response(500, {"message": str(error)})
    return app
