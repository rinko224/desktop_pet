"""
跨线程桥接器 (MCP Bridge)

MCP Server 运行在后台 asyncio 线程中，而 Live2D 渲染、Qt UI 操作
必须在 GUI 主线程中执行。本模块通过 Qt 信号机制 + Queue 同步，
将工具调用安全地从 MCP 线程转发到 GUI 主线程并等待结果。

流程:
  1. MCP call_tool handler（后台线程）创建 Queue，发射 sig_execute 信号
  2. Qt 主线程 slot _on_execute 被触发，查 TOOL_REGISTRY 执行工具函数
  3. 执行结果通过 Queue 回传给等待中的 MCP handler
"""

import traceback
from PySide2.QtCore import QObject, Signal, Qt


class McpBridge(QObject):
    """
    跨线程桥接器 — 单信号通用分发

    信号参数:
      - tool_name (str): 工具名称
      - arguments (object): 工具参数字典
      - result_queue (object): queue.Queue 用于同步回传结果
    """

    # 使用 object 类型以兼容 dict 和 Queue
    sig_execute = Signal(str, object, object)

    def __init__(self):
        super().__init__()
        # QueuedConnection 确保 slot 在主线程事件循环中执行
        self.sig_execute.connect(self._on_execute, Qt.QueuedConnection)

    def _on_execute(self, tool_name: str, arguments: dict, result_queue):
        """
        Qt 主线程中执行工具函数。
        从 TOOL_REGISTRY 查找处理器，执行后将 (success, result) 放入 Queue。
        """
        from core.mcp.registry import TOOL_REGISTRY

        try:
            handler = TOOL_REGISTRY.get(tool_name)
            if handler is None:
                result_queue.put((False, f"Unknown tool: {tool_name}"))
                return

            result = handler(arguments)
            result_queue.put((True, result))

        except Exception as e:
            err = f"Tool execution error [{tool_name}]: {e}\n{traceback.format_exc()}"
            print(f"[MCP Bridge] {err}")
            result_queue.put((False, str(e)))


# 全局单例 — 在 server.py 和各工具模块中使用
mcp_bridge = McpBridge()
