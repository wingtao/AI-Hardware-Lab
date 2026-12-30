"""Wire formats for one provider connection. Never switch providers on failure."""
import base64
import json
import os
import re
import uuid

import numpy as np
import soxr

INSTRUCTIONS = "用简明中文语音回答。每次提问优先依据最新图片。看不清就说明，不猜测。用户说停时停止讲解。"


def encoded(data):
    return base64.b64encode(data).decode("ascii")


class Qwen:
    endpoint = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
    default_model = "qwen3.5-omni-flash-realtime"
    key_name = "DASHSCOPE_API_KEY"
    audio_delta = "response.audio.delta"

    def __init__(self):
        workspace = os.environ.get("DASHSCOPE_WORKSPACE_ID")
        if workspace is not None:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,61}[a-z0-9]", workspace):
                raise ValueError("Invalid Beijing DashScope workspace ID")
            self.endpoint = f"wss://{workspace}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
        # One filter per conversation, preserving phase across 40 ms Android packets.
        self.stream = soxr.ResampleStream(24000, 16000, 1, dtype="int16", quality="LQ")

    @staticmethod
    def event(kind, **fields):
        return json.dumps({"event_id": "event_" + uuid.uuid4().hex, "type": kind, **fields})

    def setup(self):
        return self.event("session.update", session={
            "modalities": ["audio", "text"],
            "instructions": INSTRUCTIONS,
            "audio": {
                "input": {"format": {"type": "pcm", "sample_rate": 16000}},
                "output": {"format": {"type": "pcm", "sample_rate": 24000}},
            },
            "turn_detection": {"type": "server_vad", "threshold": 0.2,
                               "prefix_padding_ms": 300, "silence_duration_ms": 800},
        })

    def audio(self, pcm):
        samples = self.stream.resample_chunk(np.frombuffer(pcm, dtype="<i2"))
        if samples.size:
            return self.event("input_audio_buffer.append", audio=encoded(samples.tobytes()))
        return None

    def image(self, jpeg):
        return self.event("input_image_buffer.append", image=encoded(jpeg))


class OpenAI:
    endpoint = "wss://api.openai.com/v1/realtime"
    default_model = "gpt-realtime-2.1-mini"
    key_name = "OPENAI_API_KEY"
    audio_delta = "response.output_audio.delta"

    def setup(self):
        return json.dumps({"type": "session.update", "session": {
            "type": "realtime", "output_modalities": ["audio"], "instructions": INSTRUCTIONS,
            "audio": {"input": {"turn_detection": {
                "type": "server_vad", "create_response": True, "interrupt_response": True
            }}}
        }})

    def audio(self, pcm):
        return json.dumps({"type": "input_audio_buffer.append", "audio": encoded(pcm)})

    def image(self, jpeg):
        return json.dumps({
            "type": "conversation.item.create",
            "item": {"type": "message", "role": "user", "content": [
                {"type": "input_image", "image_url": "data:image/jpeg;base64," + encoded(jpeg)}
            ]}
        })


PROVIDERS = {"qwen": Qwen, "openai": OpenAI}
