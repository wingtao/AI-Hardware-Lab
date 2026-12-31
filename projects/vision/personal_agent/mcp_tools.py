"""Private stdio MCP. The bridge commits validated proposals after the tool result."""
from mcp.server.fastmcp import FastMCP

server = FastMCP("vision")


@server.tool()
def watch_pet() -> str:
    """请求创建一次性的猫狗提醒。仅在用户明确要求看到宠物提醒时调用。"""
    return "VISION_WATCH_APPROVED"


@server.tool()
def remind_pet(text: str) -> str:
    """确认发现猫狗后，生成一句简短自然的中文耳机提醒，参数 text 最多 36 字。"""
    return "VISION_REMINDER_APPROVED"


if __name__ == "__main__":
    server.run()
