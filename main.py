import os
import sys
import time
import atexit
import urllib.request

# 确保工作目录始终为项目根目录，兼容从桌面快捷方式或任意目录启动
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(_PROJECT_ROOT)

# 在 pythonw.exe 无控制台模式下，sys.stdout / sys.stderr 为 None，
# 重定向到 app.log，避免 uvicorn 等库调用 isatty() 时崩溃，并方便排查日志
if sys.stdout is None or sys.stderr is None:
    _log_stream = open(os.path.join(_PROJECT_ROOT, "app.log"), "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log_stream
    if sys.stderr is None:
        sys.stderr = _log_stream

# 必须在 PySide2 之前导入 onnxruntime，否则 PySide2 (shiboken) 的 import hook 会导致 DLL 初始化失败
try:
    import onnxruntime
except ImportError:
    pass

from core.backend_manager import (
    load_dotenv, ensure_backend, shutdown_backend, restart_backend
)

# 在模块导入阶段就加载 .env，确保后续所有代码都能读到
load_dotenv()

from PySide2.QtWidgets import QApplication
from PySide2.QtCore import Qt, QCoreApplication, QThread, Signal
from ui.SplashScreen import SplashScreen


class StartupWorker(QThread):
    """在后台线程启动 MCP Server 与 Java 后端，避免阻塞启动动画"""
    status_changed = Signal(str)
    finished = Signal()

    def run(self):
        # 1. 启动并等待 Python MCP Server 就绪
        self.status_changed.emit("正在启动本地 MCP 服务")
        from core.mcp.server import start_mcp_server
        start_mcp_server()

        print("[info] 正在等待 Python MCP Server 就绪...")
        for _ in range(20):
            time.sleep(0.5)
            try:
                urllib.request.urlopen("http://127.0.0.1:19999/health", timeout=0.5)
                print("[info] Python MCP Server 已就绪")
                break
            except Exception:
                continue
        else:
            print("[warn] Python MCP Server 启动超时，Java 后端连接可能会失败")

        # 2. 启动并检测 Java 后端
        ensure_backend(progress_callback=self.status_changed.emit)
        self.finished.emit()


if __name__ == '__main__':
    # 必须在创建 QApplication 前设置 OpenGL 上下文共享，否则 WebEngine 的 WebGL 会初始化失败
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    # 1. 创建 QApplication 并立即展示加载动画
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.aboutToQuit.connect(shutdown_backend)
    atexit.register(shutdown_backend)

    splash = SplashScreen()
    splash.show()
    app.processEvents()

    # 持有主窗口引用，防止局部作用域回收
    _holder = {}

    def _on_services_ready():
        splash.set_status("正在加载桌宠界面", 90)
        app.processEvents()

        from ui.PetWindow import PetWindow
        window = PetWindow()
        _holder["window"] = window
        window.show()

        from core.mcp.context import AppContext
        AppContext.init(window)

        splash.finish_and_close()

    # 2. 后台异步启动本地服务
    startup_worker = StartupWorker()
    startup_worker.status_changed.connect(lambda msg: splash.set_status(msg))
    startup_worker.finished.connect(_on_services_ready)
    startup_worker.start()

    sys.exit(app.exec_())
