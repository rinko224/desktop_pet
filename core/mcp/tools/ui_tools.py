"""
UI 工具模块

提供聊天窗口 UI 操作的 MCP 工具，如发送表情贴纸到聊天窗口。
这些工具函数在 Qt GUI 主线程中执行（通过 McpBridge 转发）。
"""

from pathlib import Path
from core.mcp.registry import register_tool
from core.mcp.context import AppContext


# 可用的情绪表情映射
EMOTION_STICKER_MAP = {
    "anger": "resource/emoji/anger/anger.png",
    "joy": "resource/emoji/joy/joy.png",
    "sad": "resource/emoji/sad/sad.png",
    "fear": "resource/emoji/fear/fear.png",
    "surprise": "resource/emoji/surprise/surprise.png",
}


def _send_sticker(arguments: dict) -> str:
    """在聊天窗口中发送一个表情贴纸"""
    emotion = arguments.get("emotion", "")
    if not emotion:
        return "Error: 'emotion' parameter is required"

    image_path = EMOTION_STICKER_MAP.get(emotion)
    if not image_path:
        available = ", ".join(EMOTION_STICKER_MAP.keys())
        return f"Error: Unknown emotion '{emotion}'. Available: {available}"

    if not Path(image_path).exists():
        return f"Error: Sticker image not found: {image_path}"

    chat_dialog = AppContext.chat_dialog
    if chat_dialog is None:
        # 聊天窗口未打开，仅记录
        return f"Chat dialog not open, but emotion '{emotion}' noted"

    # 在聊天窗口中展示表情图片
    chat_dialog.emit_emotion_image(image_path)
    return f"Successfully sent sticker: {emotion}"


# ==================== 注册工具 ====================

register_tool(
    name="send_sticker",
    description="在聊天窗口中发送一个情绪表情贴纸。可选的情绪类型有: anger, joy, sad, fear, surprise。",
    input_schema={
        "type": "object",
        "properties": {
            "emotion": {
                "type": "string",
                "enum": ["anger", "joy", "sad", "fear", "surprise"],
                "description": "要发送的情绪表情类型"
            }
        },
        "required": ["emotion"]
    },
    handler=_send_sticker
)
