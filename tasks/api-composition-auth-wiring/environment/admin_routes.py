from web import Response


def admin_routes(db):
    def users(request):
        return Response(200, {"users": db.list_accounts()})

    def boom(request):
        raise RuntimeError("database unreachable: postgres://admin:hunter2@db")

    def register(app):
        app.route("GET", r"/admin/users", users)
        app.route("GET", r"/admin/boom", boom)

    return register
