"""
工具路由注册表 (Tool Registry)

集中管理所有 MCP 工具的定义和处理函数映射。
工具模块通过 register_tool() 注册到全局字典中。
server.py 使用 TOOL_DEFINITIONS 向 MCP Client 声明可用工具列表。
"""

from typing import Callable, Dict, List, Any


# 工具处理函数注册表: { tool_name: handler_function }
TOOL_REGISTRY: Dict[str, Callable[[dict], Any]] = {}

# 工具定义列表 (MCP JSON Schema 格式)
TOOL_DEFINITIONS: List[dict] = []


def register_tool(name: str, description: str, input_schema: dict, handler: Callable[[dict], Any]):
    """
    注册一个 MCP 工具。

    Args:
        name: 工具名称 (全局唯一，如 "set_expression")
        description: 工具描述 (供 LLM 理解工具用途)
        input_schema: JSON Schema 格式的输入参数定义
        handler: 工具执行函数，接收 dict 参数，返回结果字符串
    """
    if name in TOOL_REGISTRY:
        print(f"[MCP Registry] 警告: 工具 '{name}' 重复注册，将覆盖旧定义")

    TOOL_REGISTRY[name] = handler
    TOOL_DEFINITIONS.append({
        "name": name,
        "description": description,
        "inputSchema": input_schema,
    })
    print(f"[MCP Registry] 已注册工具: {name}")
