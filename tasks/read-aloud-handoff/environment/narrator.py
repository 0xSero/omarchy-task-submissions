from profiles import PROFILES, payload


def speak(request, transport):
    profile = PROFILES[request.get("voice", "reader")]
    speed = request.get("speed", 1)
    handle = transport.acquire()
    result = []
    if handle:
        try:
            for text in request["chunks"]:
                body = payload(profile, "gpu", text, speed)
                result.append(transport.render("gpu", handle, body))
            transport.release(handle)
            return result
        except Exception:
            pass
    for text in request["chunks"]:
        body = payload(profile, "cpu", text, speed)
        result.append(transport.render("cpu", None, body))
    return result
