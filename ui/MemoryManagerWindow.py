import requests
from PySide2.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox
)
from PySide2.QtGui import QIcon
from PySide2.QtCore import Qt
from qfluentwidgets import (
    SubtitleLabel, BodyLabel, PushButton, PrimaryPushButton,
    LineEdit, InfoBar, InfoBarPosition
)

BACKEND_URL = "http://127.0.0.1:8080"


class MemoryManagerWindow(QWidget):
    """长期记忆管理窗口：查看、筛选、删除 RAG 记忆"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("长期记忆管理")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.resize(560, 520)
        self.setStyleSheet("MemoryManagerWindow { background-color: #F5F5F5; }")

        self._memories = []
        self._init_ui()
        self.load_memories()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        layout.addWidget(SubtitleLabel("长期记忆管理"))
        self.count_label = BodyLabel("正在加载记忆...")
        self.count_label.setStyleSheet("color: #666;")
        layout.addWidget(self.count_label)

        # 搜索框 + 刷新
        top_row = QHBoxLayout()
        self.search_input = LineEdit()
        self.search_input.setPlaceholderText("输入关键词筛选记忆...")
        self.search_input.textChanged.connect(self._render_list)
        top_row.addWidget(self.search_input, 1)

        self.btn_refresh = PushButton("刷新")
        self.btn_refresh.clicked.connect(self.load_memories)
        top_row.addWidget(self.btn_refresh)
        layout.addLayout(top_row)

        # 记忆列表
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 10px;
                padding: 6px;
                font-size: 13px;
            }
            QListWidget::item {
                padding: 10px 8px;
                border-bottom: 1px solid #F3F4F6;
            }
            QListWidget::item:selected {
                background-color: #FFF0F3;
                color: #1F2329;
                border-radius: 6px;
            }
        """)
        layout.addWidget(self.list_widget, 1)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        self.btn_delete = PrimaryPushButton("删除选中")
        self.btn_delete.clicked.connect(self._delete_selected)

        self.btn_clear = PushButton("清空全部记忆")
        self.btn_clear.clicked.connect(self._clear_all)

        btn_row.addWidget(self.btn_delete)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_clear)
        layout.addLayout(btn_row)

    def load_memories(self):
        try:
            resp = requests.get(f"{BACKEND_URL}/api/memories", timeout=5)
            resp.raise_for_status()
            self._memories = resp.json()
            self.count_label.setText(f"共 {len(self._memories)} 条长期记忆")
            self._render_list()
        except Exception as e:
            self._memories = []
            self.list_widget.clear()
            self.count_label.setText("无法连接后端加载记忆（请确认 Java 后端已运行）")
            InfoBar.error(
                title="加载失败",
                content=str(e),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )

    def _render_list(self):
        keyword = self.search_input.text().strip().lower()
        self.list_widget.clear()
        for mem in self._memories:
            content = mem.get("content", "")
            created_at = mem.get("createdAt", "")
            if keyword and keyword not in content.lower():
                continue
            text = f"{content}\n[{created_at}]" if created_at else content
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, mem.get("id"))
            self.list_widget.addItem(item)

    def _delete_selected(self):
        item = self.list_widget.currentItem()
        if not item:
            return
        mem_id = item.data(Qt.UserRole)
        try:
            resp = requests.delete(f"{BACKEND_URL}/api/memories/{mem_id}", timeout=5)
            resp.raise_for_status()
            InfoBar.success(
                title="已删除",
                content="选中的记忆已删除。",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            self.load_memories()
        except Exception as e:
            InfoBar.error(
                title="删除失败",
                content=str(e),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )

    def _clear_all(self):
        if not self._memories:
            return
        reply = QMessageBox.question(
            self,
            "确认清空",
            "确定要清空所有长期记忆吗？此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        try:
            resp = requests.delete(f"{BACKEND_URL}/api/memories", timeout=5)
            resp.raise_for_status()
            InfoBar.success(
                title="已清空",
                content="所有长期记忆已清空。",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            self.load_memories()
        except Exception as e:
            InfoBar.error(
                title="清空失败",
                content=str(e),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )
