"""
Java 后端进程与 .env 环境变量生命周期管理

独立于 main.py，避免 main.py 作为 __main__ 启动后被其他模块
`import main` 造成模块双份加载、`_backend_process` 状态丢失的问题。
"""

import os
import sys
import time
import threading
import subprocess
import urllib.request

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_LOG_PATH = os.path.join(PROJECT_ROOT, "backend.log")
APP_LOG_PATH = os.path.join(PROJECT_ROOT, "app.log")
BACKEND_HEALTH_URL = "http://127.0.0.1:8080/api/config/user"
_backend_process = None
_process_lock = threading.Lock()


def load_dotenv(override: bool = False):
    """
    从项目根目录的 .env 文件中读取环境变量并注入 os.environ。
    """
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if not os.path.exists(env_path):
        print("[info] 未找到 .env 文件，跳过本地配置加载")
        return

    loaded = 0
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]

            if override or key not in os.environ:
                os.environ[key] = value
                loaded += 1

    print(f"[info] 已从 .env 加载/更新 {loaded} 个环境变量")


def check_backend_health(timeout: float = 1.0) -> bool:
    """检查 Java 后端健康端点是否可达"""
    try:
        urllib.request.urlopen(BACKEND_HEALTH_URL, timeout=timeout)
        return True
    except Exception:
        return False


def is_backend_managed_running() -> bool:
    """判断由本进程拉起的 Java 后端子进程是否仍在运行"""
    with _process_lock:
        return _backend_process is not None and _backend_process.poll() is None


def ensure_backend(progress_callback=None) -> bool:
    """检查并尝试启动 Java 后端"""
    global _backend_process
    try:
        urllib.request.urlopen(BACKEND_HEALTH_URL, timeout=1)
        print("[info] Java后端已运行")
        if progress_callback:
            progress_callback("Java 后端已就绪")
        return True
    except Exception:
        jar_path = os.path.join(PROJECT_ROOT, "java-backend", "target", "backend-1.0.0.jar")
        if not os.path.exists(jar_path):
            print("[warn] 未找到Java后端jar包，请先编译: cd java-backend && mvn package")
            if progress_callback:
                progress_callback("未找到后端 jar 包，仅启动前端")
            return False

        print("[info] 正在启动Java后端...")
        if progress_callback:
            progress_callback("正在启动 Java 后端服务")
        with _process_lock:
            log_file = open(BACKEND_LOG_PATH, "a", encoding="utf-8")
            _backend_process = subprocess.Popen(
                ["java", "-jar", jar_path],
                cwd=PROJECT_ROOT,
                stdout=log_file,
                stderr=log_file,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            log_file.close()

        for i in range(30):
            time.sleep(0.5)
            elapsed = (i + 1) * 0.5
            try:
                urllib.request.urlopen(BACKEND_HEALTH_URL, timeout=1)
                print(f"[info] Java后端启动成功（耗时约 {elapsed:.1f}s）")
                if progress_callback:
                    progress_callback(f"Java 后端启动成功 ({elapsed:.1f}s)")
                return True
            except Exception:
                if (i + 1) % 2 == 0 and progress_callback:
                    progress_callback(f"正在启动 Java 后端服务 ({elapsed:.0f}s)")
                if (i + 1) % 10 == 0:
                    print(f"[info] 等待Java后端启动... ({elapsed:.0f}s)")
                continue
        print("[warn] Java后端启动超时，部分功能可能不可用")
        if progress_callback:
            progress_callback("Java 后端启动超时，继续打开界面")
        return False


def shutdown_backend():
    """关闭由本进程启动的 Java 后端"""
    global _backend_process
    with _process_lock:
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
    """重新加载 .env 并在后台线程重启 Java 后端"""
    print("[info] 准备重启Java后端...")
    shutdown_backend()
    load_dotenv(override=True)

    def _restart():
        time.sleep(1)
        ensure_backend()

    threading.Thread(target=_restart, daemon=True).start()
