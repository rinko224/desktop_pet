"""
全局应用上下文 (Application Context)

存储 PetWindow、ChatDialog、Live2DManager 等 GUI 组件引用，
供 MCP 工具函数在后台线程中安全访问。
在 main.py 中 PetWindow 创建后调用 AppContext.init(window) 完成注入。
"""


class AppContext:
    """全局 GUI 组件引用容器 — 各 MCP 工具通过此上下文访问 Qt 组件"""

    pet_window = None           # PetWindow 实例
    chat_dialog = None          # ChatDialog 实例（按需创建，可能为 None）
    live2d_manager = None       # Live2DManager 实例

    @classmethod
    def init(cls, pet_window):
        """
        在 Qt 主线程中初始化上下文。
        必须在 PetWindow 实例化之后、MCP Server 启动之前调用。
        """
        cls.pet_window = pet_window
        cls.live2d_manager = pet_window.live2d_manager
        print("[MCP] AppContext 已初始化")

    @classmethod
    def set_chat_dialog(cls, chat_dialog):
        """ChatDialog 创建/销毁时更新引用"""
        cls.chat_dialog = chat_dialog
