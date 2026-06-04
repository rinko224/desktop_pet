import sys
import os
import time
import atexit
import subprocess
import urllib.request

# 必须在 PySide2 之前导入 onnxruntime，否则 PySide2 (shiboken) 的 import hook 会导致 DLL 初始化失败
try:
    import onnxruntime
except ImportError:
    pass

from PySide2.QtWidgets import QApplication
from ui.PetWindow import PetWindow

_backend_process = None


def load_dotenv(override=False):
    """
    从项目根目录的 .env 文件中读取环境变量并注入 os.environ。
    如果 override=True，则无论系统环境变量中是否已存在该键，都会使用 .env 中的值进行覆盖。
    如果 override=False（默认），则仅在对应环境变量尚未设置时才注入（系统环境变量优先）。
    不依赖第三方库，纯标准库实现。
    """
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        print("[info] 未找到 .env 文件，跳过本地配置加载")
        return

    loaded = 0
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            # 跳过空行和注释
            if not line or line.startswith("#"):
                continue
            # 解析 KEY=VALUE
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            # 去除首尾引号（支持 KEY="value" 和 KEY='value'）
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            
            # 注入环境变量
            if override or key not in os.environ:
                os.environ[key] = value
                loaded += 1

    print(f"[info] 已从 .env 加载/更新 {loaded} 个环境变量")


# 在模块导入阶段就加载 .env，确保后续所有代码都能读到
load_dotenv()



def ensure_backend():
    """检查并尝试启动Java后端"""
    global _backend_process
    try:
        urllib.request.urlopen("http://127.0.0.1:8080/api/config/user", timeout=1)
        print("[info] Java后端已运行")
        return True
    except Exception:
        # 尝试启动Java后端
        jar_path = os.path.join(os.path.dirname(__file__), "java-backend", "target", "backend-1.0.0.jar")
        if os.path.exists(jar_path):
            print("[info] 正在启动Java后端...")
            log_file = open("backend.log", "a", encoding="utf-8")
            # 注意：不传 --spring.ai.mcp.client.enabled=true
            # Spring AI MCP Client 自动配置在连接失败时会导致整个 ApplicationContext 崩溃，
            # 所以先用默认值（false）启动，保证后端可靠启动。
            # MCP 工具功能暂时禁用，聊天功能不受影响。
            _backend_process = subprocess.Popen(
                ["java", "-jar", jar_path],
                cwd=os.path.dirname(__file__),
                stdout=log_file,
                stderr=log_file,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            log_file.close()
            # 等待后端启动
            for i in range(30):
                time.sleep(0.5)
                try:
                    urllib.request.urlopen("http://127.0.0.1:8080/api/config/user", timeout=1)
                    print(f"[info] Java后端启动成功（耗时约 {(i+1)*0.5:.1f}s）")
                    return True
                except Exception:
                    if (i + 1) % 10 == 0:
                        print(f"[info] 等待Java后端启动... ({(i+1)*0.5:.0f}s)")
                    continue
            print("[warn] Java后端启动超时，部分功能可能不可用")
            return False
        else:
            print("[warn] 未找到Java后端jar包，请先编译: cd java-backend && mvn package")
            return False


def shutdown_backend():
    """关闭由本进程启动的Java后端"""
    global _backend_process
    if _backend_process is not None:
        print("[info] 正在关闭Java后端...")
        _backend_process.terminate()
        try:
            _backend_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _backend_process.kill()
            _backend_process.wait()
        _backend_process = None
        print("[info] Java后端已关闭")

def restart_backend():
    """重启Java后端"""
    print("[info] 准备重启Java后端...")
    shutdown_backend()
    # 强制重新加载环境变量
    load_dotenv(override=True)
    # 重启 Java 后端
    import threading
    def _restart():
        time.sleep(1) # 稍微等待一下确保端口释放
        ensure_backend()
    threading.Thread(target=_restart).start()

if __name__ == '__main__':
    from PySide2.QtCore import Qt, QCoreApplication
    # 必须在创建 QApplication 前设置 OpenGL 上下文共享，否则 WebEngine 的 WebGL 会初始化失败
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    # 1. 创建 QApplication (用于实例化 QObject 以及后续 GUI 窗口)
    app = QApplication(sys.argv)

    # 2. 启动 MCP Server (在后台 daemon 线程中启动并监听 19999 端口)
    # 此时 AppContext 还没初始化，但 FastMCP 启动并不依赖 AppContext 实例，
    # 只要在实际接收并执行工具调用前完成 AppContext.init(window) 即可。
    from core.mcp.server import start_mcp_server
    start_mcp_server()

    # 等待 Python MCP Server 真正启动并就绪（监听 19999 端口）
    print("[info] 正在等待 Python MCP Server 就绪...")
    for _ in range(20):  # 最多等待 10 秒
        time.sleep(0.5)
        try:
            urllib.request.urlopen("http://127.0.0.1:19999/health", timeout=0.5)
            print("[info] Python MCP Server 已就绪")
            break
        except Exception:
            continue
    else:
        print("[warn] Python MCP Server 启动超时，Java 后端连接可能会失败")

    # 3. 启动并检测 Java 后端
    # Java 启动时会自动连接 127.0.0.1:19999，此时 Python MCP Server 已在监听，可成功连接
    ensure_backend()

    app.setQuitOnLastWindowClosed(False)
    app.aboutToQuit.connect(shutdown_backend)
    atexit.register(shutdown_backend)

    # 4. 创建并展示桌宠窗口，初始化上下文
    window = PetWindow()
    window.show()

    from core.mcp.context import AppContext
    AppContext.init(window)

    sys.exit(app.exec_())
