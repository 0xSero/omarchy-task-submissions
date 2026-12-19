"""Managed screencopy sessions for the display loop."""
from renderer import Renderer, Request


class Manager:
    def __init__(self, renderer: Renderer):
        self.gpu = renderer
        self.sessions = []

    def capture(self, request: Request, frame):
        for sid in self.sessions:
            client, output, box, cursor = self.gpu.live[sid]
            if (client == request.client and output.name == request.output.name
                    and cursor == request.cursor and box == request.region):
                break
        else:
            sid = self.gpu.open(request)
            self.sessions.append(sid)
        self.gpu.submit(sid, frame)
        return sid

    def done(self, frame):
        self.gpu.complete(frame)

    def disconnect(self, client):
        # The socket has gone away. Buffer releases can still arrive.
        pass

    def mode_change(self, output_name):
        for sid in self.sessions.copy():
            if self.gpu.live[sid][1].name == output_name:
                self.gpu.stop(sid)
                self.sessions.remove(sid)
                if sid not in self.gpu.pending.values():
                    self.gpu.free(sid)
