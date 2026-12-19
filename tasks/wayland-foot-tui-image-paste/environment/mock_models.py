#!/usr/bin/env python3
import http.server
import json
import sys

MODELS = {
    "data": [
        {"id": "studio-vision-2", "vision": True, "input_modalities": ["text", "image"]},
        {"id": "plain-chat-1", "vision": False, "input_modalities": ["text"]},
    ]
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/v1/models":
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(MODELS).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
