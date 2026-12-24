"""Outstanding video inhibitions on the user's session bus."""


class Registry:
    def __init__(self, first, limit=256):
        self.next_cookie = first
        self.limit = limit
        self.live = {}

    def inhibit(self, sender, app, reason):
        cookie = self.next_cookie
        self.next_cookie += 1
        self.live[cookie] = (sender, app, reason)
        return cookie

    def release(self, sender, cookie):
        self.live.pop(cookie, None)

    def owner_changed(self, name, old, new):
        if old and not new:
            self.live.clear()

    def rows(self):
        return [{"app": app, "reason": reason} for _, app, reason in self.live.values()]
