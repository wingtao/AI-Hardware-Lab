import math
import struct
import tempfile
import threading
import wave
from http.client import HTTPConnection
from pathlib import Path
from gateway import gateway

token = "a" * 32
pcm = b"".join(struct.pack("<h", int(9000 * math.sin(i * math.pi / 16))) for i in range(48000))
with tempfile.TemporaryDirectory() as folder:
    target = Path(folder) / "clip.wav"
    with gateway(0, target, token) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for key, data, expected in [("wrong", pcm, 401), (token, b"x", 400), (token, pcm, 201)]:
                conn = HTTPConnection(*server.server_address, timeout=3)
                conn.request("POST", "/clip", data, {"Authorization": "Bearer " + key})
                assert conn.getresponse().status == expected
                conn.close()
                assert target.exists() == (expected == 201)
            with wave.open(str(target)) as f:
                assert f.getparams()[:4] == (1, 2, 16000, 48000)
                assert f.readframes(48000) == pcm
        finally:
            server.shutdown()
print("PASS: auth, length, 3 s PCM round trip")
