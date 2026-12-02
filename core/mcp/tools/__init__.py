"""
MCP 工具模块自动导入

导入所有工具子模块，触发各模块中的 register_tool() 调用，
从而将工具处理函数注册到 TOOL_REGISTRY 中。
"""

from core.mcp.tools import live2d_tools  # noqa: F401
from core.mcp.tools import ui_tools      # noqa: F401
from core.mcp.tools import system_tools  # noqa: F401
