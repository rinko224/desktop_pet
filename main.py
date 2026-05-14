import sys
import os
import time
import atexit
import subprocess
import urllib.request

from PySide2.QtWidgets import QApplication
from ui.PetWindow import PetWindow

_backend_process = None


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
            _backend_process = subprocess.Popen(
                ["java", "-jar", jar_path],
                cwd=os.path.dirname(__file__),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            # 等待后端启动
            for i in range(30):
                time.sleep(0.5)
                try:
                    urllib.request.urlopen("http://127.0.0.1:8080/api/config/user", timeout=1)
                    print("[info] Java后端启动成功")
                    return True
                except Exception:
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


if __name__ == '__main__':
    from PySide2.QtCore import Qt, QCoreApplication
    # 必须在创建 QApplication 前设置 OpenGL 上下文共享，否则 WebEngine 的 WebGL 会初始化失败
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    ensure_backend()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.aboutToQuit.connect(shutdown_backend)
    atexit.register(shutdown_backend)
    window = PetWindow()
    window.show()
    sys.exit(app.exec_())
