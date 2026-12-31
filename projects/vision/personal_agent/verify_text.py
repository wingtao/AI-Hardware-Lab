"""Paid deployment smoke check. Synthetic input only, no credentials or prompts in output."""

import asyncio
import json
from pathlib import Path
import tempfile

from runtime import Runtime
from semantic import Router, prompt
from text_model import deepseek


async def check():
    with tempfile.TemporaryDirectory() as home:
        runtime = Runtime(Path(home))
        settings = runtime.text
        if settings["provider"] != "deepseek":
            raise RuntimeError("DeepSeek provider required")
        synthetic = "Test fixture. Return a JSON object with ok set to true."
        msg = deepseek(
            settings,
            {
                "messages": [dict(role="user", content=synthetic)],
                "max_tokens": 80,
                "response_format": {"type": "json_object"},
            },
        )
        assert json.loads(msg["content"])["ok"] is True
        assert not msg.get("reasoning_content")
        print("DeepSeek JSON passed")
        msg = deepseek(
            settings,
            {
                "messages": [dict(role="user", content="Call the ping tool once.")],
                "tools": [
                    dict(
                        type="function",
                        function=dict(
                            name="ping",
                            description="Test ping",
                            parameters={"type": "object", "properties": {}},
                        ),
                    )
                ],
                "tool_choice": {"type": "function", "function": {"name": "ping"}},
                "max_tokens": 90,
            },
        )
        assert msg["tool_calls"][0]["function"]["name"] == "ping"
        print("DeepSeek tool call passed")
        router = Router(runtime)
        try:
            decision = await router.infer(prompt("看到蓝色书包叫我一声。", [], "idle"))
            assert decision["op"] == "watch" and "蓝色" in decision["target"]
            print("DeepSeek Hermes passed")
        finally:
            await router.close()


if __name__ == "__main__":
    try:
        asyncio.run(check())
    except Exception as e:
        print(type(e).__name__)
        raise SystemExit(1)
