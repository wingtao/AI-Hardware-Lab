"""Provider selection for text only. Media credentials never enter a DeepSeek call."""

from http.client import HTTPSConnection
import json
import os
import re


DEEPSEEK = "https://api.deepseek.com"


def config(qwen_url, qwen_key):
    provider = os.getenv("VISION_PA_PROVIDER", "qwen")
    model = os.getenv("VISION_PA_MODEL") or {"qwen": "qwen-flash", "deepseek": "deepseek-flash"}.get(provider)
    if provider == "qwen" and model and re.fullmatch("qwen[.a-z0-9-]+", model):
        return dict(provider=provider, model=model, key=qwen_key, url=qwen_url)
    if provider != "deepseek" or not model or not re.fullmatch(r"deepseek-(?:flash|pro)", model):
        raise ValueError("Unsupported PA text provider/model")
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key or not re.fullmatch("[a-zA-Z0-9._-]+", key):
        raise ValueError("DeepSeek credentials unavailable")
    return dict(provider=provider, model=model, key=key, url=DEEPSEEK)


def thinking(settings):
    if settings["provider"] == "deepseek":
        if settings["url"] != DEEPSEEK:
            raise ValueError("DeepSeek origin mismatch")
        return {"thinking": {"type": "disabled"}}
    return {"enable_thinking": False}


def deepseek(settings, payload):
    if settings["provider"] != "deepseek" or settings["url"] != DEEPSEEK:
        raise ValueError("DeepSeek configuration")
    body = {
        k: payload[k]
        for k in ("messages", "temperature", "max_tokens", "tools", "tool_choice", "response_format")
        if k in payload
    }
    if any(not isinstance(m.get("content"), str) for m in body["messages"]):
        raise ValueError("Text messages required")
    body.update(model=settings["model"], **thinking(settings))
    conn = HTTPSConnection("api.deepseek.com", timeout=7)
    try:
        conn.request(
            "POST",
            "/chat/completions",
            body=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + settings["key"]},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("DeepSeek HTTP " + str(response.status))
        result = json.loads(response.read(1048576))
        return result["choices"][0]["message"]
    finally:
        conn.close()


def restrict_hermes(settings):
    """In the single-purpose child, allow the SDK to send only to the pinned HTTPS origin."""
    if settings["provider"] != "deepseek":
        return
    thinking(settings)
    import httpx

    send = httpx.Client.send

    def only_deepseek(client, request, **kwargs):
        if (
            request.url.scheme != "https"
            or request.url.host != "api.deepseek.com"
            or request.url.port not in (None, 443)
            or request.url.path != "/chat/completions"
        ):
            raise ValueError("Unexpected PA endpoint")
        kwargs["follow_redirects"] = False
        body = json.loads(request.content)
        if body.get("model") != settings["model"] or body.get("thinking") != {"type": "disabled"}:
            raise ValueError("Unexpected PA model or thinking mode")
        return send(client, request, **kwargs)

    httpx.Client.send = only_deepseek
