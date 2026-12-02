from pathlib import Path
from PySide2.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QFrame, QProgressBar,
    QGraphicsDropShadowEffect, QApplication
)
from PySide2.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PySide2.QtGui import QColor, QPixmap, QPainter, QPainterPath, QPen


class SplashScreen(QWidget):
    """启动加载动画弹窗：展示实时启动阶段与流畅动画，避免冷启动期间无反馈"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Tool |
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(340, 250)

        self._dot_step = 0
        self._base_status = "正在初始化..."
        self._fade_anim = None
        self._drag_pos = None

        self._init_ui()
        self._center_on_screen()

        self._dot_timer = QTimer(self)
        self._dot_timer.setInterval(350)
        self._dot_timer.timeout.connect(self._tick_dots)
        self._dot_timer.start()

    def _init_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)

        card = QFrame(self)
        card.setObjectName("SplashCard")
        card.setStyleSheet("""
            QFrame#SplashCard {
                background-color: #FFFFFF;
                border-radius: 18px;
                border: 1px solid rgba(225, 48, 82, 0.16);
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
            }
        """)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(15, 23, 42, 48))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignCenter)

        # 圆形头像
        avatar_label = QLabel()
        avatar_label.setFixedSize(72, 72)
        avatar_label.setPixmap(self._build_round_avatar(72))
        avatar_label.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(avatar_label, alignment=Qt.AlignCenter)

        # 标题
        title = QLabel("Desktop Pet")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("""
            QLabel {
                color: #1F2329;
                font-size: 16px;
                font-weight: bold;
                background: transparent;
                border: none;
            }
        """)
        layout.addWidget(title)

        # 实时状态文本
        self.status_label = QLabel(self._base_status)
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("""
            QLabel {
                color: #646A73;
                font-size: 12px;
                background: transparent;
                border: none;
            }
        """)
        layout.addWidget(self.status_label)

        # 进度条（支持确定进度与不确定脉冲动画）
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 0)  # 默认流动脉冲动画，明确表示未卡死
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #F1F3F7;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 #FF708D, stop:1 #E13052
                );
                border-radius: 3px;
            }
        """)
        layout.addWidget(self.progress_bar)

        # 提示文字
        tip = QLabel("首次启动后台服务需数秒，请稍候")
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet("""
            QLabel {
                color: #A0A6B1;
                font-size: 11px;
                background: transparent;
                border: none;
            }
        """)
        layout.addWidget(tip)

    def _build_round_avatar(self, size: int) -> QPixmap:
        img_path = "resource/display/cache.png" if Path("resource/display/cache.png").exists() else "resource/display/ran.png"
        src = QPixmap(img_path)
        if src.isNull():
            src = QPixmap(size, size)
            src.fill(QColor("#FFF0F3"))
        else:
            src = src.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)

        rounded = QPixmap(size, size)
        rounded.fill(Qt.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.Antialiasing)

        margin = 2.0
        path = QPainterPath()
        path.addEllipse(margin, margin, size - 2 * margin, size - 2 * margin)
        painter.setClipPath(path)
        painter.fillRect(0, 0, size, size, QColor("#FFF5F7"))
        painter.drawPixmap(0, 0, src)

        painter.setClipping(False)
        painter.setPen(QPen(QColor("#FF9EB0"), 2.0))
        painter.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)
        painter.end()
        return rounded

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def _tick_dots(self):
        self._dot_step = (self._dot_step + 1) % 4
        dots = "." * self._dot_step
        self.status_label.setText(f"{self._base_status}{dots}")

    def set_status(self, text: str, progress: int = -1):
        """
        更新状态文本。
        progress < 0 时保持流动脉冲动画；0~100 时显示确定进度。
        """
        self._base_status = text.rstrip(".")
        self.status_label.setText(self._base_status)
        if progress >= 0:
            if self.progress_bar.maximum() == 0:
                self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(min(100, progress))
        else:
            if self.progress_bar.maximum() != 0:
                self.progress_bar.setRange(0, 0)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def finish_and_close(self):
        """平滑淡出并关闭启动动画"""
        self._dot_timer.stop()
        self.set_status("准备就绪！", 100)
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(240)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fade_anim.finished.connect(self.close)
        self._fade_anim.start()
