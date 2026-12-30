"""Owner-only phone test page. Use only behind an authenticated Cloud preview."""
import asyncio
import os
import secrets
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

ROOT = Path(__file__).parent
LOCAL = "http://127.0.0.1:3000"


def make_app(origin, token):
    url = urlsplit(origin)
    if (origin != LOCAL and (url.scheme != "https" or not url.hostname or
                             origin != "https://" + url.hostname)) or len(token) < 24:
        raise ValueError("Use the exact private HTTPS preview origin and a paired gateway")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    socket_src = origin.replace("http", "ws", 1)
    tickets = {}
    busy = asyncio.Lock()

    @app.middleware("http")
    async def secure(request: Request, call_next):
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "camera=(self), microphone=(self)",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                "connect-src 'self' " + socket_src,
        })
        return response

    @app.get("/")
    async def home():
        return FileResponse(ROOT / "index.html")

    @app.get("/phone.js")
    async def script():
        return FileResponse(ROOT / "phone.js", media_type="text/javascript")

    @app.post("/ticket")
    async def ticket(request: Request):
        # A same-origin page must obtain a short-lived ticket. Never send the
        # gateway bearer or model credential to a browser or in a URL.
        if request.headers.get("origin") != origin or request.headers.get("x-vision") != "phone":
            return Response(status_code=403)
        now = time.monotonic()
        for key, expiry in list(tickets.items()):
            if expiry <= now:
                del tickets[key]
        if len(tickets) >= 16:
            return Response(status_code=429)
        key = secrets.token_urlsafe(24)
        tickets[key] = now + 30
        return JSONResponse({"ticket": key})

    @app.websocket("/phone/{mode}")
    async def phone(ws: WebSocket, mode: str):
        if mode not in ("echo", "live") or ws.headers.get("origin") != origin:
            return await ws.close()
        await ws.accept()
        try:
            key = await asyncio.wait_for(ws.receive_text(), timeout=5)
            if tickets.pop(key, 0) <= time.monotonic():
                return await ws.close(code=1008)
            if busy.locked():
                return await ws.close(code=1013)
            async with busy, asyncio.timeout(300):
                async with connect("ws://127.0.0.1:8766/ws/" + mode, proxy=None,
                                   additional_headers={"Authorization": "Bearer " + token},
                                   open_timeout=4, close_timeout=1) as upstream:
                    async def upload():
                        async for data in ws.iter_bytes():
                            await upstream.send(data)

                    async def download():
                        async for data in upstream:
                            if isinstance(data, bytes):
                                await ws.send_bytes(data)
                            else:
                                await ws.send_text(data)

                    tasks = [asyncio.create_task(fn()) for fn in (upload, download)]
                    try:
                        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for task in done:
                            task.result()
                    finally:
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
        except (WebSocketDisconnect, ConnectionClosed, OSError, TimeoutError, KeyError):
            pass
        finally:
            with suppress(RuntimeError, WebSocketDisconnect):
                await ws.close()

    return app


if __name__ == "__main__":
    private_origin = os.getenv("VISION_PREVIEW_ORIGIN", LOCAL)
    uvicorn.run(make_app(private_origin, os.environ["VISION_TOKEN"]),
                host="127.0.0.1" if private_origin == LOCAL else "0.0.0.0",
                port=3000, access_log=False, ws_max_size=524297, ws_max_queue=4)
