from assets import asset_identity

class IntroCoordinator:
    def __init__(self):
        self.active = None
        self.playing = False
        self.events = []

    def switch(self, info, animate=True):
        identity = asset_identity(info)
        if self.playing and identity == self.active:
            self.events.append("queued-same:" + identity)
            return identity
        if self.playing:
            self.events.append("cancel:" + self.active)
            self.playing = False
        self.active = identity
        self.events.append("start:" + identity)
        if animate and info.get("clip"):
            self.playing = True
        else:
            self.events.append("reveal:" + identity)
        return identity

    def finish(self, token):
        # BUG: a late callback from a previous generation can reveal a new one.
        if token == self.active and self.playing:
            self.playing = False
            self.events.append("reveal:" + token)
            return True
        return False

    def cancel(self, token):
        if token == self.active and self.playing:
            self.playing = False
            self.events.append("cancel:" + token)
            return True
        return False

