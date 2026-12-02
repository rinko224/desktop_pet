from PySide2.QtWidgets import (
    QWidget, QLabel, QStackedWidget, QSizePolicy, QInputDialog,
    QVBoxLayout, QApplication, QSystemTrayIcon, QMenu, QAction
)
from PySide2.QtUiTools import QUiLoader
from PySide2.QtCore import QFile, Qt, QThread, Signal, QUrl, QEvent
from PySide2.QtGui import QPixmap, QColor, QIcon
from qfluentwidgets import RoundMenu, Action, FluentIcon
from ui.SetWindow import SetWindow
from core.chat.ChatCore import ChatCore
from ui.ChatDialog import ChatDialog
from core.LiveSD.Live import LiveSDManager
from core.Live2D.Live2DManager import Live2DManager
from core.util.picture_deal import pil_to_pixmap
from core.config import config
from core.backend_manager import restart_backend
from pathlib import Path
import os


loader = QUiLoader()
CACHE_PATH = Path("resource/display/cache.png")

# 渲染模式常量
RENDER_MODE_LIVESD = "livesd"
RENDER_MODE_LIVE2D = "live2d"


class LoadImageThread(QThread):
    """后台线程加载图片，避免卡顿"""
    finished = Signal(object)  # 加载完成的信号，传递 pixmap
    error = Signal(str)  # 错误信号

    def __init__(self, live_sd_manager, costume_id=None, character_id=None):
        super().__init__()
        self.live_sd_manager = live_sd_manager
        self.costume_id = costume_id
        self.character_id = character_id

    def run(self):
        try:
            if self.costume_id:
                self.live_sd_manager.gen_live(self.costume_id)
            elif self.character_id:
                self.live_sd_manager.random_live(self.character_id)
            else:
                self.live_sd_manager.random_live()
            picture = pil_to_pixmap(self.live_sd_manager.livesd)
            self.finished.emit(picture)
        except Exception as e:
            self.error.emit(str(e))


class PetWindow(QWidget):
    def __init__(self):
        super().__init__()

        ui_file = QFile("ui/views/pet_window.ui")
        ui_file.open(QFile.ReadOnly)
        self.ui = loader.load(ui_file, self)
        ui_file.close()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.ui)

        self.setting_page = SetWindow()
        self.Petlabel: QLabel = self.ui.findChild(QLabel, "Petlabel")

        self.setting_page.imageChanged.connect(self.update_picture)
        self.setting_page.sizeChanged.connect(self.update_size)
        self.setting_page.modeChanged.connect(self.on_mode_changed)
        # 连接 Live2D 相关信号
        self.setting_page.live2dModelChanged.connect(self.on_live2d_model_changed)
        self.setting_page.renderModeChanged.connect(self.on_render_mode_changed)
        # 连接 API 配置更新信号、人设切换信号与调试日志开关信号
        self.setting_page.apiConfigChanged.connect(self.on_api_config_changed)
        self.setting_page.personaChanged.connect(self.on_persona_changed)
        self.setting_page.debugLogToggled.connect(self.set_debug_log_visible)

        self.chat_core: ChatCore = ChatCore()
        self.chat_dialog: ChatDialog = None
        self.log_window = None
        self._debug_log_visible: bool = False
        self.live_sd_manager: LiveSDManager = LiveSDManager()
        self.live2d_manager: Live2DManager = Live2DManager()

        self.character_id: int = config.user_config.get("character_id", 1)
        self.current_costume_id: int = config.user_config.get("costume", 0)
        self.scale_value: int = int(config.user_config.get("scale", 100))
        self.picture: QPixmap = None
        self._is_loading: bool = False  # 图片加载标志位

        # Live2D 相关状态
        self._render_mode: str = config.user_config.get("render_mode", RENDER_MODE_LIVESD)
        self._live2d_model_path: str = config.user_config.get("live2d_model_path", "")
        self._web_view = None  # 延迟创建 QWebEngineView
        self._live2d_ready = False  # WebEngine 页面是否加载完成

        self.init_window()
        self._init_tray()

        # 根据保存的渲染模式初始化
        if self._render_mode == RENDER_MODE_LIVE2D and self._live2d_model_path:
            self._init_live2d_view()
            self.Petlabel.hide()
            self._switch_to_live2d(self._live2d_model_path)
            if self.scale_value != 100:
                self.update_size(self.scale_value)
        else:
            self._render_mode = RENDER_MODE_LIVESD
            self.init_picture()
            if self.picture and self.scale_value != 100:
                self.update_size(self.scale_value)

        # 退出时保存缓存并清理
        QApplication.instance().aboutToQuit.connect(self.save_cache)
        QApplication.instance().aboutToQuit.connect(self.live2d_manager.stop)
        QApplication.instance().aboutToQuit.connect(self._cleanup_tray)
        QApplication.instance().aboutToQuit.connect(self._cleanup_log_window)
        

    def init_window(self):
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint |
            Qt.FramelessWindowHint |
            Qt.Tool
        )

        self.setAttribute(Qt.WA_TranslucentBackground)

    # ========================
    # LiveSD 模式 (原有逻辑)
    # ========================

    def init_picture(self):
        # 优先从缓存加载
        if CACHE_PATH.exists():
            self.picture = QPixmap(str(CACHE_PATH))
            print("[info] 从缓存加载图片")
            self.Petlabel.setPixmap(self.picture)
            self.Petlabel.setAlignment(Qt.AlignCenter)
        else:
            # 没有缓存则下载，使用后台线程
            self._start_load_image(
                costume_id=self.current_costume_id if self.current_costume_id else None,
                character_id=self.character_id if not self.current_costume_id else None
            )

    def _on_image_loaded(self, picture):
        """图片加载完成回调"""
        self._is_loading = False
        self.picture = picture
        self.Petlabel.setPixmap(self.picture)
        self.Petlabel.setAlignment(Qt.AlignCenter)
        # 更新 costume_id 和 character_id（从 LiveSDManager 获取）
        self.current_costume_id = self.live_sd_manager.costume_id
        self.character_id = self.live_sd_manager.character_id
        # 保存到缓存
        self._save_to_cache()
        self._save_user_config()
        print("[info] 图片加载完成")

    def _on_image_error(self, error_msg):
        """图片加载失败回调"""
        self._is_loading = False
        print(f"[error] 图片加载失败: {error_msg}")

    def _start_load_image(self, costume_id=None, character_id=None):
        """开始加载图片（后台线程）"""
        if self._is_loading:
            print("[info] 图片正在加载中，跳过")
            return
        self._is_loading = True
        self._load_image_thread = LoadImageThread(
            self.live_sd_manager,
            costume_id=costume_id,
            character_id=character_id
        )
        self._load_image_thread.finished.connect(self._on_image_loaded)
        self._load_image_thread.error.connect(self._on_image_error)
        self._load_image_thread.start()

    def _save_to_cache(self):
        if self.live_sd_manager.livesd:
            self.live_sd_manager.livesd.save(str(CACHE_PATH))
            print("[info] 已保存缓存图片")

    def save_cache(self):
        self._save_to_cache()
        self._save_user_config()

    def _save_user_config(self):
        config.user_config["character_id"] = self.character_id
        config.user_config["costume"] = self.current_costume_id
        config.user_config["render_mode"] = self._render_mode
        config.user_config["live2d_model_path"] = self._live2d_model_path
        config.user_config["scale"] = self.scale_value
        with open("resource/config/user.json", "w", encoding="utf-8") as f:
            import json
            json.dump(config.user_config, f, ensure_ascii=False, indent=4)
        print("[info] 已保存用户配置")

    def _init_tray(self):
        """初始化系统托盘图标与菜单"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = None
            return
        self.tray_icon = QSystemTrayIcon(QIcon("resource/display/ran.ico"), self)
        self.tray_icon.setToolTip("Desktop Pet 桌宠")

        tray_menu = QMenu()
        act_toggle = QAction("显示/隐藏桌宠", self)
        act_chat = QAction("打开聊天", self)
        act_settings = QAction("桌宠设置", self)
        self.act_debug_log = QAction("调试开关（后端日志）", self)
        self.act_debug_log.setCheckable(True)
        act_quit = QAction("退出", self)

        act_toggle.triggered.connect(self.toggle_pet_visibility)
        act_chat.triggered.connect(self.open_chat)
        act_settings.triggered.connect(self.open_settings)
        self.act_debug_log.triggered.connect(self.set_debug_log_visible)
        act_quit.triggered.connect(QApplication.quit)

        tray_menu.addAction(act_toggle)
        tray_menu.addAction(act_chat)
        tray_menu.addAction(act_settings)
        tray_menu.addAction(self.act_debug_log)
        tray_menu.addSeparator()
        tray_menu.addAction(act_quit)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _cleanup_tray(self):
        if getattr(self, "tray_icon", None):
            self.tray_icon.hide()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isHidden():
                self.show()
            self.raise_()
            self.activateWindow()

    def toggle_pet_visibility(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    # ========================
    # Live2D 模式
    # ========================

    def _init_live2d_view(self):
        """延迟初始化 QWebEngineView（仅在首次切换到 Live2D 模式时创建）"""
        if self._web_view is not None:
            return

        from PySide2.QtWebEngineWidgets import QWebEngineView, QWebEnginePage

        self._web_view = QWebEngineView(self)
        self._web_view.setAttribute(Qt.WA_TranslucentBackground)

        # 设置页面背景透明
        page = self._web_view.page()
        page.setBackgroundColor(QColor(0, 0, 0, 0))

        # 加载渲染器 HTML
        renderer_path = os.path.abspath("resource/live2d_renderer/index.html")
        self._web_view.setUrl(QUrl.fromLocalFile(renderer_path))

        # 页面加载完成后的回调
        self._web_view.loadFinished.connect(self._on_live2d_page_loaded)

        # 将 web_view 添加到 UI 布局中
        ui_layout = self.ui.layout()
        ui_layout.addWidget(self._web_view)

        # 1. 解决右键菜单问题：接管 WebEngine 的默认菜单并转发
        self._web_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self._web_view.customContextMenuRequested.connect(self._show_web_context_menu)

        # 2. 解决拖拽问题：WebEngine 会吞掉鼠标事件，需要用事件过滤器在子组件层面捕获
        for child in self._web_view.children():
            child.installEventFilter(self)

        # 设置默认大小 (Live2D 模式下窗口使用固定尺寸)
        self._web_view.setFixedSize(350, 450)
        self.setFixedSize(350, 450)

        print("[info] Live2D WebEngine 视图已初始化")

    def _on_live2d_page_loaded(self, ok):
        """WebEngine 页面加载完成回调"""
        if ok:
            self._live2d_ready = True
            print("[info] Live2D 渲染页面加载完成")
            # 如果已有待加载的模型路径，立即加载
            if self._live2d_model_path and self._render_mode == RENDER_MODE_LIVE2D:
                self._load_live2d_model(self._live2d_model_path)
        else:
            print("[error] Live2D 渲染页面加载失败")

    def _load_live2d_model(self, model_dir):
        """通过 Live2DManager 加载模型并通知 JS 渲染"""
        try:
            model_url = self.live2d_manager.load_model(model_dir)
            if model_url and self._web_view and self._live2d_ready:
                js_code = f"loadModel('{model_url}');"
                self._web_view.page().runJavaScript(js_code)
                print(f"[info] 正在加载 Live2D 模型: {model_url}")
        except FileNotFoundError as e:
            print(f"[error] Live2D 模型加载失败: {e}")

    def _switch_to_live2d(self, model_dir):
        """切换到 Live2D 模式"""
        self._render_mode = RENDER_MODE_LIVE2D
        self._live2d_model_path = model_dir

        # 初始化 WebEngine（如果还没初始化）
        self._init_live2d_view()

        # 隐藏 QLabel，显示 WebView
        self.Petlabel.hide()
        self._web_view.show()

        # 调整窗口大小
        self.setFixedSize(350, 450)
        self.setMaximumSize(16777215, 16777215)  # 重置最大尺寸限制

        # 加载模型（如果页面已就绪）
        if self._live2d_ready:
            self._load_live2d_model(model_dir)
        # 否则会在 _on_live2d_page_loaded 中自动加载

        self._save_user_config()
        print("[info] 已切换到 Live2D 模式")

    def _switch_to_livesd(self):
        """切换回 LiveSD 模式"""
        self._render_mode = RENDER_MODE_LIVESD

        # 隐藏 WebView，显示 QLabel
        if self._web_view:
            self._web_view.hide()
        self.Petlabel.show()

        # 停止模型文件服务器
        self.live2d_manager.stop()

        # 恢复 LiveSD 图片
        self.setMaximumSize(16777215, 16777215)
        if self.picture:
            self.Petlabel.setPixmap(self.picture)
            self.Petlabel.setAlignment(Qt.AlignCenter)
        else:
            self.init_picture()

        self._save_user_config()
        print("[info] 已切换到 LiveSD 模式")

    # ========================
    # 信号处理
    # ========================

    def on_live2d_model_changed(self, model_path):
        """用户导入了新的 Live2D 模型"""
        self._switch_to_live2d(model_path)

    def on_render_mode_changed(self, mode):
        """用户切换了渲染模式"""
        if mode == RENDER_MODE_LIVE2D:
            if self._live2d_model_path:
                self._switch_to_live2d(self._live2d_model_path)
            else:
                print("[warn] 尚未导入 Live2D 模型，请先导入")
        elif mode == RENDER_MODE_LIVESD:
            self._switch_to_livesd()

    def on_api_config_changed(self):
        """用户在设置页修改了 API 配置"""
        print("[info] 收到 API 配置修改信号，准备重启 Java 后端...")
        restart_backend()

    def on_persona_changed(self, persona_name: str):
        """用户在设置页切换或导入了新人设"""
        if self.chat_dialog is not None:
            self.chat_dialog.refresh_persona_header()

    # ========================
    # 通用交互
    # ========================

    def open_settings(self):
        self.setting_page.resize(500, 600)
        self.setting_page.show()
        self.setting_page.raise_()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.open_chat()
            event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos_active = True
            self._drag_pos = event.globalPos() - self.pos()
            event.accept()
    
    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def contextMenuEvent(self, event):
        menu = RoundMenu(parent=self)

        settings_action = Action(FluentIcon.SETTING, "设置", self)
        chat_action = Action(FluentIcon.CHAT, "聊天", self)
        debug_text = "关闭调试日志" if self._debug_log_visible else "开启调试日志"
        debug_action = Action(FluentIcon.COMMAND_PROMPT, debug_text, self)
        hide_action = Action(FluentIcon.HIDE, "隐藏到托盘", self)
        exit_action = Action(FluentIcon.CLOSE, "退出", self)

        menu.addAction(settings_action)
        menu.addAction(chat_action)
        menu.addAction(debug_action)
        menu.addAction(hide_action)
        menu.addSeparator()
        menu.addAction(exit_action)

        # 连接信号
        settings_action.triggered.connect(self.open_settings)
        chat_action.triggered.connect(self.open_chat)
        debug_action.triggered.connect(self.toggle_debug_log)
        hide_action.triggered.connect(self.hide)
        exit_action.triggered.connect(QApplication.quit)

        menu.exec_(event.globalPos())

    def _show_web_context_menu(self, pos):
        """将 Web 视图的右键请求转发给主窗口的 contextMenuEvent"""
        class DummyEvent:
            def __init__(self, global_pos):
                self._global_pos = global_pos
            def globalPos(self):
                return self._global_pos
        
        global_pos = self._web_view.mapToGlobal(pos)
        self.contextMenuEvent(DummyEvent(global_pos))

    def eventFilter(self, obj, event):
        """事件过滤器：在不阻止网页自身交互的前提下，实现窗口拖拽"""
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._drag_pos_active = True
            self._drag_pos = event.globalPos() - self.pos()
        elif event.type() == QEvent.MouseMove and event.buttons() == Qt.LeftButton:
            if getattr(self, '_drag_pos_active', False):
                self.move(event.globalPos() - self._drag_pos)
        elif event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._drag_pos_active = False
            
        return super().eventFilter(obj, event)

    def open_chat(self):
        if self.chat_dialog is not None and self.chat_dialog.isVisible():
            self.chat_dialog.set_debug_log_active(self._debug_log_visible)
            self.chat_dialog.showNormal()
            self.chat_dialog.raise_()
            self.chat_dialog.activateWindow()
            return
        self.chat_dialog = ChatDialog(self.chat_core)
        self.chat_dialog.debugLogToggleRequested.connect(self.toggle_debug_log)
        self.chat_dialog.set_debug_log_active(self._debug_log_visible)
        if CACHE_PATH.exists():
            self.chat_dialog.pet_avatar_path = str(CACHE_PATH)
        self.chat_dialog.show()
        self.chat_dialog.raise_()
        self.chat_dialog.activateWindow()

    def toggle_debug_log(self):
        """切换后端调试日志窗口的开启与关闭"""
        self.set_debug_log_visible(not self._debug_log_visible)

    def set_debug_log_visible(self, visible: bool):
        """打开或关闭后端调试日志窗口并同步所有开关状态"""
        visible = bool(visible)
        if visible:
            if self.log_window is None:
                from ui.BackendLogWindow import BackendLogWindow
                self.log_window = BackendLogWindow()
                self.log_window.visibilityChanged.connect(self._on_debug_log_visibility_changed)
            self.log_window.showNormal()
            self.log_window.show()
            self.log_window.raise_()
            self.log_window.activateWindow()
        else:
            if self.log_window is not None and self.log_window.isVisible():
                self.log_window.close()
        self._sync_debug_switch_state(visible)

    def _on_debug_log_visibility_changed(self, visible: bool):
        self._sync_debug_switch_state(visible)

    def _sync_debug_switch_state(self, visible: bool):
        self._debug_log_visible = bool(visible)
        self.setting_page.set_debug_log_checked(self._debug_log_visible)
        if getattr(self, "act_debug_log", None) is not None:
            self.act_debug_log.blockSignals(True)
            self.act_debug_log.setChecked(self._debug_log_visible)
            self.act_debug_log.blockSignals(False)
        if self.chat_dialog is not None:
            self.chat_dialog.set_debug_log_active(self._debug_log_visible)

    def _cleanup_log_window(self):
        if self.log_window is not None:
            self.log_window.stop_watching(wait_workers=True)
            self.log_window.close()

    def update_picture(self, costume_id):
        self.current_costume_id = costume_id
        # 使用后台线程加载图片
        self._start_load_image(costume_id=costume_id)

    def update_size(self, value):
        self.scale_value = int(value)
        ratio = value / 100.0

        if self._render_mode == RENDER_MODE_LIVE2D and self._web_view:
            # Live2D 模式：调整窗口和 WebView 尺寸
            base_w, base_h = 350, 450
            new_w = int(base_w * ratio)
            new_h = int(base_h * ratio)
            self._web_view.setFixedSize(new_w, new_h)
            self.setFixedSize(new_w, new_h)
            # 通知 JS 重新适配模型
            if self._live2d_ready:
                self._web_view.page().runJavaScript("fitModel();")
        else:
            # LiveSD 模式：避免图片尚未加载完成时空指针异常
            if self.picture is None or self.picture.isNull():
                return
            new_picture = self.picture.scaled(
                self.picture.size() * ratio,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            self.Petlabel.setPixmap(new_picture)
            self.Petlabel.adjustSize()
            self.setFixedSize(new_picture.size())

    def on_mode_changed(self, mode, character_id):
        self.character_id = character_id
        if mode == SetWindow.MODE_MANUAL:
            # 手动模式保持当前图片不变，等待用户选择
            pass
        elif mode == SetWindow.MODE_CHAR_RANDOM:
            # 指定角色随机衣服
            self._start_load_image(character_id=character_id)
        elif mode == SetWindow.MODE_ALL_RANDOM:
            # 全部随机
            self._start_load_image()
