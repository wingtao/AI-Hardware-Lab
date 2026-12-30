"""Local workstation launcher. Share the displayed pairing token only with your phone."""
import os
import secrets

import uvicorn

if __name__ == "__main__":
    if not os.getenv("VISION_TOKEN"):
        os.environ["VISION_TOKEN"] = secrets.token_urlsafe(24)
        print("本次配对口令（仅在自己的手机输入）", os.environ["VISION_TOKEN"], flush=True)
    if len(os.environ["VISION_TOKEN"]) < 24:
        raise SystemExit("VISION_TOKEN must be at least 24 characters")
    uvicorn.run("app:app", host="127.0.0.1", port=8766, ws_max_size=524297, access_log=False)
