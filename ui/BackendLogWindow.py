import os
import re
import time
from collections import deque

from PySide2.QtCore import Qt, Signal, QTimer, QThread, QUrl
from PySide2.QtGui import (
    QColor, QFont, QIcon, QSyntaxHighlighter, QTextCharFormat, QTextCursor,
    QDesktopServices
)
from PySide2.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget
)
from qfluentwidgets import (
    CaptionLabel, CheckBox, ComboBox, FluentIcon, InfoBar, InfoBarPosition,
    LineEdit, PushButton, SegmentedWidget, SubtitleLabel, ToolButton
)

from core.backend_manager import (
    APP_LOG_PATH, BACKEND_LOG_PATH, PROJECT_ROOT,
    check_backend_health, is_backend_managed_running, restart_backend
)


class LogSyntaxHighlighter(QSyntaxHighlighter):
    """为后端与主程序日志提供语法高亮"""

    def __init__(self, document):
        super().__init__(document)
        self._rules = []

        ts_fmt = QTextCharFormat()
        ts_fmt.setForeground(QColor("#7C8594"))
        self._rules.append((
            re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?\b"),
            ts_fmt
        ))

        tag_fmt = QTextCharFormat()
        tag_fmt.setForeground(QColor("#4ADE80"))
        self._rules.append((re.compile(r"\[[^\]]+\]"), tag_fmt))

        debug_fmt = QTextCharFormat()
        debug_fmt.setForeground(QColor("#A78BFA"))
        self._rules.append((re.compile(r"(?:\bDEBUG\b|\[debug\])", re.IGNORECASE), debug_fmt))

        info_fmt = QTextCharFormat()
        info_fmt.setForeground(QColor("#38BDF8"))
        self._rules.append((re.compile(r"(?:\bINFO\b|\[info\])", re.IGNORECASE), info_fmt))

        warn_fmt = QTextCharFormat()
        warn_fmt.setForeground(QColor("#FBBF24"))
        warn_fmt.setFontWeight(QFont.Bold)
        self._rules.append((re.compile(r"(?:\bWARN(?:ING)?\b|\[warn\])", re.IGNORECASE), warn_fmt))

        err_bold_fmt = QTextCharFormat()
        err_bold_fmt.setForeground(QColor("#F87171"))
        err_bold_fmt.setFontWeight(QFont.Bold)
        self._rules.append((re.compile(r"(?:\bERROR\b|\[error\])", re.IGNORECASE), err_bold_fmt))

        err_fmt = QTextCharFormat()
        err_fmt.setForeground(QColor("#F87171"))
        self._rules.append((
            re.compile(r"(?:\b\w*Exception\b|Caused by:|Traceback\b)"),
            err_fmt
        ))

    def highlightBlock(self, text: str):
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                start, end = match.span()
                self.setFormat(start, end - start, fmt)


class BackendHealthWorker(QThread):
    """在后台线程检测 Java 后端健康状态，避免阻塞 UI"""
    statusReady = Signal(bool, bool)

    def run(self):
        is_healthy = check_backend_health(timeout=1.0)
        is_managed = is_backend_managed_running()
        self.statusReady.emit(is_healthy, is_managed)


class BackendLogWindow(QWidget):
    """实时查看 Java 后端与主程序日志的独立调试窗口"""

    visibilityChanged = Signal(bool)

    MAX_LINES = 5000
    MAX_INITIAL_BYTES = 512 * 1024
    ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("后端服务日志 - 调试控制台")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.resize(920, 600)
        self.setMinimumSize(680, 420)
        self.setStyleSheet("BackendLogWindow { background-color: #F6F7F9; }")

        self._sources = {
            "backend": BACKEND_LOG_PATH,
            "app": APP_LOG_PATH,
        }
        self._current_source = "backend"
        self._lines = deque(maxlen=self.MAX_LINES)
        self._file_offset = 0
        self._partial_bytes = b""
        self._has_loaded = False
        self._is_open = False
        self._reconfiguring_flags = False
        self._restarting_until = 0.0
        self._health_worker = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(400)
        self._poll_timer.timeout.connect(self._poll_log_file)

        self._health_timer = QTimer(self)
        self._health_timer.setInterval(3000)
        self._health_timer.timeout.connect(self._trigger_health_check)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_filter)

        self._setup_ui()

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # === 顶部标题栏 ===
        header = QFrame()
        header.setObjectName("LogHeaderBar")
        header.setStyleSheet("#LogHeaderBar { background-color: #FFFFFF; border-bottom: 1px solid #E6E8EC; }")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 14, 18, 12)
        header_layout.setSpacing(12)

        left_col = QVBoxLayout()
        left_col.setSpacing(4)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_lbl = SubtitleLabel("后端调试日志")
        title_lbl.setStyleSheet("font-size: 17px; color: #1F2329; background: transparent;")
        title_row.addWidget(title_lbl)

        self.status_badge = QLabel("● 检测中...")
        self.status_badge.setAlignment(Qt.AlignCenter)
        self.status_badge.setFixedHeight(22)
        self._set_badge_style("checking")
        title_row.addWidget(self.status_badge)
        title_row.addStretch(1)
        left_col.addLayout(title_row)

        self.meta_label = CaptionLabel("")
        self.meta_label.setStyleSheet("color: #6B7280; font-size: 12px; background: transparent;")
        left_col.addWidget(self.meta_label)

        header_layout.addLayout(left_col, 1)

        right_row = QHBoxLayout()
        right_row.setSpacing(10)

        self.source_segment = SegmentedWidget()
        self.source_segment.addItem("backend", "Java 后端")
        self.source_segment.addItem("app", "主程序 / MCP")
        self.source_segment.setCurrentItem("backend")
        self.source_segment.currentItemChanged.connect(self._on_source_changed)
        right_row.addWidget(self.source_segment)

        self.btn_restart = PushButton(FluentIcon.SYNC, "重启后端")
        self.btn_restart.clicked.connect(self._on_restart_backend)
        right_row.addWidget(self.btn_restart)

        header_layout.addLayout(right_row)
        root_layout.addWidget(header)

        # === 工具栏 ===
        toolbar = QWidget()
        toolbar.setStyleSheet("background-color: #F6F7F9;")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(16, 10, 16, 8)
        toolbar_layout.setSpacing(8)

        self.search_input = LineEdit()
        self.search_input.setPlaceholderText("搜索日志关键词...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _text: self._search_timer.start())
        toolbar_layout.addWidget(self.search_input, 1)

        self.level_combo = ComboBox()
        self.level_combo.addItems(["全部级别", "ERROR", "WARN", "INFO", "DEBUG"])
        self.level_combo.setFixedWidth(116)
        self.level_combo.currentIndexChanged.connect(lambda _idx: self._apply_filter())
        toolbar_layout.addWidget(self.level_combo)

        self.chk_auto_scroll = CheckBox("自动滚动")
        self.chk_auto_scroll.setChecked(True)
        toolbar_layout.addWidget(self.chk_auto_scroll)

        self.chk_always_on_top = CheckBox("窗口置顶")
        self.chk_always_on_top.setChecked(False)
        self.chk_always_on_top.stateChanged.connect(self._on_always_on_top_changed)
        toolbar_layout.addWidget(self.chk_always_on_top)

        self.btn_clear = PushButton(FluentIcon.BROOM, "清屏")
        self.btn_clear.clicked.connect(self.clear_display)
        toolbar_layout.addWidget(self.btn_clear)

        self.btn_reload = PushButton(FluentIcon.SYNC, "重载")
        self.btn_reload.clicked.connect(self._reload_full_log)
        toolbar_layout.addWidget(self.btn_reload)

        self.btn_copy = PushButton(FluentIcon.COPY, "复制")
        self.btn_copy.clicked.connect(self._copy_logs)
        toolbar_layout.addWidget(self.btn_copy)

        self.btn_open_folder = ToolButton(FluentIcon.FOLDER)
        self.btn_open_folder.setToolTip("打开日志文件位置")
        self.btn_open_folder.clicked.connect(self._open_log_location)
        toolbar_layout.addWidget(self.btn_open_folder)

        root_layout.addWidget(toolbar)

        # === 暗色日志视口 ===
        viewport_wrap = QWidget()
        viewport_wrap.setStyleSheet("background: transparent;")
        viewport_layout = QVBoxLayout(viewport_wrap)
        viewport_layout.setContentsMargins(16, 0, 16, 16)
        viewport_layout.setSpacing(0)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(self.MAX_LINES)
        self.log_view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        font = QFont()
        font.setFamilies(["Cascadia Mono", "Consolas", "Microsoft YaHei"])
        font.setPointSize(10)
        self.log_view.setFont(font)
        self.log_view.setStyleSheet("""
            QPlainTextEdit {
                background-color: #1E1F22;
                color: #D4D4D4;
                border: 1px solid #2B2D30;
                border-radius: 10px;
                padding: 10px 12px;
                selection-background-color: #264F78;
                font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei", monospace;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 8px;
                margin: 6px 2px 6px 0px;
            }
            QScrollBar::handle:vertical {
                background: rgba(156, 163, 175, 0.35);
                border-radius: 4px;
                min-height: 36px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(156, 163, 175, 0.6);
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)
        self._highlighter = LogSyntaxHighlighter(self.log_view.document())

        viewport_layout.addWidget(self.log_view, 1)
        root_layout.addWidget(viewport_wrap, 1)

    # ------------------------------------------------------------------
    # 状态栏与后端健康检测
    # ------------------------------------------------------------------
    def _set_badge_style(self, state: str, text: str = ""):
        styles = {
            "running": ("● 后端运行中 (127.0.0.1:8080)", "#DCFCE7", "#15803D"),
            "stopped": ("● 后端未连接", "#FEE2E2", "#B91C1C"),
            "restarting": ("● 正在重启后端...", "#FEF3C7", "#B45309"),
            "checking": ("● 检测中...", "#F3F4F6", "#6B7280"),
        }
        default_text, bg, fg = styles.get(state, styles["checking"])
        self.status_badge.setText(text or default_text)
        self.status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 11px; "
            "padding: 0 10px; font-size: 11px; font-weight: bold;"
        )

    def _trigger_health_check(self):
        if self._health_worker is not None and self._health_worker.isRunning():
            return
        self._health_worker = BackendHealthWorker(self)
        self._health_worker.statusReady.connect(self._on_health_ready)
        self._health_worker.start()

    def _on_health_ready(self, is_healthy: bool, _is_managed: bool):
        if is_healthy:
            self._restarting_until = 0.0
            self._set_badge_style("running")
        elif time.monotonic() < self._restarting_until:
            self._set_badge_style("restarting")
        else:
            self._set_badge_style("stopped")

    def _on_restart_backend(self):
        self._restarting_until = time.monotonic() + 5.0
        self._set_badge_style("restarting")
        restart_backend()
        InfoBar.info(
            title="正在重启",
            content="已触发 Java 后端重启，请稍候观察日志输出。",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=2500,
            parent=self
        )

    # ------------------------------------------------------------------
    # 日志读取、增量追踪与过滤
    # ------------------------------------------------------------------
    def _active_log_path(self) -> str:
        return self._sources.get(self._current_source, BACKEND_LOG_PATH)

    def _decode_bytes(self, raw: bytes) -> str:
        if not raw:
            return ""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = raw.decode("gbk")
            except UnicodeDecodeError:
                text = raw.decode("utf-8", errors="replace")
        text = self.ANSI_RE.sub("", text)
        return text.replace("\r", "")

    def _matches_filter(self, line: str) -> bool:
        level = self.level_combo.currentText()
        if level != "全部级别":
            upper = line.upper()
            if level == "ERROR":
                if not ("ERROR" in upper or "[ERROR]" in upper or "EXCEPTION" in upper or "CAUSED BY:" in upper):
                    return False
            elif level == "WARN":
                if not ("WARN" in upper or "WARNING" in upper):
                    return False
            elif level == "INFO":
                if "INFO" not in upper:
                    return False
            elif level == "DEBUG":
                if "DEBUG" not in upper:
                    return False

        keyword = self.search_input.text().strip().lower()
        if keyword and keyword not in line.lower():
            return False
        return True

    def _update_meta_label(self, matched_count: int = None):
        path = self._active_log_path()
        total = len(self._lines)
        if matched_count is None or matched_count == total:
            count_text = f"共 {total} 行"
        else:
            count_text = f"匹配 {matched_count} / {total} 行"
        self.meta_label.setText(f"{path}  ·  {count_text}")

    def _scroll_to_bottom(self):
        cursor = self.log_view.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.log_view.setTextCursor(cursor)
        self.log_view.ensureCursorVisible()

    def _apply_filter(self):
        filtered = [line for line in self._lines if self._matches_filter(line)]
        self.log_view.setPlainText("\n".join(filtered))
        self._update_meta_label(len(filtered))
        if self.chk_auto_scroll.isChecked():
            self._scroll_to_bottom()

    def _reload_full_log(self):
        path = self._active_log_path()
        self._lines.clear()
        self._partial_bytes = b""

        if not os.path.exists(path):
            self._file_offset = 0
            self._has_loaded = True
            self.log_view.setPlainText(f"日志文件尚未生成: {path}")
            self._update_meta_label(0)
            return

        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                start_pos = max(0, size - self.MAX_INITIAL_BYTES)
                f.seek(start_pos, os.SEEK_SET)
                raw = f.read()
                self._file_offset = f.tell()
        except OSError as e:
            self._file_offset = 0
            self._has_loaded = True
            self.log_view.setPlainText(f"读取日志文件失败: {e}")
            self._update_meta_label(0)
            return

        if start_pos > 0:
            nl_idx = raw.find(b"\n")
            if nl_idx != -1:
                raw = raw[nl_idx + 1:]

        text = self._decode_bytes(raw)
        if text:
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            self._lines.extend(lines)

        self._has_loaded = True
        self._apply_filter()

    def _poll_log_file(self):
        path = self._active_log_path()
        if not os.path.exists(path):
            return

        try:
            size = os.path.getsize(path)
        except OSError:
            return

        if size < self._file_offset:
            self._reload_full_log()
            return

        if size == self._file_offset:
            return

        try:
            with open(path, "rb") as f:
                f.seek(self._file_offset, os.SEEK_SET)
                chunk = f.read(size - self._file_offset)
                self._file_offset = f.tell()
        except OSError:
            return

        if not chunk:
            return

        combined = self._partial_bytes + chunk
        parts = combined.split(b"\n")
        self._partial_bytes = parts.pop()

        if not parts:
            return

        new_lines = [self._decode_bytes(part) for part in parts]
        self._lines.extend(new_lines)

        matching_new = [line for line in new_lines if self._matches_filter(line)]
        if matching_new:
            sb = self.log_view.verticalScrollBar()
            prev_scroll = sb.value()

            cursor = self.log_view.textCursor()
            cursor.movePosition(QTextCursor.End)
            prefix = "\n" if self.log_view.document().characterCount() > 1 or self.log_view.toPlainText() else ""
            cursor.insertText(prefix + "\n".join(matching_new))

            if self.chk_auto_scroll.isChecked():
                self._scroll_to_bottom()
            else:
                sb.setValue(prev_scroll)

        matched_count = sum(1 for line in self._lines if self._matches_filter(line))
        self._update_meta_label(matched_count)

    # ------------------------------------------------------------------
    # 交互操作
    # ------------------------------------------------------------------
    def _on_source_changed(self, route_key: str):
        if route_key not in self._sources or route_key == self._current_source:
            return
        self._current_source = route_key
        self._reload_full_log()

    def _on_always_on_top_changed(self, state: int):
        top_most = (state == Qt.Checked)
        was_visible = self.isVisible()
        self._reconfiguring_flags = True
        try:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, top_most)
            if was_visible:
                self.show()
                self.raise_()
        finally:
            self._reconfiguring_flags = False

    def clear_display(self):
        """仅清空窗口内存中的日志展示，不截断磁盘上的日志文件"""
        self._lines.clear()
        self.log_view.clear()
        self._update_meta_label(0)

    def _copy_logs(self):
        text = self.log_view.toPlainText()
        QApplication.clipboard().setText(text)
        InfoBar.success(
            title="已复制",
            content="当前显示的日志内容已复制到剪贴板。",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=2000,
            parent=self
        )

    def _open_log_location(self):
        path = self._active_log_path()
        target = path if os.path.exists(path) else PROJECT_ROOT
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def stop_watching(self, wait_workers: bool = False):
        if self._poll_timer.isActive():
            self._poll_timer.stop()
        if self._health_timer.isActive():
            self._health_timer.stop()
        if wait_workers and self._health_worker is not None and self._health_worker.isRunning():
            self._health_worker.wait(1500)

    def showEvent(self, event):
        super().showEvent(event)
        if self._reconfiguring_flags:
            return
        if not self._is_open:
            self._is_open = True
            if not self._has_loaded:
                self._reload_full_log()
            else:
                self._poll_log_file()
            self._poll_timer.start()
            self._health_timer.start()
            self._trigger_health_check()
            self.visibilityChanged.emit(True)

    def closeEvent(self, event):
        if not self._reconfiguring_flags:
            self.stop_watching()
            self._is_open = False
            self.visibilityChanged.emit(False)
        super().closeEvent(event)
