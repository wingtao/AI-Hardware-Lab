"""Single-device bench receiver. TLS terminates at a local reverse proxy."""
import hmac
import os
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SIZE = 3 * 16000 * 2


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/clip":
            return self.send_error(404)
        auth = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(auth, self.server.auth):
            return self.send_error(401)
        if self.headers.get("Content-Length") != str(SIZE):
            return self.send_error(400)
        self.connection.settimeout(5)
        data = self.rfile.read(SIZE)
        if len(data) != SIZE:
            return self.send_error(400)
        target = self.server.target
        tmp = target.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as out:
            out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            out.writeframes(data)
        tmp.replace(target)
        self.send_response(201)
        self.end_headers()
        self.wfile.write(b"saved 96000 bytes\n")


def gateway(port, target, token):
    if len(token) < 32:
        raise ValueError("Use a random token of at least 32 characters")
    server = HTTPServer(("127.0.0.1", port), Receiver)
    server.target = target
    server.auth = ("Bearer " + token).encode()
    return server


if __name__ == "__main__":
    os.umask(0o077)
    with gateway(8765, Path.home() / "memory-pin-last.wav", os.environ["PIN_TOKEN"]) as server:
        server.serve_forever()
