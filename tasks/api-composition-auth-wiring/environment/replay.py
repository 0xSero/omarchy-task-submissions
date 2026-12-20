import datetime

from auth import SessionStore
from compose import create_app
from limits import FixedWindowLimiter
from store import Directory
from web import Request

NOW = lambda: datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.timezone.utc)
SESSIONS = {
    "user-token": {"userId": "u1", "role": "user", "expiresAt": datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)},
    "admin-token": {"userId": "u9", "role": "admin", "expiresAt": datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)},
    "expired-token": {"userId": "u1", "role": "user", "expiresAt": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)},
}
DB = Directory(
    accounts={"u1": {"id": "u1", "name": "Ada"}, "u9": {"id": "u9", "name": "Root"}},
    topics={"t1": {"id": "t1", "userId": "u1", "title": "Algebra"}},
)
app = create_app(
    db=DB,
    sessions=SessionStore(SESSIONS, now=NOW),
    limiter=FixedWindowLimiter(per_minute=2),
)


def show(label, method, path, token=None):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    response = app.handle(Request(method, path, headers=headers))
    print(f"{label}: {response.status} {response.body}")


show("health", "GET", "/health")
show("expired", "GET", "/account/me", "expired-token")
show("admin as user", "GET", "/admin/users", "user-token")
show("db error", "GET", "/admin/boom", "admin-token")
