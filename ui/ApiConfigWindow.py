import os
from pathlib import Path
from PySide2.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, 
    QSizePolicy, QLabel, QFrame, QLineEdit
)
from PySide2.QtGui import QIcon, QPixmap, QColor
from PySide2.QtCore import Qt, Signal, QSize
from qfluentwidgets import (
    PushButton, PrimaryPushButton, CardWidget,
    SubtitleLabel, StrongBodyLabel, BodyLabel,
    SmoothScrollArea, LineEdit, CheckBox, InfoBar, InfoBarPosition,
    SwitchButton, IconWidget, FluentIcon, TransparentToolButton
)

from core.util.env_manager import read_env, write_env
import main

class ProviderCard(CardWidget):
    toggled_on = Signal(str)

    def __init__(self, name, default_cfg, env_vars, parent=None):
        super().__init__(parent)
        self.name = name
        self.default_cfg = default_cfg
        self.name_prefix = name.replace(" ", "_").replace("(", "").replace(")", "").upper()
        if self.name_prefix == "自定义":
            self.name_prefix = "CUSTOM"
            
        self.setBorderRadius(10)
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(16, 16, 16, 16)
        self.main_layout.setSpacing(12)
        
        # --- Header ---
        self.header_layout = QHBoxLayout()
        
        self.logo_label = QLabel()
        self.logo_label.setFixedSize(32, 32)
        self._update_logo(default_cfg["logo"])
        
        self.name_label = StrongBodyLabel(name)
        
        self.btn_expand = TransparentToolButton(FluentIcon.CHEVRON_DOWN_MED)
        self.btn_expand.setFixedSize(32, 32)
        self.btn_expand.clicked.connect(self.toggle_expand)
        
        self.switch_btn = SwitchButton()
        self.switch_btn.checkedChanged.connect(self._on_switch_changed)
        
        self.header_layout.addWidget(self.logo_label)
        self.header_layout.addSpacing(12)
        self.header_layout.addWidget(self.name_label)
        self.header_layout.addStretch(1)
        self.header_layout.addWidget(self.btn_expand)
        self.header_layout.addSpacing(12)
        self.header_layout.addWidget(self.switch_btn)
        
        self.main_layout.addLayout(self.header_layout)
        
        # --- Body (Form) ---
        self.body_frame = QFrame()
        self.body_layout = QVBoxLayout(self.body_frame)
        self.body_layout.setContentsMargins(44, 0, 0, 0) # align with text
        self.body_layout.setSpacing(12)
        
        self.form_layout = QFormLayout()
        self.form_layout.setSpacing(12)
        
        self.api_key = LineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.base_url = LineEdit()
        self.llm_model = LineEdit()
        
        self.form_layout.addRow("API Key", self.api_key)
        self.form_layout.addRow("Base URL", self.base_url)
        self.form_layout.addRow("对话模型", self.llm_model)
        
        self.body_layout.addLayout(self.form_layout)
        
        self.sync_checkbox = CheckBox("使用相同配置作为向量模型 (如果没有专属向量模型则勾选)")
        self.body_layout.addWidget(self.sync_checkbox)

        self.local_emb_checkbox = CheckBox("使用本地 BGE 模型 (bge-small-zh-v1.5, 免费且绝对隐私推荐)")
        self.local_emb_checkbox.setStyleSheet("CheckBox { color: #009FAA; font-weight: bold; }")
        self.body_layout.addWidget(self.local_emb_checkbox)
        
        self.emb_form = QFormLayout()
        self.emb_form.setSpacing(12)
        self.emb_api_key = LineEdit()
        self.emb_api_key.setEchoMode(QLineEdit.Password)
        self.emb_base_url = LineEdit()
        self.emb_model = LineEdit()
        
        self.emb_form.addRow("Emb Model", self.emb_model)
        self.emb_form.addRow("Emb API Key", self.emb_api_key)
        self.emb_form.addRow("Emb Base URL", self.emb_base_url)
        self.body_layout.addLayout(self.emb_form)
        
        self.sync_checkbox.stateChanged.connect(self._on_sync_toggled)
        self.local_emb_checkbox.stateChanged.connect(self._on_local_emb_toggled)
        self.sync_checkbox.setChecked(True)
        
        self.main_layout.addWidget(self.body_frame)
        
        self.body_frame.setVisible(False)
        self.is_expanded = False
        
        # Setup defaults or saved config
        self._load_config(env_vars)
        
    def _update_logo(self, logo_filename):
        logo_path = Path(f"resource/display/logos/{logo_filename}")
        if logo_path.exists() and logo_path.is_file():
            pixmap = QPixmap(str(logo_path))
            if not pixmap.isNull():
                pixmap = pixmap.scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.logo_label.setPixmap(pixmap)
                self.logo_label.setStyleSheet("background: transparent;")
                return
        self.logo_label.setStyleSheet("background-color: #EAEAEA; border-radius: 4px;")
        
    def toggle_expand(self):
        self.is_expanded = not self.is_expanded
        self.body_frame.setVisible(self.is_expanded)
        self.btn_expand.setIcon(FluentIcon.UP if self.is_expanded else FluentIcon.CHEVRON_DOWN_MED)
        
    def _on_switch_changed(self, is_checked):
        if is_checked:
            # Tell parent we are turned on
            self.toggled_on.emit(self.name)
            # Expand automatically when enabled if not expanded
            if not self.is_expanded:
                self.toggle_expand()
            self.setStyleSheet("CardWidget { border: 1px solid #009FAA; background-color: rgba(0, 159, 170, 0.05); }")
        else:
            self.setStyleSheet("CardWidget { border: none; background-color: transparent; }")
            if self.is_expanded:
                self.toggle_expand()
            
    def _on_local_emb_toggled(self):
        is_local = self.local_emb_checkbox.isChecked()
        if is_local:
            self.sync_checkbox.setChecked(False)
            self.sync_checkbox.setEnabled(False)
            self.emb_api_key.setEnabled(False)
            self.emb_base_url.setEnabled(False)
            self.emb_model.setEnabled(False)
            
            self.emb_api_key.setText("local-key")
            self.emb_base_url.setText("http://127.0.0.1:19999/v1")
            self.emb_model.setText("bge-small-zh-v1.5")
        else:
            self.sync_checkbox.setEnabled(True)
            self.emb_model.setEnabled(True)
            self._on_sync_toggled()

    def _on_sync_toggled(self):
        if self.local_emb_checkbox.isChecked():
            return
        sync = self.sync_checkbox.isChecked()
        self.emb_api_key.setEnabled(not sync)
        self.emb_base_url.setEnabled(not sync)
        if sync:
            self.emb_api_key.clear()
            self.emb_base_url.clear()

    def _load_config(self, env_vars):
        self.api_key.setText(env_vars.get(f"{self.name_prefix}_API_KEY", ""))
        self.base_url.setText(env_vars.get(f"{self.name_prefix}_BASE_URL", self.default_cfg["base_url"]))
        self.llm_model.setText(env_vars.get(f"{self.name_prefix}_LLM_MODEL", self.default_cfg["llm"]))
        self.emb_model.setText(env_vars.get(f"{self.name_prefix}_EMB_MODEL", self.default_cfg["emb"]))
        
        emb_api_key = env_vars.get(f"{self.name_prefix}_EMB_API_KEY", "")
        emb_base_url = env_vars.get(f"{self.name_prefix}_EMB_BASE_URL", "")
        
        if emb_base_url == "http://127.0.0.1:19999/v1" or emb_base_url == "http://localhost:19999/v1":
            self.local_emb_checkbox.setChecked(True)
        elif emb_api_key or emb_base_url:
            self.sync_checkbox.setChecked(False)
            self.emb_api_key.setText(emb_api_key)
            self.emb_base_url.setText(emb_base_url)
        else:
            self.sync_checkbox.setChecked(True)
            
        self._on_sync_toggled()


class ApiConfigWindow(QWidget):
    apiConfigChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("大模型 API 配置")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.resize(600, 750)
        self.setStyleSheet("ApiConfigWindow { background-color: #F5F5F5; }")

        self.presets = {
            "OpenAI": {"base_url": "https://api.openai.com/v1", "llm": "gpt-4o-mini", "emb": "text-embedding-3-small", "logo": "openai.png"},
            "MiniMax": {"base_url": "https://api.minimaxi.com/v1", "llm": "MiniMax-M2.7", "emb": "embo-01", "logo": "minimax.png"},
            "通义千问 (DashScope)": {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "llm": "qwen-plus", "emb": "text-embedding-v3", "logo": "dashscope.png"},
            "Kimi (Moonshot)": {"base_url": "https://api.moonshot.cn/v1", "llm": "moonshot-v1-8k", "emb": "", "logo": "moonshot.png"},
            "DeepSeek": {"base_url": "https://api.deepseek.com/v1", "llm": "deepseek-chat", "emb": "", "logo": "deepseek.png"},
            "自定义": {"base_url": "", "llm": "", "emb": "", "logo": "custom.png"}
        }
        
        self.cards = {}
        self._setup_ui()
        self._load_active_env()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = SmoothScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("""
            SmoothScrollArea { border: none; background-color: #F5F5F5; }
            QScrollBar:vertical { background: transparent; width: 8px; }
            QScrollBar::handle:vertical { background: #CCCCCC; border-radius: 4px; min-height: 30px; }
            QScrollBar::handle:vertical:hover { background: #AAAAAA; }
        """)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(12)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setAlignment(Qt.AlignTop)

        # 标题区域
        title_layout = QHBoxLayout()
        icon = IconWidget(FluentIcon.SETTING)
        icon.setFixedSize(24, 24)
        title_layout.addWidget(icon)
        title = SubtitleLabel("模型服务商配置")
        title_layout.addWidget(title)
        title_layout.addStretch(1)
        layout.addLayout(title_layout)
        layout.addWidget(BodyLabel("点击右侧开关快速启用相应的服务商，也可以点击向下箭头修改对应的 API 配置。"))
        layout.addSpacing(12)
        
        env_vars = read_env()
        
        for name, cfg in self.presets.items():
            card = ProviderCard(name, cfg, env_vars)
            card.toggled_on.connect(self._on_card_toggled_on)
            self.cards[name] = card
            layout.addWidget(card)

        # 底部操作区
        btn_layout = QHBoxLayout()
        self.btn_cancel = PushButton("取消")
        self.btn_save = PrimaryPushButton("保存并重启后端")
        
        self.btn_cancel.clicked.connect(self.close)
        self.btn_save.clicked.connect(self._save_and_apply)
        
        btn_layout.addStretch(1)
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addSpacing(16)
        layout.addLayout(btn_layout)

        scroll.setWidget(container)
        main_layout.addWidget(scroll)

    def _on_card_toggled_on(self, active_name):
        for name, card in self.cards.items():
            if name != active_name:
                card.switch_btn.blockSignals(True)
                card.switch_btn.setChecked(False)
                card.switch_btn.blockSignals(False)
                card._on_switch_changed(False)

    def _load_active_env(self):
        env_vars = read_env()
        active_provider = env_vars.get("ACTIVE_PROVIDER")
        
        if not active_provider or active_provider not in self.cards:
            current_url = env_vars.get("LLM_BASE_URL", "")
            active_provider = "自定义"
            for name, cfg in self.presets.items():
                if current_url and cfg["base_url"] == current_url and name != "自定义":
                    active_provider = name
                    break
        
        card = self.cards[active_provider]
        card.switch_btn.setChecked(True)
        
        # fallback initial populate
        if not card.api_key.text() and env_vars.get("LLM_API_KEY"):
            card.api_key.setText(env_vars.get("LLM_API_KEY"))
            card.base_url.setText(env_vars.get("LLM_BASE_URL", card.default_cfg["base_url"]))
            card.llm_model.setText(env_vars.get("LLM_MODEL", card.default_cfg["llm"]))
            card.emb_model.setText(env_vars.get("EMBEDDING_MODEL", card.default_cfg["emb"]))
            
            emb_key = env_vars.get("EMBEDDING_API_KEY", "")
            emb_url = env_vars.get("EMBEDDING_BASE_URL", "")
            
            if emb_url == "http://127.0.0.1:19999/v1" or emb_url == "http://localhost:19999/v1":
                card.local_emb_checkbox.setChecked(True)
            elif emb_key or emb_url:
                card.sync_checkbox.setChecked(False)
                card.emb_api_key.setText(emb_key)
                card.emb_base_url.setText(emb_url)

    def _save_and_apply(self):
        active_card = None
        for name, card in self.cards.items():
            if card.switch_btn.isChecked():
                active_card = card
                break
                
        if not active_card:
            active_card = self.cards["自定义"]
            
        updates = {
            "ACTIVE_PROVIDER": active_card.name,
            "LLM_API_KEY": active_card.api_key.text(),
            "LLM_BASE_URL": active_card.base_url.text(),
            "LLM_MODEL": active_card.llm_model.text(),
            "EMBEDDING_MODEL": active_card.emb_model.text()
        }
        
        if active_card.sync_checkbox.isChecked():
            updates["EMBEDDING_API_KEY"] = active_card.api_key.text()
            updates["EMBEDDING_BASE_URL"] = active_card.base_url.text()
        else:
            updates["EMBEDDING_API_KEY"] = active_card.emb_api_key.text()
            updates["EMBEDDING_BASE_URL"] = active_card.emb_base_url.text()
            
        for name, card in self.cards.items():
            prefix = card.name_prefix
            updates[f"{prefix}_API_KEY"] = card.api_key.text()
            updates[f"{prefix}_BASE_URL"] = card.base_url.text()
            updates[f"{prefix}_LLM_MODEL"] = card.llm_model.text()
            updates[f"{prefix}_EMB_MODEL"] = card.emb_model.text()
            if not card.sync_checkbox.isChecked():
                updates[f"{prefix}_EMB_API_KEY"] = card.emb_api_key.text()
                updates[f"{prefix}_EMB_BASE_URL"] = card.emb_base_url.text()
            else:
                updates[f"{prefix}_EMB_API_KEY"] = card.api_key.text()
                updates[f"{prefix}_EMB_BASE_URL"] = card.base_url.text()

        write_env(updates)
        
        InfoBar.success(
            title='保存成功',
            content='API 配置已保存，正在后台重启 Java 后端以生效。',
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=3000,
            parent=self
        )
        
        self.apiConfigChanged.emit()
        print("[info] APIConfigWindow: 调用 main.restart_backend()")
        main.restart_backend()
        
        from PySide2.QtCore import QTimer
        QTimer.singleShot(1500, self.close)
