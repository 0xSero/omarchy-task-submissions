"""Stream server for FluxCast.

The real server captures the screen with wf-recorder and serves HLS segments
over HTTP. This offline build only prepares the playlist directory and builds
the URL the receiver will fetch; the HTTP socket is bound on all addresses.
"""

import os
import tempfile

CONTENT_TYPES = {
    "hls": ("stream.m3u8", "application/vnd.apple.mpegurl"),
    "ts": ("stream.ts", "video/mp2t"),
}


def content_type_for(transport: str) -> str:
    return CONTENT_TYPES[transport][1]


class StreamServer:
    def __init__(self, port: int = 8080, transport: str = "hls", bind: str = "0.0.0.0"):
        self.port = port
        self.transport = transport
        self.bind = bind
        self.hls_dir = os.path.join(tempfile.gettempdir(), "fluxcast-hls")

    def start(self) -> None:
        os.makedirs(self.hls_dir, exist_ok=True)
        name = CONTENT_TYPES[self.transport][0]
        with open(os.path.join(self.hls_dir, name), "w") as f:
            f.write("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n" if self.transport == "hls" else "")

    def stream_url(self, host: str) -> str:
        return f"http://{host}:{self.port}/{CONTENT_TYPES[self.transport][0]}"
