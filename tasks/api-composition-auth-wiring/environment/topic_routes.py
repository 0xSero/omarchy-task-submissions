from web import HttpError, Response


def topic_routes(db):
    def list_topics(request):
        return Response(200, {"topics": db.topics_for(request.identity["userId"])})

    def get_topic(request):
        topic = db.topic(request.params["id"])
        identity = request.identity
        if topic is None or (topic["userId"] != identity["userId"] and identity["role"] != "admin"):
            raise HttpError(404, "Topic not found.")
        return Response(200, topic)

    def register(app):
        app.route("GET", r"/topics", list_topics)
        app.route("GET", r"/topics/(?P<id>[^/]+)", get_topic)

    return register
