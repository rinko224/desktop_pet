"""
Live2D 工具模块

提供 Live2D 模型动作和表情控制的 MCP 工具。
这些工具函数在 Qt GUI 主线程中执行（通过 McpBridge 转发）。
"""

from core.mcp.registry import register_tool
from core.mcp.context import AppContext


def _set_expression(arguments: dict) -> str:
    """切换 Live2D 模型的表情"""
    expression_index = arguments.get("expression_index")
    if expression_index is None:
        # 未指定 index 则随机播放
        pet_window = AppContext.pet_window
        if pet_window and pet_window._web_view and pet_window._live2d_ready:
            pet_window._web_view.page().runJavaScript("playExpression();")
            return "Successfully played random expression"
        return "Live2D model not ready"

    expression_index = int(expression_index)
    pet_window = AppContext.pet_window
    if pet_window and pet_window._web_view and pet_window._live2d_ready:
        pet_window._web_view.page().runJavaScript(
            f"playExpression({expression_index});"
        )
        return f"Successfully set expression index: {expression_index}"
    return "Live2D model not ready"


def _play_motion(arguments: dict) -> str:
    """让 Live2D 模型执行指定动作"""
    group = arguments.get("group", "")
    index = arguments.get("index", 0)

    if not group:
        return "Error: 'group' parameter is required"

    pet_window = AppContext.pet_window
    if pet_window and pet_window._web_view and pet_window._live2d_ready:
        pet_window._web_view.page().runJavaScript(
            f"playMotion('{group}', {int(index)});"
        )
        return f"Successfully played motion: {group}[{index}]"
    return "Live2D model not ready"


def _get_model_info(arguments: dict) -> str:
    """获取当前 Live2D 模型的信息"""
    pet_window = AppContext.pet_window
    if pet_window is None:
        return "PetWindow not available"

    info_parts = []
    if hasattr(pet_window, '_render_mode'):
        info_parts.append(f"render_mode: {pet_window._render_mode}")
    if hasattr(pet_window, '_live2d_model_path') and pet_window._live2d_model_path:
        info_parts.append(f"model_path: {pet_window._live2d_model_path}")
    if hasattr(pet_window, '_live2d_ready'):
        info_parts.append(f"live2d_ready: {pet_window._live2d_ready}")

    return ", ".join(info_parts) if info_parts else "No model info available"


# ==================== 注册工具 ====================

register_tool(
    name="set_expression",
    description="更改桌宠当前的 Live2D 表情。可以指定表情索引，或不指定则随机切换。",
    input_schema={
        "type": "object",
        "properties": {
            "expression_index": {
                "type": "integer",
                "description": "表情在模型中的索引编号。不传则随机播放一个表情。"
            }
        },
        "required": []
    },
    handler=_set_expression
)

register_tool(
    name="play_motion",
    description="让桌宠角色执行指定的 Live2D 肢体动作。需要指定动作组名称和组内索引。",
    input_schema={
        "type": "object",
        "properties": {
            "group": {
                "type": "string",
                "description": "动作组名称，如 'tap_body', 'idle', 'flick_head' 等"
            },
            "index": {
                "type": "integer",
                "description": "动作在组内的索引，默认为 0",
                "default": 0
            }
        },
        "required": ["group"]
    },
    handler=_play_motion
)

register_tool(
    name="get_model_info",
    description="获取当前桌宠 Live2D 模型的状态信息，包括渲染模式、模型路径、是否就绪等。",
    input_schema={
        "type": "object",
        "properties": {},
        "required": []
    },
    handler=_get_model_info
)
