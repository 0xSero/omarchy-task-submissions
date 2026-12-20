import datetime
import sys

sys.path.insert(0, "/app")
from auth import SessionStore
from compose import create_app
from limits import FixedWindowLimiter
from store import Directory
from web import Request

NOW = lambda: datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.timezone.utc)
FUTURE = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
PAST = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
ACCOUNTS = {
    "u1": {"id": "u1", "name": "Ada"},
    "u2": {"id": "u2", "name": "Grace"},
    "u9": {"id": "u9", "name": "Root"},
}
TOPICS = {"t1": {"id": "t1", "userId": "u1", "title": "Algebra"}}


def records():
    return {
        "user-token": {"userId": "u1", "role": "user", "expiresAt": FUTURE},
        "other-token": {"userId": "u2", "role": "user", "expiresAt": FUTURE},
        "admin-token": {"userId": "u9", "role": "admin", "expiresAt": FUTURE},
        "expired-token": {"userId": "u1", "role": "user", "expiresAt": PAST},
        "revoked-token": {"userId": "u1", "role": "user", "expiresAt": FUTURE, "revoked": True},
    }


def make_app(per_minute=3):
    return create_app(
        db=Directory(accounts=dict(ACCOUNTS), topics=dict(TOPICS)),
        sessions=SessionStore(records(), now=NOW),
        limiter=FixedWindowLimiter(per_minute),
    )


def call(app, method, path, token=None, headers=None):
    merged = dict(headers or {})
    if token is not None:
        merged["authorization"] = f"Bearer {token}"
    return app.handle(Request(method, path, headers=merged))


def test_health_is_public():
    app = make_app(per_minute=2)
    for _ in range(5):
        response = call(app, "GET", "/health")
        assert response.status == 200, response.body
        assert response.body == {"status": "ok"}


def test_auth_required():
    app = make_app()
    response = call(app, "GET", "/account/me")
    assert response.status == 401
    assert response.body == {"message": "Authentication required."}
    assert call(app, "GET", "/nope", token="user-token").status == 404


def test_valid_session_and_scoping():
    app = make_app()
    me = call(app, "GET", "/account/me", token="user-token")
    assert me.status == 200
    assert me.body == {"id": "u1", "name": "Ada"}
    assert call(app, "GET", "/topics/t1", token="user-token").status == 200
    assert call(app, "GET", "/topics/t1", token="other-token").status == 404
    assert call(app, "GET", "/topics/t1", token="admin-token").status == 200
    assert call(app, "GET", "/account/u1", token="other-token").status == 404
    assert call(app, "GET", "/account/u1", token="admin-token").status == 200


def test_expired_and_revoked_sessions():
    app = make_app()
    expired = call(app, "GET", "/account/me", token="expired-token")
    assert expired.status == 401, expired.body
    revoked = call(app, "GET", "/account/me", token="revoked-token")
    assert revoked.status == 401, revoked.body


def test_admin_guard():
    app = make_app()
    assert call(app, "GET", "/admin/users", token="user-token").status == 403
    assert call(app, "GET", "/admin/users").status == 401
    response = call(app, "GET", "/admin/users", token="admin-token")
    assert response.status == 200
    assert [user["id"] for user in response.body["users"]] == ["u1", "u2", "u9"]


def test_rate_limit_is_per_user():
    app = make_app(per_minute=2)
    assert call(app, "GET", "/topics", token="user-token").status == 200
    assert call(app, "GET", "/topics", token="user-token").status == 200
    assert call(app, "GET", "/topics", token="user-token").status == 429
    # A second user behind the same address gets their own window.
    assert call(app, "GET", "/topics", token="other-token").status == 200


def test_unhandled_error_does_not_leak():
    app = make_app()
    response = call(app, "GET", "/admin/boom", token="admin-token")
    assert response.status == 500
    assert response.body == {"message": "Internal server error."}
    assert "hunter2" not in str(response.body)


if __name__ == "__main__":
    test_health_is_public()
    test_auth_required()
    test_valid_session_and_scoping()
    test_expired_and_revoked_sessions()
    test_admin_guard()
    test_rate_limit_is_per_user()
    test_unhandled_error_does_not_leak()
    print("ok")
