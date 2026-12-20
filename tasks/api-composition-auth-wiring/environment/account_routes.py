from web import HttpError, Response


def account_routes(db):
    def me(request):
        account = db.account(request.identity["userId"])
        if account is None:
            raise HttpError(404, "Account not found.")
        return Response(200, account)

    def by_id(request):
        account = db.account(request.params["id"])
        identity = request.identity
        if account is None or (request.params["id"] != identity["userId"] and identity["role"] != "admin"):
            raise HttpError(404, "Account not found.")
        return Response(200, account)

    def register(app):
        app.route("GET", r"/account/me", me)
        app.route("GET", r"/account/(?P<id>[^/]+)", by_id)

    return register
