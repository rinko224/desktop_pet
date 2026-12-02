import os
import re
from datetime import datetime
from pathlib import Path

from PySide2.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QWidget,
    QFrame, QFileDialog, QPushButton, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect, QSizeGrip, QApplication, QRubberBand
)
from PySide2.QtCore import (
    Qt, QSize, QTimer, QPropertyAnimation, QEasingCurve, QPoint, QRect, Signal
)
from PySide2.QtGui import (
    QColor, QPixmap, QPainter, QPainterPath, QIcon, QTextCursor, QPen
)
from qfluentwidgets import (
    TextEdit, SmoothScrollArea, ToolButton, FluentIcon, InfoBar, InfoBarPosition
)

from core.chat.ChatCore import ChatCore
from core.chat.ChatWorker import ChatWorker

BUBBLE_MAX_WIDTH_RATIO = 0.68
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
UPLOAD_TAG_RE = re.compile(r"\[已上传(?:文件|图片|截图):\s*([^\]]+)\]")

EMOJI_LIST = [
    "😊", "😄", "😆", "🥰", "😍", "😎", "🤔", "😮",
    "😢", "😭", "😤", "😳", "🥺", "😴", "🤗", "👍",
    "🎸", "🎵", "☕", "🍫", "🌅", "✨", "❤️", "🔥",
]

STICKER_LIST = [
    ("开心", "resource/emoji/joy/joy.png"),
    ("傲娇", "resource/emoji/anger/anger.png"),
    ("低落", "resource/emoji/sad/sad.png"),
    ("紧张", "resource/emoji/fear/fear.png"),
    ("惊讶", "resource/emoji/surprise/surprise.png"),
]

EMOTION_BADGES = {
    "neutral": ("平静", "#F1F3F5", "#5C626B"),
    "joy": ("开心", "#FFF0F3", "#E13052"),
    "anger": ("傲娇", "#FFF2E8", "#D9531E"),
    "sad": ("低落", "#EEF4FF", "#3B6FD8"),
    "fear": ("紧张", "#F4F0FF", "#6B4EFF"),
    "surprise": ("惊讶", "#FFF8E6", "#C88400"),
}

QUICK_PROMPTS = [
    "🎸 今天练琴怎么样？",
    "☕ 推荐一款黑巧克力吧",
    "🌅 一起去天台看夕阳吗",
    "💡 帮我理一理今天的计划",
]


class AvatarLabel(QLabel):
    """带抗锯齿与可选描边的圆形头像组件"""

    def __init__(self, image_path, size=40, ring_color=None, parent=None):
        super().__init__(parent)
        self.avatar_size = size
        self.ring_color = ring_color
        self.setFixedSize(size, size)
        self.update_avatar(image_path)

    def update_avatar(self, image_path):
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            pixmap = QPixmap(self.avatar_size, self.avatar_size)
            pixmap.fill(QColor("#E9ECF2"))

        pixmap = pixmap.scaled(
            self.avatar_size, self.avatar_size,
            Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )

        rounded = QPixmap(self.avatar_size, self.avatar_size)
        rounded.fill(Qt.transparent)

        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.Antialiasing)

        path = QPainterPath()
        margin = 1.5 if self.ring_color else 0.0
        path.addEllipse(
            margin, margin,
            self.avatar_size - 2 * margin,
            self.avatar_size - 2 * margin
        )
        painter.setClipPath(path)
        painter.fillRect(0, 0, self.avatar_size, self.avatar_size, QColor("#F3F4F8"))
        painter.drawPixmap(0, 0, pixmap)

        if self.ring_color:
            painter.setClipping(False)
            pen = QPen(QColor(self.ring_color), 1.8)
            painter.setPen(pen)
            painter.drawEllipse(
                margin, margin,
                self.avatar_size - 2 * margin,
                self.avatar_size - 2 * margin
            )

        painter.end()
        self.setPixmap(rounded)


class HeaderAvatar(QWidget):
    """顶栏头像（含在线状态绿点）"""

    def __init__(self, image_path, size=42, parent=None):
        super().__init__(parent)
        self.setFixedSize(size + 4, size + 4)
        self.avatar = AvatarLabel(image_path, size=size, ring_color="#FFD6DE", parent=self)
        self.avatar.move(0, 2)

        self.status_dot = QLabel(self)
        self.status_dot.setFixedSize(12, 12)
        self.status_dot.move(size - 9, size - 8)
        self.status_dot.setStyleSheet("""
            QLabel {
                background-color: #22C55E;
                border: 2px solid #FFFFFF;
                border-radius: 6px;
            }
        """)

    def update_avatar(self, image_path):
        self.avatar.update_avatar(image_path)


class EmojiPickerPopup(QFrame):
    """悬浮表情与贴纸选择弹窗"""
    emojiSelected = Signal(str)
    stickerSelected = Signal(str, str)  # (label, path)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        card = QFrame(self)
        card.setObjectName("EmojiCard")
        card.setStyleSheet("""
            QFrame#EmojiCard {
                background-color: #FFFFFF;
                border: 1px solid #E6E8EF;
                border-radius: 14px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 35))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        title_emoji = QLabel("常用表情")
        title_emoji.setStyleSheet("color: #868D96; font-size: 11px; font-weight: bold;")
        layout.addWidget(title_emoji)

        emoji_grid = QGridLayout()
        emoji_grid.setSpacing(4)
        for idx, em in enumerate(EMOJI_LIST):
            btn = QPushButton(em)
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    border: none;
                    border-radius: 8px;
                    font-size: 16px;
                }
                QPushButton:hover {
                    background-color: #FFF0F3;
                }
            """)
            btn.clicked.connect(lambda checked=False, e=em: self._pick_emoji(e))
            emoji_grid.addWidget(btn, idx // 8, idx % 8)
        layout.addLayout(emoji_grid)

        title_sticker = QLabel("角色贴纸")
        title_sticker.setStyleSheet("color: #868D96; font-size: 11px; font-weight: bold;")
        layout.addWidget(title_sticker)

        sticker_row = QHBoxLayout()
        sticker_row.setSpacing(6)
        for label_text, path in STICKER_LIST:
            if not Path(path).exists():
                continue
            btn = QPushButton()
            btn.setFixedSize(46, 46)
            btn.setIcon(QIcon(path))
            btn.setIconSize(QSize(38, 38))
            btn.setToolTip(f"发送贴纸：{label_text}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #F7F8FC;
                    border: 1px solid #ECEEF3;
                    border-radius: 10px;
                }
                QPushButton:hover {
                    background-color: #FFF0F3;
                    border-color: #FFB3C1;
                }
            """)
            btn.clicked.connect(lambda checked=False, l=label_text, p=path: self._pick_sticker(l, p))
            sticker_row.addWidget(btn)
        sticker_row.addStretch()
        layout.addLayout(sticker_row)

    def _pick_emoji(self, emoji: str):
        self.emojiSelected.emit(emoji)
        self.hide()

    def _pick_sticker(self, label_text: str, path: str):
        self.stickerSelected.emit(label_text, path)
        self.hide()


class ScreenCaptureOverlay(QWidget):
    """全屏框选截图蒙层，Esc 取消，左键拖动完成截图"""
    captured = Signal(str)
    cancelled = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setCursor(Qt.CrossCursor)
        screen = QApplication.primaryScreen()
        self._full_pixmap = screen.grabWindow(0)
        self.setGeometry(screen.geometry())
        self._origin = None
        self._rubber_band = QRubberBand(QRubberBand.Rectangle, self)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._full_pixmap)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 90))
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(
            self.rect().adjusted(0, 20, 0, 0),
            Qt.AlignTop | Qt.AlignHCenter,
            "拖拽框选截图区域 · 按 Esc 或右键取消"
        )
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._cancel()
            return
        if event.button() == Qt.LeftButton:
            self._origin = event.pos()
            self._rubber_band.setGeometry(QRect(self._origin, QSize()))
            self._rubber_band.show()

    def mouseMoveEvent(self, event):
        if self._origin is not None:
            self._rubber_band.setGeometry(QRect(self._origin, event.pos()).normalized())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._origin is not None:
            rect = QRect(self._origin, event.pos()).normalized()
            self._rubber_band.hide()
            self._origin = None
            if rect.width() < 8 or rect.height() < 8:
                self._cancel()
                return
            dpr = self._full_pixmap.devicePixelRatio()
            crop_rect = QRect(
                int(rect.x() * dpr),
                int(rect.y() * dpr),
                int(rect.width() * dpr),
                int(rect.height() * dpr),
            )
            cropped = self._full_pixmap.copy(crop_rect)
            save_dir = Path("data/captures")
            save_dir.mkdir(parents=True, exist_ok=True)
            filename = f"capture_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            save_path = str((save_dir / filename).resolve())
            cropped.save(save_path, "PNG")
            self.close()
            self.captured.emit(save_path)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._cancel()

    def _cancel(self):
        self.close()
        self.cancelled.emit()


class ChatBubble(QFrame):
    """商业级圆角聊天气泡（支持打字中动画、阴影与一键复制）"""

    def __init__(self, text, is_user=False, parent=None):
        super().__init__(parent)
        self.is_user = is_user
        self._raw_text = text
        self._is_typing = False
        self._dot_step = 0
        self.setFrameStyle(QFrame.NoFrame)

        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(360)
        self._typing_timer.timeout.connect(self._tick_typing)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)

        self.label = QLabel(text, self)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(self.label)

        # 如果消息中包含已上传图片路径，展示缩略图预览
        self._maybe_add_image_previews(text, layout)

        # AI 气泡底部复制栏
        self.footer_widget = QWidget(self)
        self.footer_widget.setStyleSheet("background: transparent;")
        footer_layout = QHBoxLayout(self.footer_widget)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.addStretch()

        self.copy_btn = QPushButton("复制", self.footer_widget)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFixedHeight(20)
        self.copy_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #9AA0A6;
                border: none;
                font-size: 11px;
                padding: 0px 4px;
            }
            QPushButton:hover {
                color: #E13052;
            }
        """)
        self.copy_btn.clicked.connect(self._copy_text)
        footer_layout.addWidget(self.copy_btn)
        layout.addWidget(self.footer_widget)

        if is_user or not text:
            self.footer_widget.hide()

        self.setMaximumWidth(420)
        self._apply_style()

    def _apply_style(self):
        if self.is_user:
            self.setStyleSheet("""
                ChatBubble {
                    background: qlineargradient(
                        x1:0, y1:0, x2:1, y2:1,
                        stop:0 #FF5C7C, stop:1 #E13052
                    );
                    border-top-left-radius: 16px;
                    border-top-right-radius: 4px;
                    border-bottom-left-radius: 16px;
                    border-bottom-right-radius: 16px;
                    border: none;
                }
                QLabel {
                    color: #FFFFFF;
                    font-size: 14px;
                    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                }
            """)
        else:
            self.setStyleSheet("""
                ChatBubble {
                    background-color: #FFFFFF;
                    border-top-left-radius: 4px;
                    border-top-right-radius: 16px;
                    border-bottom-left-radius: 16px;
                    border-bottom-right-radius: 16px;
                    border: 1px solid #ECEEF3;
                }
                QLabel {
                    color: #1F2329;
                    font-size: 14px;
                    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                }
            """)
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(16)
            shadow.setOffset(0, 3)
            shadow.setColor(QColor(15, 23, 42, 16))
            self.setGraphicsEffect(shadow)

    def start_typing(self):
        self._is_typing = True
        self._dot_step = 0
        self.footer_widget.hide()
        self.label.setStyleSheet("color: #9AA0A6; background: transparent; border: none;")
        self._tick_typing()
        self._typing_timer.start()

    def stop_typing(self):
        if self._is_typing:
            self._is_typing = False
            self._typing_timer.stop()
            self.label.setStyleSheet("color: #1F2329; background: transparent; border: none;")

    def _tick_typing(self):
        dots = ["●  ○  ○", "○  ●  ○", "○  ○  ●"]
        self.label.setText(dots[self._dot_step % 3])
        self._dot_step += 1

    def _copy_text(self):
        clipboard = QApplication.clipboard()
        clipboard.setText(self._raw_text)
        self.copy_btn.setText("已复制 ✓")
        QTimer.singleShot(1500, lambda: self.copy_btn.setText("复制"))

    def text(self):
        return self._raw_text

    def setText(self, text):
        self.stop_typing()
        self._raw_text = text
        self.label.setText(text)
        if not self.is_user and text.strip():
            self.footer_widget.show()

    def _maybe_add_image_previews(self, text: str, layout: QVBoxLayout):
        if not text:
            return
        for match in UPLOAD_TAG_RE.finditer(text):
            raw_path = match.group(1).strip()
            p = Path(raw_path)
            if p.exists() and p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
                pix = QPixmap(str(p))
                if not pix.isNull():
                    thumb = QLabel(self)
                    thumb.setPixmap(pix.scaled(220, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                    thumb.setStyleSheet("background: transparent; border: none; border-radius: 8px;")
                    layout.addWidget(thumb)


class ChatDialog(QDialog):
    debugLogToggleRequested = Signal()

    def __init__(self, chat_core: ChatCore = None):
        super().__init__()

        self.setWindowTitle("与美竹兰聊天")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(620, 780)
        self.setMinimumSize(460, 560)
        self.setAcceptDrops(True)

        self._drag_pos = None
        self._last_msg_time = None
        self._debug_log_active = False
        self._pet_avatar_path = (
            "resource/display/cache.png"
            if Path("resource/display/cache.png").exists()
            else "resource/display/ran.png"
        )
        self.user_avatar_path = "resource/display/ran.png"

        # ===== 外层圆角容器 + 阴影 =====
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(12, 12, 12, 12)

        self.root_frame = QFrame(self)
        self.root_frame.setObjectName("RootFrame")
        self.root_frame.setStyleSheet("""
            QFrame#RootFrame {
                background-color: #F7F8FC;
                border-radius: 18px;
                border: 1px solid rgba(15, 23, 42, 0.08);
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            }
            QLabel {
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            }
        """)
        root_shadow = QGraphicsDropShadowEffect(self.root_frame)
        root_shadow.setBlurRadius(28)
        root_shadow.setOffset(0, 6)
        root_shadow.setColor(QColor(15, 23, 42, 45))
        self.root_frame.setGraphicsEffect(root_shadow)
        outer_layout.addWidget(self.root_frame)

        main_layout = QVBoxLayout(self.root_frame)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ===== 1. 顶部灵动标题栏 =====
        self._init_header(main_layout)

        # ===== 2. 聊天内容滚动区 =====
        self._init_chat_area(main_layout)

        # ===== 3. 底部悬浮输入卡片 =====
        self._init_input_dock(main_layout)

        # ===== 数据初始化 =====
        self.chat_core = chat_core or ChatCore()
        if not hasattr(self.chat_core, "message_history"):
            self.chat_core.message_history = []
        self.message_history = self.chat_core.message_history

        self.emotion = "neutral"
        self.ai_label = None
        self.worker = None
        self._animations = []
        self._emoji_popup = None
        self._capture_overlay = None

        self._restore_history()
        self.refresh_persona_header()

        # 注册到 MCP 上下文，供 MCP 工具访问
        try:
            from core.mcp.context import AppContext
            AppContext.set_chat_dialog(self)
        except ImportError:
            pass

    @property
    def pet_avatar_path(self):
        return self._pet_avatar_path

    @pet_avatar_path.setter
    def pet_avatar_path(self, value: str):
        self._pet_avatar_path = value
        if hasattr(self, "header_avatar"):
            self.header_avatar.update_avatar(value)

    def _init_header(self, parent_layout):
        self.header_widget = QFrame(self.root_frame)
        self.header_widget.setObjectName("HeaderWidget")
        self.header_widget.setFixedHeight(68)
        self.header_widget.setStyleSheet("""
            QFrame#HeaderWidget {
                background-color: #FFFFFF;
                border-top-left-radius: 18px;
                border-top-right-radius: 18px;
                border-bottom: 1px solid #ECEEF3;
            }
        """)
        header_layout = QHBoxLayout(self.header_widget)
        header_layout.setContentsMargins(18, 10, 14, 10)
        header_layout.setSpacing(12)

        self.header_avatar = HeaderAvatar(self._pet_avatar_path, size=42, parent=self.header_widget)
        header_layout.addWidget(self.header_avatar)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.title_label = QLabel("美竹兰")
        self.title_label.setStyleSheet("""
            QLabel {
                color: #1F2329;
                font-size: 15px;
                font-weight: bold;
                background: transparent;
                border: none;
            }
        """)
        name_row.addWidget(self.title_label)

        self.emotion_badge = QLabel("平静")
        self.emotion_badge.setStyleSheet("""
            QLabel {
                background-color: #F1F3F5;
                color: #5C626B;
                font-size: 11px;
                font-weight: bold;
                padding: 2px 8px;
                border-radius: 10px;
                border: none;
            }
        """)
        name_row.addWidget(self.emotion_badge)
        name_row.addStretch()

        self.subtitle_label = QLabel("Afterglow · 在线陪伴中")
        self.subtitle_label.setStyleSheet("""
            QLabel {
                color: #868D96;
                font-size: 12px;
                background: transparent;
                border: none;
            }
        """)

        title_col.addLayout(name_row)
        title_col.addWidget(self.subtitle_label)
        header_layout.addLayout(title_col, 1)

        # 顶栏操作按钮
        self.btn_debug = ToolButton(FluentIcon.COMMAND_PROMPT, self.header_widget)
        self.btn_debug.setFixedSize(32, 32)
        self.btn_debug.setToolTip("开启后端调试日志")
        self.btn_debug.clicked.connect(self.debugLogToggleRequested.emit)

        self.btn_export = ToolButton(FluentIcon.SAVE, self.header_widget)
        self.btn_export.setFixedSize(32, 32)
        self.btn_export.setToolTip("导出对话记录")
        self.btn_export.clicked.connect(self.export_chat)

        self.btn_clear = ToolButton(FluentIcon.BROOM, self.header_widget)
        self.btn_clear.setFixedSize(32, 32)
        self.btn_clear.setToolTip("清空对话记录")
        self.btn_clear.clicked.connect(self.clear_chat)

        self.btn_min = ToolButton(FluentIcon.MINIMIZE, self.header_widget)
        self.btn_min.setFixedSize(32, 32)
        self.btn_min.setToolTip("最小化")
        self.btn_min.clicked.connect(self.showMinimized)

        self.btn_close = ToolButton(FluentIcon.CLOSE, self.header_widget)
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setToolTip("关闭")
        self.btn_close.clicked.connect(self.close)

        for btn in (self.btn_export, self.btn_clear, self.btn_min):
            btn.setStyleSheet("""
                ToolButton {
                    background: transparent;
                    border: none;
                    border-radius: 8px;
                }
                ToolButton:hover {
                    background-color: #F2F3F7;
                }
            """)

        self.set_debug_log_active(self._debug_log_active)

        self.btn_close.setStyleSheet("""
            ToolButton {
                background: transparent;
                border: none;
                border-radius: 8px;
            }
            ToolButton:hover {
                background-color: #FFE8EC;
            }
        """)

        header_layout.addWidget(self.btn_debug)
        header_layout.addWidget(self.btn_export)
        header_layout.addWidget(self.btn_clear)
        header_layout.addWidget(self.btn_min)
        header_layout.addWidget(self.btn_close)

        parent_layout.addWidget(self.header_widget)

    def set_debug_log_active(self, active: bool):
        """同步顶栏调试开关按钮的高亮状态"""
        self._debug_log_active = bool(active)
        if self._debug_log_active:
            self.btn_debug.setToolTip("关闭后端调试日志")
            self.btn_debug.setStyleSheet("""
                ToolButton {
                    background-color: #E6F7F8;
                    border: 1px solid #009FAA;
                    border-radius: 8px;
                }
                ToolButton:hover {
                    background-color: #D2F1F3;
                }
            """)
        else:
            self.btn_debug.setToolTip("开启后端调试日志")
            self.btn_debug.setStyleSheet("""
                ToolButton {
                    background: transparent;
                    border: none;
                    border-radius: 8px;
                }
                ToolButton:hover {
                    background-color: #F2F3F7;
                }
            """)

    def _init_chat_area(self, parent_layout):
        chat_wrapper = QWidget(self.root_frame)
        chat_wrapper.setStyleSheet("background: transparent;")
        wrapper_layout = QVBoxLayout(chat_wrapper)
        wrapper_layout.setContentsMargins(0, 0, 0, 0)
        wrapper_layout.setSpacing(0)

        self.scroll_area = SmoothScrollArea(chat_wrapper)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("""
            SmoothScrollArea {
                border: none;
                background: transparent;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 6px 2px 6px 0px;
            }
            QScrollBar::handle:vertical {
                background: rgba(134, 141, 150, 0.35);
                border-radius: 3px;
                min-height: 36px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(134, 141, 150, 0.6);
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        self.chat_container = QWidget()
        self.chat_container.setStyleSheet("background: transparent;")
        self.chat_layout = QVBoxLayout(self.chat_container)
        self.chat_layout.setAlignment(Qt.AlignTop)
        self.chat_layout.setSpacing(12)
        self.chat_layout.setContentsMargins(18, 16, 18, 16)

        # 空状态欢迎卡片
        self.welcome_card = self._build_welcome_card()
        self.chat_layout.addWidget(self.welcome_card)
        self.chat_layout.addStretch()

        self.scroll_area.setWidget(self.chat_container)
        wrapper_layout.addWidget(self.scroll_area)

        # 悬浮回到底部按钮
        self.scroll_bottom_btn = ToolButton(FluentIcon.DOWN, chat_wrapper)
        self.scroll_bottom_btn.setFixedSize(34, 34)
        self.scroll_bottom_btn.setToolTip("回到底部")
        self.scroll_bottom_btn.setStyleSheet("""
            ToolButton {
                background-color: #FFFFFF;
                border: 1px solid #E6E8EF;
                border-radius: 17px;
            }
            ToolButton:hover {
                background-color: #FFF0F3;
                border-color: #FFB3C1;
            }
        """)
        btn_shadow = QGraphicsDropShadowEffect(self.scroll_bottom_btn)
        btn_shadow.setBlurRadius(12)
        btn_shadow.setOffset(0, 2)
        btn_shadow.setColor(QColor(15, 23, 42, 30))
        self.scroll_bottom_btn.setGraphicsEffect(btn_shadow)
        self.scroll_bottom_btn.clicked.connect(self.scroll_to_bottom)
        self.scroll_bottom_btn.hide()

        self.scroll_area.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)
        parent_layout.addWidget(chat_wrapper, 1)

    def _build_welcome_card(self):
        card = QFrame()
        card.setObjectName("WelcomeCard")
        card.setStyleSheet("""
            QFrame#WelcomeCard {
                background-color: #FFFFFF;
                border: 1px solid #ECEEF3;
                border-radius: 18px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 16))
        card.setGraphicsEffect(shadow)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 26, 24, 22)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignCenter)

        avatar = AvatarLabel(self._pet_avatar_path, size=68, ring_color="#FF9EB0")
        layout.addWidget(avatar, alignment=Qt.AlignCenter)

        greeting = QLabel("一如既往呢，今天想聊点什么？")
        greeting.setAlignment(Qt.AlignCenter)
        greeting.setStyleSheet("""
            QLabel {
                color: #1F2329;
                font-size: 16px;
                font-weight: bold;
                border: none;
                background: transparent;
                margin-top: 4px;
            }
        """)
        layout.addWidget(greeting)

        desc = QLabel("我是美竹兰，可以陪你聊天、看图、处理文件，或者只是发发呆。")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignCenter)
        desc.setStyleSheet("""
            QLabel {
                color: #646A73;
                font-size: 13px;
                border: none;
                background: transparent;
                margin-bottom: 6px;
            }
        """)
        layout.addWidget(desc)

        # 快捷话题胶囊
        chips_grid_top = QHBoxLayout()
        chips_grid_top.setSpacing(8)
        chips_grid_bottom = QHBoxLayout()
        chips_grid_bottom.setSpacing(8)

        for idx, prompt in enumerate(QUICK_PROMPTS):
            chip = QPushButton(prompt)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setStyleSheet("""
                QPushButton {
                    background-color: #F7F8FC;
                    color: #374151;
                    border: 1px solid #E6E8EF;
                    border-radius: 14px;
                    padding: 7px 14px;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background-color: #FFF0F3;
                    color: #E13052;
                    border-color: #FFB3C1;
                }
                QPushButton:pressed {
                    background-color: #FFE0E6;
                }
            """)
            chip.clicked.connect(lambda checked=False, p=prompt: self._send_quick_prompt(p))
            if idx < 2:
                chips_grid_top.addWidget(chip)
            else:
                chips_grid_bottom.addWidget(chip)

        layout.addLayout(chips_grid_top)
        layout.addLayout(chips_grid_bottom)
        return card

    def _init_input_dock(self, parent_layout):
        dock_wrapper = QWidget(self.root_frame)
        dock_wrapper.setStyleSheet("""
            QWidget {
                background-color: #F7F8FC;
                border-bottom-left-radius: 18px;
                border-bottom-right-radius: 18px;
            }
        """)
        dock_outer = QVBoxLayout(dock_wrapper)
        dock_outer.setContentsMargins(16, 4, 16, 14)
        dock_outer.setSpacing(6)

        # 状态提示条
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("""
            QLabel {
                color: #E13052;
                font-size: 12px;
                padding-left: 6px;
                background: transparent;
            }
        """)
        self.status_label.hide()
        dock_outer.addWidget(self.status_label)

        # 悬浮输入卡片
        self.input_card = QFrame(dock_wrapper)
        self.input_card.setObjectName("InputCard")
        self._set_input_card_style(drag_active=False)

        card_shadow = QGraphicsDropShadowEffect(self.input_card)
        card_shadow.setBlurRadius(20)
        card_shadow.setOffset(0, 4)
        card_shadow.setColor(QColor(15, 23, 42, 20))
        self.input_card.setGraphicsEffect(card_shadow)

        card_layout = QVBoxLayout(self.input_card)
        card_layout.setContentsMargins(12, 8, 12, 10)
        card_layout.setSpacing(4)

        # 工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)

        self.btn_emoji = ToolButton(FluentIcon.HEART)
        self.btn_emoji.setToolTip("发送表情")
        self.btn_emoji.clicked.connect(self.on_emoji_clicked)

        self.btn_screenshot = ToolButton(FluentIcon.CLIPPING_TOOL)
        self.btn_screenshot.setToolTip("截图")
        self.btn_screenshot.clicked.connect(self.on_screenshot_clicked)

        self.btn_file = ToolButton(FluentIcon.FOLDER)
        self.btn_file.setToolTip("上传文件（也可直接拖入窗口）")
        self.btn_file.clicked.connect(self.on_file_clicked)

        self.btn_image = ToolButton(FluentIcon.PHOTO)
        self.btn_image.setToolTip("发送图片")
        self.btn_image.clicked.connect(self.on_image_clicked)

        for btn in (self.btn_emoji, self.btn_screenshot, self.btn_file, self.btn_image):
            btn.setFixedSize(32, 32)
            btn.setIconSize(QSize(16, 16))
            btn.setStyleSheet("""
                ToolButton {
                    background: transparent;
                    border: none;
                    border-radius: 8px;
                }
                ToolButton:hover {
                    background-color: #FFF0F3;
                }
            """)
            toolbar.addWidget(btn)

        toolbar.addStretch()

        hint_label = QLabel("Enter 发送 · Shift+Enter 换行")
        hint_label.setStyleSheet("color: #B0B7C3; font-size: 11px; background: transparent;")
        toolbar.addWidget(hint_label)

        card_layout.addLayout(toolbar)

        # 输入框 + 发送按钮
        input_row = QHBoxLayout()
        input_row.setSpacing(10)

        self.text_edit = TextEdit(self.input_card)
        self.text_edit.setPlaceholderText("给美竹兰发消息...")
        self.text_edit.setFixedHeight(64)
        self.text_edit.setStyleSheet("""
            TextEdit {
                background: transparent;
                border: none;
                color: #1F2329;
                font-size: 14px;
                padding: 2px 4px;
            }
        """)
        self.text_edit.installEventFilter(self)

        self.send_btn = QPushButton("发送", self.input_card)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setFixedSize(76, 36)
        self.send_btn.setIcon(FluentIcon.SEND_FILL.icon(color=QColor("#FFFFFF")))
        self.send_btn.setIconSize(QSize(14, 14))
        self.send_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #FF5C7C, stop:1 #E13052
                );
                color: #FFFFFF;
                border: none;
                border-radius: 18px;
                font-size: 13px;
                font-weight: bold;
                padding: 0px 12px;
            }
            QPushButton:hover {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #FF708D, stop:1 #EB3B5E
                );
            }
            QPushButton:pressed {
                background: #C82344;
            }
            QPushButton:disabled {
                background: #E6E8EF;
                color: #A0A6B1;
            }
        """)
        self.send_btn.clicked.connect(self.send_message)

        input_row.addWidget(self.text_edit, 1)
        input_row.addWidget(self.send_btn, 0, Qt.AlignBottom)
        card_layout.addLayout(input_row)

        dock_outer.addWidget(self.input_card)

        # 右下角窗口缩放手柄
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch()
        self.size_grip = QSizeGrip(dock_wrapper)
        self.size_grip.setFixedSize(14, 14)
        self.size_grip.setStyleSheet("background: transparent;")
        grip_row.addWidget(self.size_grip)
        dock_outer.addLayout(grip_row)

        parent_layout.addWidget(dock_wrapper, 0)

    def _set_input_card_style(self, drag_active: bool):
        border = "2px dashed #E13052" if drag_active else "1px solid #E6E8EF"
        bg = "#FFF8FA" if drag_active else "#FFFFFF"
        self.input_card.setStyleSheet(f"""
            QFrame#InputCard {{
                background-color: {bg};
                border: {border};
                border-radius: 16px;
            }}
        """)

    # ===== 窗口拖拽 =====
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.y() <= 80:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ===== 历史与消息操作 =====
    def _restore_history(self):
        has_msg = False
        for msg in self.message_history:
            if msg["role"] in ["user", "assistant"]:
                is_user = (msg["role"] == "user")
                self.add_message(msg["content"], is_user=is_user, animate=False)
                has_msg = True
        if has_msg:
            self.welcome_card.hide()

    def clear_chat(self):
        self.message_history.clear()
        self._last_msg_time = None
        for i in reversed(range(self.chat_layout.count())):
            item = self.chat_layout.itemAt(i)
            widget = item.widget()
            if widget and widget is not self.welcome_card:
                self.chat_layout.removeWidget(widget)
                widget.deleteLater()
        self.welcome_card.show()

    def _send_quick_prompt(self, prompt_text: str):
        # 去掉开头的 emoji 前缀，保留自然对话内容
        clean_text = prompt_text.split(" ", 1)[-1] if " " in prompt_text else prompt_text
        self.text_edit.setPlainText(clean_text)
        self.send_message()

    def _maybe_add_timestamp(self):
        now = datetime.now()
        if self._last_msg_time is None or (now - self._last_msg_time).total_seconds() > 300:
            time_label = QLabel(now.strftime("%H:%M"))
            time_label.setAlignment(Qt.AlignCenter)
            time_label.setStyleSheet("""
                QLabel {
                    color: #9AA0A6;
                    font-size: 11px;
                    background: transparent;
                    padding: 4px 0px;
                }
            """)
            self.remove_spacer()
            self.chat_layout.addWidget(time_label)
            self.add_spacer()
        self._last_msg_time = now

    def _animate_widget_in(self, widget: QWidget):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def _cleanup():
            widget.setGraphicsEffect(None)
            if anim in self._animations:
                self._animations.remove(anim)

        anim.finished.connect(_cleanup)
        self._animations.append(anim)
        anim.start()

    def refresh_persona_header(self):
        """根据当前激活的人设更新顶栏标题"""
        from core.config import config
        persona_key = config.user_config.get("persona", "ran")
        display_name = "美竹兰" if persona_key == "ran" else persona_key
        self.setWindowTitle(f"与{display_name}聊天")
        self.title_label.setText(display_name)
        self.text_edit.setPlaceholderText(f"给{display_name}发消息...")

    def export_chat(self):
        """将当前对话记录导出为 Markdown 或纯文本文件"""
        if not self.message_history:
            InfoBar.warning(
                title="暂无对话记录",
                content="当前会话还没有可导出的消息。",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            return

        default_name = f"chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出对话记录",
            default_name,
            "Markdown (*.md);;Text (*.txt)"
        )
        if not file_path:
            return

        pet_name = self.title_label.text() or "桌宠"
        lines = [f"# 与 {pet_name} 的对话记录", f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
        for msg in self.message_history:
            role = msg.get("role")
            content = msg.get("content", "")
            if role == "user":
                lines.append(f"### 用户\n{content}\n")
            elif role == "assistant":
                lines.append(f"### {pet_name}\n{content}\n")

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            InfoBar.success(
                title="导出成功",
                content=f"已保存到 {os.path.basename(file_path)}",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2500,
                parent=self
            )
        except Exception as e:
            InfoBar.error(
                title="导出失败",
                content=str(e),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )

    # ===== 工具栏槽函数 =====
    def on_emoji_clicked(self):
        """打开表情与贴纸选择弹窗"""
        if self._emoji_popup is None:
            self._emoji_popup = EmojiPickerPopup(self)
            self._emoji_popup.emojiSelected.connect(self._insert_emoji)
            self._emoji_popup.stickerSelected.connect(self._send_user_sticker)

        self._emoji_popup.adjustSize()
        btn_global = self.btn_emoji.mapToGlobal(QPoint(0, 0))
        popup_x = btn_global.x()
        popup_y = btn_global.y() - self._emoji_popup.height() - 6
        self._emoji_popup.move(popup_x, max(10, popup_y))
        self._emoji_popup.show()

    def _insert_emoji(self, emoji: str):
        cursor = self.text_edit.textCursor()
        cursor.insertText(emoji)
        self.text_edit.setFocus()

    def _send_user_sticker(self, label_text: str, image_path: str):
        self.emit_emotion_image(image_path, is_user=True)
        self.text_edit.setPlainText(f"[发送了贴纸: {label_text}]")
        self.send_message()

    def on_screenshot_clicked(self):
        """启动框选截图并自动插入到输入框"""
        self.hide()
        QTimer.singleShot(180, self._start_screen_capture)

    def _start_screen_capture(self):
        self._capture_overlay = ScreenCaptureOverlay()
        self._capture_overlay.captured.connect(self._on_screenshot_captured)
        self._capture_overlay.cancelled.connect(self._on_screenshot_cancelled)
        self._capture_overlay.showFullScreen()
        self._capture_overlay.raise_()
        self._capture_overlay.activateWindow()

    def _on_screenshot_captured(self, save_path: str):
        self.show()
        self.raise_()
        self.activateWindow()
        self._insert_file_path(save_path, tag="已上传截图")
        self.text_edit.setFocus()

    def _on_screenshot_cancelled(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _insert_file_path(self, file_path: str, tag: str = "已上传文件"):
        """将文件路径插入到输入框中"""
        append_text = f"[{tag}: {file_path}] "
        current_text = self.text_edit.toPlainText()
        if current_text:
            self.text_edit.setPlainText(current_text + "\n" + append_text)
        else:
            self.text_edit.setPlainText(append_text)

        cursor = self.text_edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.text_edit.setTextCursor(cursor)

    def on_file_clicked(self):
        """文件上传按钮点击"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择要上传的文件",
            "",
            "All Files (*.*)"
        )
        if file_path:
            self._insert_file_path(file_path, tag="已上传文件")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self._set_input_card_style(drag_active=True)
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self._set_input_card_style(drag_active=False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_input_card_style(drag_active=False)
        urls = event.mimeData().urls()
        if urls:
            for url in urls:
                file_path = url.toLocalFile()
                if file_path:
                    tag = "已上传图片" if Path(file_path).suffix.lower() in IMAGE_EXTENSIONS else "已上传文件"
                    self._insert_file_path(file_path, tag=tag)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def on_image_clicked(self):
        """图片发送按钮点击：选择本地图片并插入输入框"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择要发送的图片",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.webp *.bmp);;All Files (*.*)"
        )
        if file_path:
            self._insert_file_path(file_path, tag="已上传图片")
            self.text_edit.setFocus()

    def eventFilter(self, obj, event):
        if obj == self.text_edit and event.type() == event.KeyPress:
            if event.key() == Qt.Key_Return and not (event.modifiers() & Qt.ShiftModifier):
                self.send_message()
                return True
        return super().eventFilter(obj, event)

    def _on_scroll_changed(self, value):
        sb = self.scroll_area.verticalScrollBar()
        if sb.maximum() - value > 80:
            self._position_scroll_btn()
            self.scroll_bottom_btn.show()
        else:
            self.scroll_bottom_btn.hide()

    def _position_scroll_btn(self):
        sa_geo = self.scroll_area.geometry()
        self.scroll_bottom_btn.move(
            sa_geo.right() - 48,
            sa_geo.bottom() - 48
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_scroll_btn()
        max_width = int(self.width() * BUBBLE_MAX_WIDTH_RATIO)
        for i in range(self.chat_layout.count()):
            item = self.chat_layout.itemAt(i)
            if item and item.widget():
                container = item.widget()
                layout = container.layout()
                if not layout:
                    continue
                for j in range(layout.count()):
                    child_item = layout.itemAt(j)
                    if child_item and child_item.widget():
                        child = child_item.widget()
                        if isinstance(child, ChatBubble):
                            child.setMaximumWidth(max_width)

    def send_message(self):
        message = self.text_edit.toPlainText().strip()
        if not message:
            return

        self.welcome_card.hide()
        self.message_history.append({"role": "user", "content": message})
        self.text_edit.clear()
        self.add_message(message, is_user=True)
        self.send_btn.setEnabled(False)
        self.subtitle_label.setText("Afterglow · 正在思考回复...")

        self.ai_label = self.add_message("", is_user=False)
        self.ai_label.start_typing()

        self.worker = ChatWorker(self.chat_core, self.message_history)
        self.worker.status.connect(self.on_status)
        self.worker.emotion.connect(self.on_emotion)
        self.worker.next_text_chunk.connect(self.append_ai_response)
        self.worker.finished.connect(self.on_chat_finished)
        self.worker.error.connect(self.on_chat_error)
        self.worker.start()

    def add_message(self, text, is_user: bool, animate: bool = True) -> ChatBubble:
        """添加消息到聊天区域"""
        self.welcome_card.hide()
        self._maybe_add_timestamp()

        bubble = ChatBubble(text, is_user)
        bubble.setMaximumWidth(int(self.width() * BUBBLE_MAX_WIDTH_RATIO))

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(2, 2, 2, 2)
        container_layout.setSpacing(10)

        avatar_path = self.user_avatar_path if is_user else self._pet_avatar_path
        ring = "#FFB3C1" if not is_user else None
        avatar = AvatarLabel(avatar_path, size=38, ring_color=ring)

        if is_user:
            container_layout.addStretch()
            container_layout.addWidget(bubble)
            container_layout.addWidget(avatar, alignment=Qt.AlignTop)
        else:
            container_layout.addWidget(avatar, alignment=Qt.AlignTop)
            container_layout.addWidget(bubble)
            container_layout.addStretch()

        self.remove_spacer()
        self.chat_layout.addWidget(container)
        self.add_spacer()

        if animate:
            self._animate_widget_in(container)

        QTimer.singleShot(10, self.scroll_to_bottom)
        return bubble

    def append_ai_response(self, chunk):
        if self.ai_label:
            self.ai_label.setText(self.ai_label.text() + chunk)
            self.scroll_to_bottom()

    def on_chat_finished(self, full_response):
        if self.ai_label:
            self.ai_label.stop_typing()
        self.message_history.append({"role": "assistant", "content": full_response})
        self.send_btn.setEnabled(True)
        self.subtitle_label.setText("Afterglow · 在线陪伴中")
        self.on_status("")

    def on_chat_error(self, error_msg):
        if self.ai_label:
            self.ai_label.stop_typing()
            self.ai_label.setText(self.ai_label.text() + f"\n[错误: {error_msg}]")
        self.send_btn.setEnabled(True)
        self.subtitle_label.setText("Afterglow · 在线陪伴中")
        self.on_status("")

    def on_status(self, status_msg):
        if status_msg:
            self.status_label.setText(f"✦ {status_msg}")
            self.status_label.show()
        else:
            self.status_label.hide()

    def on_emotion(self, emotion):
        self.emotion = emotion
        badge_text, bg, fg = EMOTION_BADGES.get(emotion, ("平静", "#F1F3F5", "#5C626B"))
        self.emotion_badge.setText(badge_text)
        self.emotion_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {bg};
                color: {fg};
                font-size: 11px;
                font-weight: bold;
                padding: 2px 8px;
                border-radius: 10px;
                border: none;
            }}
        """)

        emotion_images = {
            "anger": "resource/emoji/anger/anger.png",
            "joy": "resource/emoji/joy/joy.png",
            "sad": "resource/emoji/sad/sad.png",
            "fear": "resource/emoji/fear/fear.png",
            "surprise": "resource/emoji/surprise/surprise.png",
        }
        image_path = emotion_images.get(emotion)
        if image_path:
            self.emit_emotion_image(image_path)

    def emit_emotion_image(self, image_path, is_user: bool = False):
        if not Path(image_path).exists():
            return
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            return

        image_label = QLabel()
        image_label.setPixmap(
            pixmap.scaled(120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        image_label.setStyleSheet("background: transparent;")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container_layout = QHBoxLayout(container)
        if is_user:
            container_layout.setContentsMargins(4, 4, 50, 4)
            container_layout.addStretch()
            container_layout.addWidget(image_label)
        else:
            container_layout.setContentsMargins(50, 4, 4, 4)
            container_layout.addWidget(image_label)
            container_layout.addStretch()

        self.remove_spacer()
        self.chat_layout.addWidget(container)
        self.add_spacer()
        self._animate_widget_in(container)
        QTimer.singleShot(10, self.scroll_to_bottom)

    def remove_spacer(self):
        for i in range(self.chat_layout.count()):
            item = self.chat_layout.itemAt(i)
            if item.spacerItem():
                self.chat_layout.removeItem(item)
                break

    def add_spacer(self):
        self.chat_layout.addStretch()

    def scroll_to_bottom(self):
        scrollbar = self.scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def closeEvent(self, event):
        """关闭时取消正在进行的请求并从 MCP 上下文注销"""
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1000)
        try:
            from core.mcp.context import AppContext
            AppContext.set_chat_dialog(None)
        except ImportError:
            pass
        super().closeEvent(event)
