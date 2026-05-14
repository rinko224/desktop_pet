"""
Live2D 模型管理器
负责：
1. 扫描用户选择的目录，查找 Live2D 模型配置文件
2. 启动本地 HTTP 文件服务器，为 WebEngine 渲染器提供模型资源
3. 提供模型 URL 供前端加载
"""

import os
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from functools import partial


class _CORSHandler(SimpleHTTPRequestHandler):
    """带 CORS 头的静态文件服务器，用于本地 Live2D 模型文件服务"""

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        # 静默日志，避免刷屏
        pass


class Live2DModelServer:
    """本地 HTTP 服务器，用于向 WebEngine 提供 Live2D 模型文件"""

    def __init__(self):
        self._server = None
        self._thread = None
        self._port = 0
        self._model_dir = None

    @property
    def port(self):
        return self._port

    @property
    def is_running(self):
        return self._server is not None

    def start(self, model_dir):
        """启动文件服务器，服务指定目录下的文件"""
        self.stop()
        self._model_dir = os.path.abspath(model_dir)

        handler = partial(_CORSHandler, directory=self._model_dir)
        self._server = HTTPServer(('127.0.0.1', 0), handler)
        self._port = self._server.server_address[1]

        self._thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True
        )
        self._thread.start()
        print(f"[info] Live2D 文件服务器已启动: http://127.0.0.1:{self._port}")

    def stop(self):
        """停止文件服务器"""
        if self._server:
            self._server.shutdown()
            self._server = None
            self._thread = None
            self._port = 0
            print("[info] Live2D 文件服务器已停止")

    def get_url(self, relative_path):
        """获取模型文件的 HTTP URL"""
        # 将反斜杠替换为正斜杠（Windows 路径兼容）
        relative_path = relative_path.replace('\\', '/')
        return f"http://127.0.0.1:{self._port}/{relative_path}"


class Live2DManager:
    """
    Live2D 模型管理器
    用法:
        manager = Live2DManager()
        model_url = manager.load_model("path/to/model_folder")
        # 将 model_url 传给 WebEngine 中的 JS loadModel() 函数
    """

    def __init__(self):
        self.server = Live2DModelServer()
        self.model_dir = None
        self.model_json_name = None

    def load_model(self, model_dir):
        """
        加载指定目录下的 Live2D 模型
        :param model_dir: 模型文件夹路径（包含 .model3.json 或 .model.json）
        :return: 模型的 HTTP URL
        :raises FileNotFoundError: 目录不存在或找不到模型文件
        """
        model_dir = os.path.abspath(model_dir)
        if not os.path.isdir(model_dir):
            raise FileNotFoundError(f"模型目录不存在: {model_dir}")

        # 查找模型配置文件
        model_json = self._find_model_json(model_dir)
        if not model_json:
            raise FileNotFoundError(
                f"在目录中未找到 Live2D 模型文件 (.model3.json 或 .model.json): {model_dir}"
            )

        self.model_dir = model_dir
        self.model_json_name = model_json

        # 启动/重启文件服务器
        self.server.start(model_dir)

        url = self.get_model_url()
        print(f"[info] Live2D 模型已准备: {url}")
        return url

    def get_model_url(self):
        """获取当前模型的 HTTP URL"""
        if self.model_json_name and self.server.port:
            return self.server.get_url(self.model_json_name)
        return None

    @staticmethod
    def _find_model_json(model_dir):
        """
        在目录中查找 Live2D 模型配置文件
        优先级: .model3.json (Cubism 4) > .model.json (Cubism 2)
        """
        model3_files = []
        model2_files = []

        for f in os.listdir(model_dir):
            lower = f.lower()
            if lower.endswith('.model3.json'):
                model3_files.append(f)
            elif lower.endswith('.model.json'):
                model2_files.append(f)

        # 优先返回 Cubism 4 模型
        if model3_files:
            return model3_files[0]
        if model2_files:
            return model2_files[0]
        return None

    @staticmethod
    def validate_model_dir(model_dir):
        """
        验证目录是否包含有效的 Live2D 模型
        :return: (is_valid, model_json_name, model_version)
        """
        if not os.path.isdir(model_dir):
            return False, None, None

        for f in os.listdir(model_dir):
            if f.lower().endswith('.model3.json'):
                return True, f, "Cubism 4"
            elif f.lower().endswith('.model.json'):
                return True, f, "Cubism 2"

        return False, None, None

    def stop(self):
        """停止服务器并清理资源"""
        self.server.stop()
