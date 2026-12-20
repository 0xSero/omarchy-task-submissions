"""Tiny request/response framework with per-route middleware capture."""

import re


class Request:
    def __init__(self, method, path, headers=None, body=None):
        self.method = method
        self.path = path
        self.headers = {str(key).lower(): value for key, value in (headers or {}).items()}
        self.body = {} if body is None else body
        self.params = {}
        self.identity = None
        self.state = {}


class Response:
    def __init__(self, status=200, body=None):
        self.status = status
        self.body = {} if body is None else body


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class _Route:
    def __init__(self, method, pattern, handler, middleware):
        self.method = method
        self.regex = re.compile(pattern)
        self.handler = handler
        self.middleware = tuple(middleware)

    def match(self, request):
        if request.method != self.method:
            return None
        return self.regex.fullmatch(request.path)


class Application:
    def __init__(self):
        self.middleware = []
        self.routes = []
        self.unhandled = lambda error: Response(500, {"message": "Internal server error."})

    def use(self, middleware):
        self.middleware.append(middleware)
        return self

    def include(self, module):
        module(self)
        return self

    def route(self, method, pattern, handler):
        # A route keeps the middleware that was active when it was registered.
        self.routes.append(_Route(method, pattern, handler, self.middleware))

    def handle(self, request):
        try:
            for route in self.routes:
                match = route.match(request)
                if match is None:
                    continue
                request.params = dict(match.groupdict())
                handler = route.handler
                for middleware in reversed(route.middleware):
                    handler = _wrap(middleware, handler)
                return handler(request)
            return Response(404, {"message": "Not found."})
        except HttpError as error:
            return Response(error.status, {"message": error.message})
        except Exception as error:  # noqa: BLE001 - the app decides what to expose
            return self.unhandled(error)


def _wrap(middleware, next_handler):
    def call(request):
        return middleware(request, next_handler)
    return call
