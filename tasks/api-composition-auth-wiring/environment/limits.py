"""Fixed-window rate limiting."""

from web import Response


class FixedWindowLimiter:
    def __init__(self, per_minute=3):
        self.per_minute = per_minute
        self.hits = {}

    def allow(self, key):
        count = self.hits.get(key, 0)
        if count >= self.per_minute:
            return False
        self.hits[key] = count + 1
        return True


def rate_limit_middleware(limiter):
    def middleware(request, call_next):
        key = request.identity["userId"] if request.identity else request.headers.get("x-real-ip", "unknown")
        if not limiter.allow(key):
            return Response(429, {"message": "Too many requests."})
        return call_next(request)
    return middleware
