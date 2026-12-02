import json
import time
import urllib.request
import urllib.error
from pathlib import Path

from PySide2.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QStackedWidget,
    QLabel, QFrame, QButtonGroup, QSizePolicy
)
from PySide2.QtGui import QIcon, QPixmap, QDesktopServices
from PySide2.QtCore import Qt, Signal, QThread, QUrl, QTimer

from qfluentwidgets import (
    PushButton, PrimaryPushButton, CardWidget,
    SubtitleLabel, StrongBodyLabel, BodyLabel, CaptionLabel,
    SmoothScrollArea, LineEdit, PasswordLineEdit, EditableComboBox,
    RadioButton, SegmentedWidget, IndeterminateProgressRing,
    InfoBar, InfoBarPosition, FluentIcon, HyperlinkButton,
    TransparentToolButton
)

from core.util.env_manager import read_env, write_env
from core.backend_manager import restart_backend


LOCAL_EMB_URL = "http://127.0.0.1:19999/v1"
LOCAL_EMB_KEY = "local-key"
LOCAL_EMB_MODEL = "bge-small-zh-v1.5"


PROVIDERS = [
    {
        "id": "MINIMAX",
        "legacy_prefixes": ["MINIMAX"],
        "name": "MiniMax",
        "badge_text": "MM",
        "badge_color": "#E84393",
        "base_url": "https://api.minimaxi.com/v1",
        "models": ["MiniMax-M2.7", "MiniMax-M2.5", "MiniMax-Text-01"],
        "default_emb": "embo-01",
        "logo": "minimax.png",
        "docs_url": "https://platform.minimaxi.com/user-center/basic-information/interface-key",
        "desc": "MiniMax 开放平台，支持 OpenAI 兼容协议与工具调用",
    },
    {
        "id": "OPENAI",
        "legacy_prefixes": ["OPENAI"],
        "name": "OpenAI",
        "badge_text": "OA",
        "badge_color": "#10A37F",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
        "default_emb": "text-embedding-3-small",
        "logo": "openai.png",
        "docs_url": "https://platform.openai.com/api-keys",
        "desc": "OpenAI 官方接口（也可填写兼容中转站地址）",
    },
    {
        "id": "DEEPSEEK",
        "legacy_prefixes": ["DEEPSEEK"],
        "name": "DeepSeek",
        "badge_text": "DS",
        "badge_color": "#4D6BFE",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-flash", "deepseek-v4-pro"],
        "default_emb": "",
        "logo": "deepseek.png",
        "docs_url": "https://platform.deepseek.com/api_keys",
        "desc": "深度求索 V4 系列接口（默认思考/非思考合一，不含向量模型）",
    },
    {
        "id": "DASHSCOPE",
        "legacy_prefixes": ["通义千问_DASHSCOPE", "DASHSCOPE"],
        "name": "通义千问 (DashScope)",
        "badge_text": "QW",
        "badge_color": "#615CED",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen-long"],
        "default_emb": "text-embedding-v3",
        "logo": "dashscope.png",
        "docs_url": "https://bailian.console.aliyun.com/?apiKey=1",
        "desc": "阿里云百炼通义千问兼容模式接口",
    },
    {
        "id": "MOONSHOT",
        "legacy_prefixes": ["KIMI_MOONSHOT", "MOONSHOT"],
        "name": "Kimi (Moonshot)",
        "badge_text": "KM",
        "badge_color": "#1F2329",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k2-0711-preview", "moonshot-v1-8k", "moonshot-v1-32k"],
        "default_emb": "",
        "logo": "moonshot.png",
        "docs_url": "https://platform.moonshot.cn/console/api-keys",
        "desc": "月之暗面 Kimi 开放平台（不含向量模型）",
    },
    {
        "id": "CUSTOM",
        "legacy_prefixes": ["CUSTOM", "自定义"],
        "name": "自定义服务商",
        "badge_text": "CU",
        "badge_color": "#009FAA",
        "base_url": "",
        "models": [],
        "default_emb": "",
        "logo": "custom.png",
        "docs_url": "",
        "desc": "任意兼容 OpenAI Chat Completions 协议的接口（如 Ollama / OneAPI / OpenRouter）",
    },
]

PROVIDER_BY_ID = {p["id"]: p for p in PROVIDERS}
PROVIDER_BY_NAME = {p["name"]: p for p in PROVIDERS}
# 兼容旧版 ACTIVE_PROVIDER="自定义"
PROVIDER_BY_NAME["自定义"] = PROVIDER_BY_ID["CUSTOM"]


def _normalize_base_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    for suffix in ("/chat/completions", "/embeddings", "/models"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]
    return url


def _build_avatar_label(provider: dict, size: int = 30) -> QLabel:
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignCenter)
    logo_path = Path(f"resource/display/logos/{provider['logo']}")
    if logo_path.exists() and logo_path.is_file():
        pixmap = QPixmap(str(logo_path))
        if not pixmap.isNull():
            pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lbl.setPixmap(pixmap)
            lbl.setStyleSheet("background: transparent;")
            return lbl

    radius = max(6, size // 4)
    font_size = max(10, int(size * 0.38))
    lbl.setText(provider["badge_text"])
    lbl.setStyleSheet(
        f"background-color: {provider['badge_color']}; color: #FFFFFF; "
        f"border-radius: {radius}px; font-weight: bold; font-size: {font_size}px;"
    )
    return lbl


class ApiTestWorker(QThread):
    """后台异步测试 LLM / Embedding 接口连通性或拉取模型列表"""
    finished_signal = Signal(bool, str, list)

    def __init__(self, mode: str, base_url: str, api_key: str, model: str = "", parent=None):
        super().__init__(parent)
        self.mode = mode  # "chat" | "models" | "embedding"
        self.base_url = _normalize_base_url(base_url)
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()

    def run(self):
        if not self.base_url:
            self.finished_signal.emit(False, "请先填写 Base URL", [])
            return

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        start_ts = time.perf_counter()
        try:
            if self.mode == "models":
                url = f"{self.base_url}/models"
                req = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=12) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                elapsed = int((time.perf_counter() - start_ts) * 1000)
                items = data.get("data", []) if isinstance(data, dict) else []
                model_ids = sorted({m.get("id", "") for m in items if isinstance(m, dict) and m.get("id")})
                if model_ids:
                    self.finished_signal.emit(True, f"已获取 {len(model_ids)} 个模型 ({elapsed} ms)", model_ids)
                else:
                    self.finished_signal.emit(True, f"接口连通，但未返回模型列表 ({elapsed} ms)", [])

            elif self.mode == "chat":
                if not self.model:
                    self.finished_signal.emit(False, "请先选择或填写对话模型", [])
                    return
                url = f"{self.base_url}/chat/completions"
                payload = json.dumps({
                    "model": self.model,
                    "messages": [{"role": "user", "content": "Hi"}],
                    "max_tokens": 5,
                }).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    resp.read()
                elapsed = int((time.perf_counter() - start_ts) * 1000)
                self.finished_signal.emit(True, f"连接成功 ({elapsed} ms)", [])

            elif self.mode == "embedding":
                if not self.model:
                    self.finished_signal.emit(False, "请先填写向量模型名", [])
                    return
                url = f"{self.base_url}/embeddings"
                payload = json.dumps({
                    "model": self.model,
                    "input": "hello",
                }).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                elapsed = int((time.perf_counter() - start_ts) * 1000)
                dim = ""
                try:
                    vec = data["data"][0]["embedding"]
                    dim = f"，维度 {len(vec)}"
                except Exception:
                    pass
                self.finished_signal.emit(True, f"向量接口可用 ({elapsed} ms{dim})", [])

        except urllib.error.HTTPError as e:
            detail = ""
            try:
                body = e.read().decode("utf-8", errors="replace")
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    err = parsed.get("error", {})
                    detail = err.get("message", "") if isinstance(err, dict) else str(err)
            except Exception:
                pass
            if e.code == 401:
                msg = "401 认证失败：API Key 无效或已过期"
            elif e.code == 404:
                msg = "404 路径不存在：请检查 Base URL 是否包含 /v1 或模型名是否正确"
            elif e.code == 429:
                msg = "429 请求受限：额度不足或触发限流"
            else:
                msg = f"HTTP {e.code}"
            if detail:
                msg = f"{msg} ({detail[:60]})"
            self.finished_signal.emit(False, msg, [])
        except urllib.error.URLError as e:
            self.finished_signal.emit(False, f"网络无法连接：{e.reason}", [])
        except Exception as e:
            self.finished_signal.emit(False, f"测试失败：{str(e)[:80]}", [])


class ProviderNavItem(QFrame):
    """左侧服务商导航项"""
    clicked = Signal(str)

    def __init__(self, provider: dict, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.provider_id = provider["id"]
        self._selected = False
        self._active = False
        self._configured = False

        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(52)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)

        self.avatar = _build_avatar_label(provider, size=28)
        layout.addWidget(self.avatar)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        short_name = provider["name"].split(" (")[0]
        self.name_label = StrongBodyLabel(short_name)
        self.name_label.setStyleSheet("font-size: 13px; color: #1F2329; background: transparent;")
        text_col.addWidget(self.name_label)

        self.sub_label = CaptionLabel("未配置")
        self.sub_label.setStyleSheet("font-size: 11px; color: #8C959F; background: transparent;")
        text_col.addWidget(self.sub_label)

        layout.addLayout(text_col, 1)

        self.active_badge = QLabel("使用中")
        self.active_badge.setAlignment(Qt.AlignCenter)
        self.active_badge.setFixedHeight(20)
        self.active_badge.setStyleSheet(
            "background-color: #E6F7F8; color: #00858F; border-radius: 10px; "
            "padding: 0 7px; font-size: 11px; font-weight: bold;"
        )
        self.active_badge.setVisible(False)
        layout.addWidget(self.active_badge)

        self._refresh_style()

    def set_state(self, selected: bool = None, active: bool = None, configured: bool = None):
        if selected is not None:
            self._selected = selected
        if active is not None:
            self._active = active
        if configured is not None:
            self._configured = configured

        self.active_badge.setVisible(self._active)
        if self._active:
            self.sub_label.setText("当前对话引擎")
            self.sub_label.setStyleSheet("font-size: 11px; color: #00858F; background: transparent;")
        elif self._configured:
            self.sub_label.setText("已配置 Key")
            self.sub_label.setStyleSheet("font-size: 11px; color: #52C41A; background: transparent;")
        else:
            self.sub_label.setText("未配置")
            self.sub_label.setStyleSheet("font-size: 11px; color: #8C959F; background: transparent;")
        self._refresh_style()

    def _refresh_style(self):
        if self._selected:
            self.setStyleSheet(
                "ProviderNavItem { background-color: #EDF6F7; border: 1px solid #009FAA; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "ProviderNavItem { background-color: transparent; border: 1px solid transparent; border-radius: 8px; }"
                "ProviderNavItem:hover { background-color: #F3F4F6; }"
            )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.provider_id)
        super().mousePressEvent(event)


class ApiConfigWindow(QWidget):
    apiConfigChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("大模型 API 配置")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.resize(860, 620)
        self.setMinimumSize(760, 540)
        self.setStyleSheet("ApiConfigWindow { background-color: #F6F7F9; }")

        # 内存中的配置草稿：{provider_id: {"api_key", "base_url", "llm_model"}}
        self.provider_data = {}
        self.nav_items = {}
        self.active_provider_id = "MINIMAX"
        self.selected_provider_id = "MINIMAX"
        self._loading_form = False
        self._llm_worker = None
        self._emb_worker = None

        self._load_env_to_state()
        self._setup_ui()
        self._select_provider(self.active_provider_id)
        self._sync_emb_ui()
        self._update_summary_label()

    # ------------------------------------------------------------------
    # 状态加载
    # ------------------------------------------------------------------
    def _get_provider_env(self, env_vars: dict, provider: dict, suffix: str, default: str = "") -> str:
        pid = provider["id"]
        if f"{pid}_{suffix}" in env_vars:
            return env_vars[f"{pid}_{suffix}"]
        for prefix in provider["legacy_prefixes"]:
            if f"{prefix}_{suffix}" in env_vars:
                return env_vars[f"{prefix}_{suffix}"]
        return default

    def _load_env_to_state(self):
        env_vars = read_env()

        # 1. 确定当前激活的 LLM 服务商
        raw_active = env_vars.get("ACTIVE_PROVIDER", "").strip()
        if raw_active in PROVIDER_BY_ID:
            self.active_provider_id = raw_active
        elif raw_active in PROVIDER_BY_NAME:
            self.active_provider_id = PROVIDER_BY_NAME[raw_active]["id"]
        else:
            current_url = _normalize_base_url(env_vars.get("LLM_BASE_URL", ""))
            matched = "CUSTOM"
            for p in PROVIDERS:
                if current_url and p["base_url"] and _normalize_base_url(p["base_url"]) == current_url:
                    matched = p["id"]
                    break
            self.active_provider_id = matched

        # 2. 加载各服务商凭证
        for p in PROVIDERS:
            pid = p["id"]
            default_model = p["models"][0] if p["models"] else ""
            self.provider_data[pid] = {
                "api_key": self._get_provider_env(env_vars, p, "API_KEY", ""),
                "base_url": self._get_provider_env(env_vars, p, "BASE_URL", p["base_url"]),
                "llm_model": self._get_provider_env(env_vars, p, "LLM_MODEL", default_model),
            }

        # 如果激活服务商自身字段为空，回退读取顶层 LLM_*
        active_entry = self.provider_data[self.active_provider_id]
        if not active_entry["api_key"] and env_vars.get("LLM_API_KEY"):
            active_entry["api_key"] = env_vars.get("LLM_API_KEY", "")
        if not active_entry["base_url"] and env_vars.get("LLM_BASE_URL"):
            active_entry["base_url"] = env_vars.get("LLM_BASE_URL", "")
        if not active_entry["llm_model"] and env_vars.get("LLM_MODEL"):
            active_entry["llm_model"] = env_vars.get("LLM_MODEL", "")

        # 3. 加载独立 Embedding 配置
        emb_url = _normalize_base_url(env_vars.get("EMBEDDING_BASE_URL", ""))
        emb_key = env_vars.get("EMBEDDING_API_KEY", "")
        emb_model = env_vars.get("EMBEDDING_MODEL", "")
        saved_mode = env_vars.get("EMBEDDING_MODE", "").strip().lower()

        if saved_mode in ("local", "reuse", "custom"):
            self.emb_mode = saved_mode
        elif emb_url in (LOCAL_EMB_URL, "http://localhost:19999/v1") or (not emb_url and not emb_model):
            self.emb_mode = "local"
        elif emb_url == _normalize_base_url(active_entry["base_url"]) and emb_key == active_entry["api_key"]:
            self.emb_mode = "reuse"
        else:
            self.emb_mode = "custom"

        self.emb_reuse_model = (
            emb_model if self.emb_mode == "reuse"
            else (PROVIDER_BY_ID[self.active_provider_id]["default_emb"] or "text-embedding-3-small")
        )
        self.emb_custom_key = emb_key if self.emb_mode == "custom" else ""
        self.emb_custom_url = emb_url if self.emb_mode == "custom" else ""
        self.emb_custom_model = emb_model if self.emb_mode == "custom" else ""

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------
    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # === 1. 顶部固定标题栏 ===
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setStyleSheet("#HeaderBar { background-color: #FFFFFF; border-bottom: 1px solid #E6E8EC; }")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 16, 24, 16)
        header_layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title_lbl = SubtitleLabel("模型与 API 配置")
        title_lbl.setStyleSheet("font-size: 18px; color: #1F2329; background: transparent;")
        self.summary_label = CaptionLabel("")
        self.summary_label.setStyleSheet("color: #6B7280; font-size: 12px; background: transparent;")
        title_col.addWidget(title_lbl)
        title_col.addWidget(self.summary_label)

        header_layout.addLayout(title_col, 1)

        self.segment = SegmentedWidget()
        self.segment.addItem("llm", "对话模型 (LLM)")
        self.segment.addItem("emb", "记忆向量 (Embedding)")
        self.segment.setCurrentItem("llm")
        self.segment.currentItemChanged.connect(self._on_tab_changed)
        header_layout.addWidget(self.segment)

        root_layout.addWidget(header)

        # === 2. 中间内容区 ===
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_llm_page())
        self.stack.addWidget(self._build_embedding_page())
        root_layout.addWidget(self.stack, 1)

        # === 3. 底部固定操作栏 ===
        footer = QFrame()
        footer.setObjectName("FooterBar")
        footer.setStyleSheet("#FooterBar { background-color: #FFFFFF; border-top: 1px solid #E6E8EC; }")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(24, 12, 24, 12)
        footer_layout.setSpacing(10)

        footer_hint = CaptionLabel("保存后将写入 .env 并自动重启 Java 后端使配置生效")
        footer_hint.setStyleSheet("color: #8C959F; background: transparent;")
        footer_layout.addWidget(footer_hint)
        footer_layout.addStretch(1)

        self.btn_cancel = PushButton("取消")
        self.btn_cancel.clicked.connect(self.close)
        self.btn_save = PrimaryPushButton("保存并应用")
        self.btn_save.clicked.connect(self._save_and_apply)

        footer_layout.addWidget(self.btn_cancel)
        footer_layout.addWidget(self.btn_save)
        root_layout.addWidget(footer)

    def _build_llm_page(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(16)

        # 左侧服务商列表卡片
        nav_card = CardWidget()
        nav_card.setBorderRadius(10)
        nav_card.setFixedWidth(225)
        nav_card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        nav_layout = QVBoxLayout(nav_card)
        nav_layout.setContentsMargins(10, 12, 10, 12)
        nav_layout.setSpacing(6)

        nav_title = CaptionLabel("模型服务商")
        nav_title.setStyleSheet("color: #8C959F; padding-left: 6px; font-weight: bold;")
        nav_layout.addWidget(nav_title)

        for p in PROVIDERS:
            item = ProviderNavItem(p)
            item.clicked.connect(self._select_provider)
            self.nav_items[p["id"]] = item
            nav_layout.addWidget(item)
        nav_layout.addStretch(1)

        layout.addWidget(nav_card)

        # 右侧配置详情区
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("SmoothScrollArea { border: none; background: transparent; }")

        detail_container = QWidget()
        detail_container.setStyleSheet("background: transparent;")
        detail_layout = QVBoxLayout(detail_container)
        detail_layout.setContentsMargins(0, 0, 2, 0)
        detail_layout.setSpacing(14)
        detail_layout.setAlignment(Qt.AlignTop)

        # 右侧卡片 1：服务商抬头与启用按钮
        info_card = CardWidget()
        info_card.setBorderRadius(10)
        info_card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        info_layout = QHBoxLayout(info_card)
        info_layout.setContentsMargins(18, 16, 18, 16)
        info_layout.setSpacing(12)

        self.detail_avatar_holder = QHBoxLayout()
        self.detail_avatar_holder.setContentsMargins(0, 0, 0, 0)
        info_layout.addLayout(self.detail_avatar_holder)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(2)
        self.detail_name_label = StrongBodyLabel("")
        self.detail_name_label.setStyleSheet("font-size: 16px; color: #1F2329;")
        self.detail_desc_label = CaptionLabel("")
        self.detail_desc_label.setStyleSheet("color: #6B7280;")
        self.detail_desc_label.setWordWrap(True)
        meta_col.addWidget(self.detail_name_label)
        meta_col.addWidget(self.detail_desc_label)
        info_layout.addLayout(meta_col, 1)

        self.btn_set_active = PrimaryPushButton("设为当前服务商")
        self.btn_set_active.clicked.connect(self._set_selected_as_active)
        info_layout.addWidget(self.btn_set_active)

        self.active_status_pill = QLabel("✓ 当前已启用")
        self.active_status_pill.setAlignment(Qt.AlignCenter)
        self.active_status_pill.setFixedHeight(32)
        self.active_status_pill.setStyleSheet(
            "background-color: #E6F7F8; color: #00858F; border: 1px solid #99DFE3; "
            "border-radius: 6px; padding: 0 12px; font-weight: bold; font-size: 12px;"
        )
        info_layout.addWidget(self.active_status_pill)

        detail_layout.addWidget(info_card)

        # 右侧卡片 2：API 凭证与模型表单
        form_card = CardWidget()
        form_card.setBorderRadius(10)
        form_card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        form_card_layout = QVBoxLayout(form_card)
        form_card_layout.setContentsMargins(20, 18, 20, 18)
        form_card_layout.setSpacing(14)

        # 标题 + 获取 Key 链接
        sec_header = QHBoxLayout()
        sec_title = StrongBodyLabel("接口凭证与对话模型")
        sec_header.addWidget(sec_title)
        sec_header.addStretch(1)
        self.btn_get_key = HyperlinkButton("", "获取 API Key ↗", self)
        self.btn_get_key.clicked.connect(self._open_provider_docs)
        sec_header.addWidget(self.btn_get_key)
        form_card_layout.addLayout(sec_header)

        form = QFormLayout()
        form.setSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.input_api_key = PasswordLineEdit()
        self.input_api_key.setMinimumWidth(0)
        self.input_api_key.setPlaceholderText("填写该服务商的 API Key（sk-...）")
        self.input_api_key.textChanged.connect(self._on_llm_form_changed)
        form.addRow("API Key", self.input_api_key)

        url_col = QVBoxLayout()
        url_col.setSpacing(4)
        self.input_base_url = LineEdit()
        self.input_base_url.setMinimumWidth(0)
        self.input_base_url.setPlaceholderText("例如 https://api.openai.com/v1")
        self.input_base_url.textChanged.connect(self._on_llm_form_changed)
        self.url_preview_label = CaptionLabel("")
        self.url_preview_label.setStyleSheet("color: #8C959F; font-size: 11px;")
        self.url_preview_label.setWordWrap(True)
        url_col.addWidget(self.input_base_url)
        url_col.addWidget(self.url_preview_label)
        form.addRow("Base URL", url_col)

        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self.combo_llm_model = EditableComboBox()
        self.combo_llm_model.setMinimumWidth(0)
        self.combo_llm_model.setPlaceholderText("选择或输入模型 ID")
        self.combo_llm_model.currentTextChanged.connect(self._on_llm_form_changed)
        model_row.addWidget(self.combo_llm_model, 1)

        self.btn_fetch_models = PushButton(FluentIcon.SYNC, "拉取模型")
        self.btn_fetch_models.setToolTip("调用 /models 接口获取当前服务商可用模型列表")
        self.btn_fetch_models.clicked.connect(self._fetch_models)
        model_row.addWidget(self.btn_fetch_models)
        form.addRow("对话模型", model_row)

        form_card_layout.addLayout(form)

        # 分隔线
        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setStyleSheet("background-color: #EEF0F4; max-height: 1px; border: none;")
        form_card_layout.addWidget(divider)

        # 连接测试条
        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.btn_test_llm = PushButton(FluentIcon.SEND, "测试连接")
        self.btn_test_llm.clicked.connect(self._test_llm_connection)
        test_row.addWidget(self.btn_test_llm)

        self.llm_spinner = IndeterminateProgressRing()
        self.llm_spinner.setFixedSize(18, 18)
        self.llm_spinner.setStrokeWidth(2)
        self.llm_spinner.setVisible(False)
        test_row.addWidget(self.llm_spinner)

        self.llm_test_status = CaptionLabel("点击「测试连接」可提前验证 Key 与模型是否可用")
        self.llm_test_status.setStyleSheet("color: #8C959F;")
        self.llm_test_status.setWordWrap(True)
        test_row.addWidget(self.llm_test_status, 1)

        form_card_layout.addLayout(test_row)
        detail_layout.addWidget(form_card)

        scroll.setWidget(detail_container)
        layout.addWidget(scroll, 1)
        return page

    def _build_embedding_page(self) -> QWidget:
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("SmoothScrollArea { border: none; background: transparent; }")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignTop)

        intro = BodyLabel("记忆向量模型用于长期记忆（RAG）的语义检索，与对话模型完全解耦，切换对话服务商时无需重复配置。")
        intro.setStyleSheet("color: #4B5563;")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # 模式选择卡片
        mode_card = CardWidget()
        mode_card.setBorderRadius(10)
        mode_card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        mode_layout = QVBoxLayout(mode_card)
        mode_layout.setContentsMargins(20, 18, 20, 18)
        mode_layout.setSpacing(12)

        mode_layout.addWidget(StrongBodyLabel("选择向量模型来源"))

        self.emb_btn_group = QButtonGroup(self)

        self.radio_emb_local = RadioButton("本地 BGE 模型（推荐 · 免费且保护隐私）")
        local_hint = CaptionLabel("    使用内置 MCP 服务运行 bge-small-zh-v1.5（127.0.0.1:19999/v1），无需额外费用。")
        local_hint.setStyleSheet("color: #6B7280;")
        local_hint.setWordWrap(True)

        self.radio_emb_reuse = RadioButton("复用当前对话服务商的 API Key 与 Base URL")
        reuse_hint = CaptionLabel("    适合 OpenAI、通义千问、MiniMax 等同时提供对话与向量接口的服务商。")
        reuse_hint.setStyleSheet("color: #6B7280;")
        reuse_hint.setWordWrap(True)

        self.radio_emb_custom = RadioButton("使用独立的云端/本地向量服务")
        custom_hint = CaptionLabel("    适合 DeepSeek / Kimi 等无向量接口的对话模型，单独搭配其他 Embedding API。")
        custom_hint.setStyleSheet("color: #6B7280;")
        custom_hint.setWordWrap(True)

        self.emb_btn_group.addButton(self.radio_emb_local)
        self.emb_btn_group.addButton(self.radio_emb_reuse)
        self.emb_btn_group.addButton(self.radio_emb_custom)

        for radio, hint in (
            (self.radio_emb_local, local_hint),
            (self.radio_emb_reuse, reuse_hint),
            (self.radio_emb_custom, custom_hint),
        ):
            mode_layout.addWidget(radio)
            mode_layout.addWidget(hint)
            radio.toggled.connect(self._on_emb_mode_changed)

        layout.addWidget(mode_card)

        # 参数配置卡片（根据模式动态显示）
        self.emb_detail_card = CardWidget()
        self.emb_detail_card.setBorderRadius(10)
        self.emb_detail_card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        emb_detail_layout = QVBoxLayout(self.emb_detail_card)
        emb_detail_layout.setContentsMargins(20, 18, 20, 18)
        emb_detail_layout.setSpacing(12)

        self.emb_detail_title = StrongBodyLabel("向量服务参数")
        emb_detail_layout.addWidget(self.emb_detail_title)

        # 本地模式状态提示
        self.local_info_box = QLabel(
            f"✓ 已自动指向本地向量引擎：{LOCAL_EMB_URL}\n"
            f"  模型名称：{LOCAL_EMB_MODEL}（随桌宠自动启动，无需填写密钥）"
        )
        self.local_info_box.setStyleSheet(
            "background-color: #F0FAFB; color: #006D75; border: 1px solid #B5EAEF; "
            "border-radius: 8px; padding: 12px; font-size: 12px;"
        )
        self.local_info_box.setWordWrap(True)
        emb_detail_layout.addWidget(self.local_info_box)

        # 复用/自定义表单
        self.emb_form_widget = QWidget()
        emb_form = QFormLayout(self.emb_form_widget)
        emb_form.setContentsMargins(0, 0, 0, 0)
        emb_form.setSpacing(12)
        emb_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        emb_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.input_emb_model = EditableComboBox()
        self.input_emb_model.addItems(["text-embedding-3-small", "text-embedding-v3", "embo-01", "BAAI/bge-m3"])
        self.input_emb_model.setPlaceholderText("填写向量模型名，例如 text-embedding-3-small")
        self.input_emb_model.currentTextChanged.connect(self._on_emb_inputs_changed)

        self.input_emb_key = PasswordLineEdit()
        self.input_emb_key.setPlaceholderText("填写向量服务的 API Key")
        self.input_emb_key.textChanged.connect(self._on_emb_inputs_changed)

        self.input_emb_url = LineEdit()
        self.input_emb_url.setPlaceholderText("例如 https://api.openai.com/v1")
        self.input_emb_url.textChanged.connect(self._on_emb_inputs_changed)

        self.lbl_emb_key = BodyLabel("Emb API Key")
        self.lbl_emb_url = BodyLabel("Emb Base URL")

        emb_form.addRow("向量模型", self.input_emb_model)
        emb_form.addRow(self.lbl_emb_key, self.input_emb_key)
        emb_form.addRow(self.lbl_emb_url, self.input_emb_url)
        emb_detail_layout.addWidget(self.emb_form_widget)

        # 向量测试行
        emb_test_row = QHBoxLayout()
        emb_test_row.setSpacing(10)
        self.btn_test_emb = PushButton(FluentIcon.SEND, "测试向量接口")
        self.btn_test_emb.clicked.connect(self._test_emb_connection)
        emb_test_row.addWidget(self.btn_test_emb)

        self.emb_spinner = IndeterminateProgressRing()
        self.emb_spinner.setFixedSize(18, 18)
        self.emb_spinner.setStrokeWidth(2)
        self.emb_spinner.setVisible(False)
        emb_test_row.addWidget(self.emb_spinner)

        self.emb_test_status = CaptionLabel("可验证向量接口是否正常返回向量维度")
        self.emb_test_status.setStyleSheet("color: #8C959F;")
        self.emb_test_status.setWordWrap(True)
        emb_test_row.addWidget(self.emb_test_status, 1)

        emb_detail_layout.addLayout(emb_test_row)
        layout.addWidget(self.emb_detail_card)

        scroll.setWidget(container)
        return scroll

    # ------------------------------------------------------------------
    # 交互逻辑：LLM 页
    # ------------------------------------------------------------------
    def _on_tab_changed(self, route_key: str):
        self.stack.setCurrentIndex(0 if route_key == "llm" else 1)

    def _select_provider(self, provider_id: str):
        self.selected_provider_id = provider_id
        provider = PROVIDER_BY_ID[provider_id]
        data = self.provider_data[provider_id]

        # 刷新左侧导航高亮
        for pid, item in self.nav_items.items():
            item.set_state(
                selected=(pid == provider_id),
                active=(pid == self.active_provider_id),
                configured=bool(self.provider_data[pid]["api_key"].strip()),
            )

        # 刷新右侧头部
        while self.detail_avatar_holder.count():
            child = self.detail_avatar_holder.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self.detail_avatar_holder.addWidget(_build_avatar_label(provider, size=38))

        self.detail_name_label.setText(provider["name"])
        self.detail_desc_label.setText(provider["desc"])
        self.btn_get_key.setVisible(bool(provider["docs_url"]))

        is_active = (provider_id == self.active_provider_id)
        self.btn_set_active.setVisible(not is_active)
        self.active_status_pill.setVisible(is_active)

        # 填充表单
        self._loading_form = True
        self.input_api_key.setText(data["api_key"])
        self.input_base_url.setText(data["base_url"])

        self.combo_llm_model.clear()
        if provider["models"]:
            self.combo_llm_model.addItems(provider["models"])
        self.combo_llm_model.setText(data["llm_model"])
        self._loading_form = False

        self._update_url_preview()
        self.llm_test_status.setText("点击「测试连接」可提前验证 Key 与模型是否可用")
        self.llm_test_status.setStyleSheet("color: #8C959F;")

    def _on_llm_form_changed(self):
        if self._loading_form:
            return
        data = self.provider_data[self.selected_provider_id]
        data["api_key"] = self.input_api_key.text().strip()
        data["base_url"] = self.input_base_url.text().strip()
        data["llm_model"] = self.combo_llm_model.text().strip()

        self.nav_items[self.selected_provider_id].set_state(
            configured=bool(data["api_key"])
        )
        self._update_url_preview()
        self._update_summary_label()

    def _update_url_preview(self):
        norm = _normalize_base_url(self.input_base_url.text())
        if norm:
            self.url_preview_label.setText(f"请求预览：{norm}/chat/completions")
        else:
            self.url_preview_label.setText("请输入完整的 API Base URL（通常以 /v1 结尾）")

    def _set_selected_as_active(self):
        self.active_provider_id = self.selected_provider_id
        self._select_provider(self.selected_provider_id)
        self._update_summary_label()
        InfoBar.info(
            title="已切换当前服务商",
            content=f"已选中 {PROVIDER_BY_ID[self.active_provider_id]['name']}，点击右下角「保存并应用」生效。",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=2500,
            parent=self,
        )

    def _open_provider_docs(self):
        url = PROVIDER_BY_ID[self.selected_provider_id].get("docs_url", "")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    # ------------------------------------------------------------------
    # 交互逻辑：Embedding 页
    # ------------------------------------------------------------------
    def _sync_emb_ui(self):
        self._loading_form = True
        if self.emb_mode == "local":
            self.radio_emb_local.setChecked(True)
        elif self.emb_mode == "reuse":
            self.radio_emb_reuse.setChecked(True)
        else:
            self.radio_emb_custom.setChecked(True)
        self._loading_form = False
        self._apply_emb_mode_visibility()

    def _on_emb_mode_changed(self):
        if self._loading_form:
            return
        if self.radio_emb_local.isChecked():
            self.emb_mode = "local"
        elif self.radio_emb_reuse.isChecked():
            self.emb_mode = "reuse"
        elif self.radio_emb_custom.isChecked():
            self.emb_mode = "custom"
        self._apply_emb_mode_visibility()
        self._update_summary_label()

    def _apply_emb_mode_visibility(self):
        self._loading_form = True
        is_local = self.emb_mode == "local"
        is_custom = self.emb_mode == "custom"

        self.local_info_box.setVisible(is_local)
        self.emb_form_widget.setVisible(not is_local)
        self.lbl_emb_key.setVisible(is_custom)
        self.input_emb_key.setVisible(is_custom)
        self.lbl_emb_url.setVisible(is_custom)
        self.input_emb_url.setVisible(is_custom)

        if self.emb_mode == "reuse":
            self.input_emb_model.setText(self.emb_reuse_model)
        elif self.emb_mode == "custom":
            self.input_emb_model.setText(self.emb_custom_model)
            self.input_emb_key.setText(self.emb_custom_key)
            self.input_emb_url.setText(self.emb_custom_url)
        self._loading_form = False

    def _on_emb_inputs_changed(self):
        if self._loading_form:
            return
        if self.emb_mode == "reuse":
            self.emb_reuse_model = self.input_emb_model.text().strip()
        elif self.emb_mode == "custom":
            self.emb_custom_model = self.input_emb_model.text().strip()
            self.emb_custom_key = self.input_emb_key.text().strip()
            self.emb_custom_url = self.input_emb_url.text().strip()
        self._update_summary_label()

    def _update_summary_label(self):
        p = PROVIDER_BY_ID[self.active_provider_id]
        llm_model = self.provider_data[self.active_provider_id]["llm_model"] or "未填模型"
        if self.emb_mode == "local":
            emb_desc = f"本地 {LOCAL_EMB_MODEL}"
        elif self.emb_mode == "reuse":
            emb_desc = f"复用对话接口 ({self.emb_reuse_model or '未填'})"
        else:
            emb_desc = f"自定义 ({self.emb_custom_model or '未填'})"
        self.summary_label.setText(f"当前对话：{p['name']} · {llm_model}   |   记忆向量：{emb_desc}")

    # ------------------------------------------------------------------
    # 异步测试与拉取模型
    # ------------------------------------------------------------------
    def _set_llm_busy(self, busy: bool, text: str = ""):
        self.btn_test_llm.setEnabled(not busy)
        self.btn_fetch_models.setEnabled(not busy)
        self.llm_spinner.setVisible(busy)
        if text:
            self.llm_test_status.setText(text)
            self.llm_test_status.setStyleSheet("color: #6B7280;")

    def _test_llm_connection(self):
        data = self.provider_data[self.selected_provider_id]
        self._set_llm_busy(True, "正在测试对话接口连通性...")
        self._llm_worker = ApiTestWorker("chat", data["base_url"], data["api_key"], data["llm_model"], self)
        self._llm_worker.finished_signal.connect(self._on_llm_test_done)
        self._llm_worker.start()

    def _fetch_models(self):
        data = self.provider_data[self.selected_provider_id]
        self._set_llm_busy(True, "正在从 /models 拉取可用模型列表...")
        self._llm_worker = ApiTestWorker("models", data["base_url"], data["api_key"], "", self)
        self._llm_worker.finished_signal.connect(self._on_models_fetched)
        self._llm_worker.start()

    def _on_llm_test_done(self, ok: bool, msg: str, _models: list):
        self._set_llm_busy(False)
        prefix = "✓ " if ok else "✗ "
        self.llm_test_status.setText(prefix + msg)
        self.llm_test_status.setStyleSheet("color: #16A34A; font-weight: bold;" if ok else "color: #DC2626;")

    def _on_models_fetched(self, ok: bool, msg: str, models: list):
        self._set_llm_busy(False)
        prefix = "✓ " if ok else "✗ "
        self.llm_test_status.setText(prefix + msg)
        self.llm_test_status.setStyleSheet("color: #16A34A;" if ok else "color: #DC2626;")
        if ok and models:
            current = self.combo_llm_model.text().strip()
            existing = PROVIDER_BY_ID[self.selected_provider_id]["models"]
            merged = list(dict.fromkeys(existing + models))
            self._loading_form = True
            self.combo_llm_model.clear()
            self.combo_llm_model.addItems(merged)
            self.combo_llm_model.setText(current or merged[0])
            self._loading_form = False
            self._on_llm_form_changed()

    def _resolve_active_emb_config(self):
        if self.emb_mode == "local":
            return LOCAL_EMB_URL, LOCAL_EMB_KEY, LOCAL_EMB_MODEL
        if self.emb_mode == "reuse":
            active = self.provider_data[self.active_provider_id]
            return _normalize_base_url(active["base_url"]), active["api_key"], self.emb_reuse_model
        return _normalize_base_url(self.emb_custom_url), self.emb_custom_key, self.emb_custom_model

    def _test_emb_connection(self):
        url, key, model = self._resolve_active_emb_config()
        self.btn_test_emb.setEnabled(False)
        self.emb_spinner.setVisible(True)
        self.emb_test_status.setText("正在测试向量接口...")
        self.emb_test_status.setStyleSheet("color: #6B7280;")

        self._emb_worker = ApiTestWorker("embedding", url, key, model, self)
        self._emb_worker.finished_signal.connect(self._on_emb_test_done)
        self._emb_worker.start()

    def _on_emb_test_done(self, ok: bool, msg: str, _models: list):
        self.btn_test_emb.setEnabled(True)
        self.emb_spinner.setVisible(False)
        prefix = "✓ " if ok else "✗ "
        self.emb_test_status.setText(prefix + msg)
        self.emb_test_status.setStyleSheet("color: #16A34A; font-weight: bold;" if ok else "color: #DC2626;")

    # ------------------------------------------------------------------
    # 保存并应用
    # ------------------------------------------------------------------
    def _save_and_apply(self):
        active = self.provider_data[self.active_provider_id]
        active_provider = PROVIDER_BY_ID[self.active_provider_id]

        if not active["base_url"] or not active["llm_model"]:
            InfoBar.warning(
                title="配置不完整",
                content=f"当前启用的 {active_provider['name']} 缺少 Base URL 或对话模型名称。",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3500,
                parent=self,
            )
            self.segment.setCurrentItem("llm")
            self._select_provider(self.active_provider_id)
            return

        emb_url, emb_key, emb_model = self._resolve_active_emb_config()

        updates = {
            "ACTIVE_PROVIDER": self.active_provider_id,
            "LLM_API_KEY": active["api_key"],
            "LLM_BASE_URL": _normalize_base_url(active["base_url"]),
            "LLM_MODEL": active["llm_model"],
            "EMBEDDING_MODE": self.emb_mode,
            "EMBEDDING_API_KEY": emb_key,
            "EMBEDDING_BASE_URL": emb_url,
            "EMBEDDING_MODEL": emb_model,
        }

        # 保存各服务商配置（使用纯英文前缀，避免中文环境变量名）
        for p in PROVIDERS:
            pid = p["id"]
            d = self.provider_data[pid]
            updates[f"{pid}_API_KEY"] = d["api_key"]
            updates[f"{pid}_BASE_URL"] = _normalize_base_url(d["base_url"])
            updates[f"{pid}_LLM_MODEL"] = d["llm_model"]

        write_env(updates)

        InfoBar.success(
            title="保存成功",
            content=f"已切换到 {active_provider['name']} ({active['llm_model']})，正在后台重启 Java 后端...",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=3000,
            parent=self,
        )

        self.apiConfigChanged.emit()
        print("[info] ApiConfigWindow: 调用 backend_manager.restart_backend()")
        restart_backend()

        QTimer.singleShot(1400, self.close)
