from web import Response


def health_routes(db):
    def register(app):
        app.route("GET", r"/health", lambda request: Response(200, {"status": "ok"}))

    return register
