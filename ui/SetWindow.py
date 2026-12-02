import json
from pathlib import Path
from PySide2.QtWidgets import (
    QWidget, QFileDialog, QVBoxLayout, QHBoxLayout,
    QFormLayout, QStackedWidget, QFrame, QLabel,
    QButtonGroup, QMessageBox, QSizePolicy
)
from PySide2.QtGui import QIcon
from PySide2.QtCore import Qt, Signal
from qfluentwidgets import (
    PushButton, PrimaryPushButton, ComboBox,
    RadioButton, Slider, CardWidget, SwitchButton,
    SubtitleLabel, StrongBodyLabel, BodyLabel, CaptionLabel,
    SmoothScrollArea, SegmentedWidget, IconWidget, FluentIcon,
    InfoBar, InfoBarPosition
)
from core.config import config
from core.util.load_persona import list_personas, PERSONA_DIR


class AutoHeightStackedWidget(QStackedWidget):
    """高度自适应当前页的 QStackedWidget，避免较短页面下方出现大块留白"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(self._on_current_changed)

    def _on_current_changed(self, _index):
        for i in range(self.count()):
            w = self.widget(i)
            policy = QSizePolicy.Preferred if i == self.currentIndex() else QSizePolicy.Ignored
            w.setSizePolicy(QSizePolicy.Expanding, policy)
            w.adjustSize()
        self.updateGeometry()

    def sizeHint(self):
        if self.currentWidget():
            return self.currentWidget().sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self):
        if self.currentWidget():
            return self.currentWidget().minimumSizeHint()
        return super().minimumSizeHint()


class RenderModeCard(QFrame):
    """可点击的渲染模式选择卡片"""
    clicked = Signal(str)

    def __init__(self, mode: str, title: str, desc: str, icon, parent=None):
        super().__init__(parent)
        self.mode = mode
        self._selected = False
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.icon_widget = IconWidget(icon)
        self.icon_widget.setFixedSize(18, 18)
        self.title_label = StrongBodyLabel(title)
        self.title_label.setStyleSheet("font-size: 13px; color: #1F2329; background: transparent;")
        top_row.addWidget(self.icon_widget)
        top_row.addWidget(self.title_label, 1)

        self.check_dot = QLabel("●")
        self.check_dot.setStyleSheet("color: #009FAA; font-size: 12px; background: transparent;")
        self.check_dot.setVisible(False)
        top_row.addWidget(self.check_dot)
        layout.addLayout(top_row)

        self.desc_label = CaptionLabel(desc)
        self.desc_label.setStyleSheet("color: #6B7280; font-size: 11px; background: transparent;")
        self.desc_label.setWordWrap(True)
        layout.addWidget(self.desc_label)

        self._refresh_style()

    def set_selected(self, selected: bool):
        self._selected = selected
        self.check_dot.setVisible(selected)
        self._refresh_style()

    def _refresh_style(self):
        if self._selected:
            self.setStyleSheet(
                "RenderModeCard { background-color: #EDF6F7; border: 1.5px solid #009FAA; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "RenderModeCard { background-color: #F9FAFB; border: 1px solid #E5E7EB; border-radius: 8px; }"
                "RenderModeCard:hover { background-color: #F3F4F6; border: 1px solid #CBD5E1; }"
            )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.mode)
        super().mousePressEvent(event)


class SetWindow(QWidget):
    imageChanged = Signal(int)
    sizeChanged = Signal(int)
    # modeChanged 信号: (mode, character_id)
    # mode: 0=手动选择, 1=指定角色随机衣服, 2=全部随机
    # character_id: 仅在 mode=1 时有效
    modeChanged = Signal(int, int)

    # Live2D 相关信号
    live2dModelChanged = Signal(str)   # 用户导入了新的 Live2D 模型目录
    renderModeChanged = Signal(str)    # 用户切换了渲染模式 ("livesd" / "live2d")

    # API 配置更新信号 & 人设切换信号 & 调试日志开关
    apiConfigChanged = Signal()
    personaChanged = Signal(str)
    debugLogToggled = Signal(bool)

    # 模式: 0=手动选择, 1=指定角色随机衣服, 2=全部随机
    MODE_MANUAL = 0
    MODE_CHAR_RANDOM = 1
    MODE_ALL_RANDOM = 2

    # 角色列表（与 ui 文件中的顺序一致）
    CHARACTER_NAMES = [
        "户山香澄", "花园多惠", "牛込里美", "山吹沙绫", "市谷有咲",
        "美竹兰", "青叶摩卡", "上原绯玛丽", "宇田川巴", "羽泽鸫",
        "丸山彩", "冰川日菜", "白鹭千圣", "大和麻弥", "若宫伊芙",
        "湊友希那", "冰川纱夜", "今井莉莎", "宇田川亚子", "白金燐子",
        "弦卷心", "濑田薰", "北泽育美", "松原花音", "奥泽美咲",
        "仓田真白", "桐谷透子", "广町七深", "二叶筑紫", "八潮瑠唯",
        "和奏瑞依", "朝日六花", "佐藤益木", "鳰原令王那", "珠手知由",
        "高松灯", "千早爱音", "要乐奈", "长崎爽世", "椎名立希",
    ]

    def __init__(self):
        super().__init__()

        self.setWindowTitle("桌宠设置")
        self.setWindowIcon(QIcon("resource/display/ran.ico"))
        self.resize(540, 620)
        self.setMinimumSize(480, 540)
        self.setStyleSheet("SetWindow { background-color: #F6F7F9; }")

        saved_char_id = int(config.user_config.get("character_id", 1))
        if not (1 <= saved_char_id <= len(self.CHARACTER_NAMES)):
            saved_char_id = 1
        self.character_id: int = saved_char_id
        self.current_mode = self.MODE_MANUAL
        self.current_render_mode = (
            "live2d" if config.user_config.get("render_mode", "livesd") == "live2d" else "livesd"
        )

        self._setup_ui()
        self._apply_render_mode_ui(self.current_render_mode, emit_signal=False)

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------
    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # === 顶部固定标题与分段导航 ===
        header = QFrame()
        header.setObjectName("SetHeaderBar")
        header.setStyleSheet("#SetHeaderBar { background-color: #FFFFFF; border-bottom: 1px solid #E6E8EC; }")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(20, 16, 20, 14)
        header_layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = SubtitleLabel("桌宠设置")
        title_lbl.setStyleSheet("font-size: 18px; color: #1F2329; background: transparent;")
        self.subtitle_label = CaptionLabel("")
        self.subtitle_label.setStyleSheet("color: #6B7280; font-size: 12px; background: transparent;")
        title_col.addWidget(title_lbl)
        title_col.addWidget(self.subtitle_label)
        title_row.addLayout(title_col, 1)
        header_layout.addLayout(title_row)

        self.segment = SegmentedWidget()
        self.segment.addItem("appearance", "形象与渲染")
        self.segment.addItem("ai", "AI 与记忆")
        self.segment.setCurrentItem("appearance")
        self.segment.currentItemChanged.connect(self._on_tab_changed)
        header_layout.addWidget(self.segment)

        root_layout.addWidget(header)

        # === 主内容切换区 ===
        self.main_stack = QStackedWidget()
        self.main_stack.addWidget(self._build_appearance_page())
        self.main_stack.addWidget(self._build_ai_page())
        root_layout.addWidget(self.main_stack, 1)

    def _create_scroll_page(self):
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("SmoothScrollArea { border: none; background: transparent; }")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 14, 16, 18)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignTop)

        scroll.setWidget(container)
        return scroll, layout

    def _build_appearance_page(self) -> QWidget:
        scroll, layout = self._create_scroll_page()

        # 1. 渲染模式选择卡片（置顶）
        card_render = CardWidget()
        card_render.setBorderRadius(10)
        card_render.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        render_layout = QVBoxLayout(card_render)
        render_layout.setContentsMargins(18, 16, 18, 16)
        render_layout.setSpacing(10)

        render_layout.addWidget(StrongBodyLabel("渲染模式"))
        mode_hint = CaptionLabel("切换模式后，下方将只显示对应引擎的专属配置")
        mode_hint.setStyleSheet("color: #6B7280;")
        mode_hint.setWordWrap(True)
        render_layout.addWidget(mode_hint)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        self.mode_card_livesd = RenderModeCard(
            "livesd", "LiveSD 静态立绘", "支持角色与服装切换、随机换装", FluentIcon.PHOTO
        )
        self.mode_card_live2d = RenderModeCard(
            "live2d", "Live2D 动态模型", "支持导入本地动态模型并联动表情", FluentIcon.VIDEO
        )
        self.mode_card_livesd.clicked.connect(lambda m: self._apply_render_mode_ui(m, emit_signal=True))
        self.mode_card_live2d.clicked.connect(lambda m: self._apply_render_mode_ui(m, emit_signal=True))

        cards_row.addWidget(self.mode_card_livesd, 1)
        cards_row.addWidget(self.mode_card_live2d, 1)
        render_layout.addLayout(cards_row)

        layout.addWidget(card_render)

        # 2. 动态专属设置区（LiveSD / Live2D 完全隔离）
        self.engine_stack = AutoHeightStackedWidget()
        self.engine_stack.addWidget(self._build_livesd_panel())
        self.engine_stack.addWidget(self._build_live2d_panel())
        layout.addWidget(self.engine_stack)

        # 3. 通用显示缩放卡片
        card_scale = CardWidget()
        card_scale.setBorderRadius(10)
        card_scale.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        scale_layout = QVBoxLayout(card_scale)
        scale_layout.setContentsMargins(18, 16, 18, 16)
        scale_layout.setSpacing(10)

        scale_top = QHBoxLayout()
        scale_top.addWidget(StrongBodyLabel("桌宠缩放"))
        scale_top.addStretch(1)

        saved_scale = max(10, min(500, int(config.user_config.get("scale", 100))))
        self.scale_label = QLabel(f"{saved_scale}%")
        self.scale_label.setAlignment(Qt.AlignCenter)
        self.scale_label.setStyleSheet(
            "background-color: #F3F4F6; color: #1F2329; border-radius: 6px; "
            "padding: 2px 10px; font-weight: bold; font-size: 12px;"
        )
        scale_top.addWidget(self.scale_label)

        self.btn_reset_scale = PushButton("重置")
        self.btn_reset_scale.setFixedHeight(28)
        self.btn_reset_scale.clicked.connect(lambda: self.size_slider.setValue(100))
        scale_top.addWidget(self.btn_reset_scale)
        scale_layout.addLayout(scale_top)

        self.size_slider = Slider(Qt.Horizontal)
        self.size_slider.setMinimum(10)
        self.size_slider.setMaximum(500)
        self.size_slider.setValue(saved_scale)
        self.size_slider.valueChanged.connect(self.update_size)
        scale_layout.addWidget(self.size_slider)

        scale_hint = CaptionLabel("同时适用于 LiveSD 立绘与 Live2D 动态模型（10% - 500%）")
        scale_hint.setStyleSheet("color: #8C959F;")
        scale_hint.setWordWrap(True)
        scale_layout.addWidget(scale_hint)

        layout.addWidget(card_scale)
        return scroll

    def _build_livesd_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        card = CardWidget()
        card.setBorderRadius(10)
        card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)

        card_layout.addWidget(StrongBodyLabel("LiveSD 立绘与换装"))

        # 随机模式单选组
        mode_caption = CaptionLabel("切换方式")
        mode_caption.setStyleSheet("color: #6B7280;")
        card_layout.addWidget(mode_caption)

        self.livesd_mode_group = QButtonGroup(self)
        self.radio_manual = RadioButton("手动选择")
        self.radio_char_random = RadioButton("指定角色随机衣服")
        self.radio_all_random = RadioButton("全部随机")
        self.radio_manual.setChecked(True)

        for rb in (self.radio_manual, self.radio_char_random, self.radio_all_random):
            self.livesd_mode_group.addButton(rb)

        radio_col = QVBoxLayout()
        radio_col.setSpacing(6)
        radio_col.addWidget(self.radio_manual)
        radio_col.addWidget(self.radio_char_random)
        radio_col.addWidget(self.radio_all_random)
        card_layout.addLayout(radio_col)

        self.radio_manual.toggled.connect(
            lambda checked: self.on_mode_changed(self.MODE_MANUAL) if checked else None
        )
        self.radio_char_random.toggled.connect(
            lambda checked: self.on_mode_changed(self.MODE_CHAR_RANDOM) if checked else None
        )
        self.radio_all_random.toggled.connect(
            lambda checked: self.on_mode_changed(self.MODE_ALL_RANDOM) if checked else None
        )

        # 分隔线
        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setStyleSheet("background-color: #EEF0F4; max-height: 1px; border: none;")
        card_layout.addWidget(divider)

        # 人物与服装表单
        form = QFormLayout()
        form.setSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.character_choose = ComboBox()
        self.character_choose.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.character_choose.addItems(self.CHARACTER_NAMES)
        self.character_choose.setCurrentIndex(self.character_id - 1)
        self.character_choose.currentIndexChanged.connect(self.update_character)

        self.costume_choose = ComboBox()
        self.costume_choose.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.costume_init()
        saved_costume = str(config.user_config.get("costume", ""))
        costume_idx = self.costume_choose.findText(saved_costume)
        if costume_idx >= 0:
            self.costume_choose.setCurrentIndex(costume_idx)

        form.addRow("选择人物", self.character_choose)
        form.addRow("服装编号", self.costume_choose)
        card_layout.addLayout(form)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        self.confirm_costume = PrimaryPushButton("应用立绘修改")
        self.confirm_costume.clicked.connect(self.confirm_costume_clicked)
        action_row.addWidget(self.confirm_costume)
        card_layout.addLayout(action_row)

        layout.addWidget(card)
        return panel

    def _build_live2d_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        card = CardWidget()
        card.setBorderRadius(10)
        card.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.addWidget(StrongBodyLabel("Live2D 模型管理"))
        top_row.addStretch(1)

        saved_path = config.user_config.get("live2d_model_path", "")
        self.live2d_status_badge = QLabel()
        self.live2d_status_badge.setAlignment(Qt.AlignCenter)
        self.live2d_status_badge.setFixedHeight(22)
        top_row.addWidget(self.live2d_status_badge)
        card_layout.addLayout(top_row)

        hint = CaptionLabel("选择包含 .model3.json（Cubism 3/4）或 .model.json（Cubism 2）的本地模型目录")
        hint.setStyleSheet("color: #6B7280;")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)

        self.live2d_path_label = QLabel()
        self.live2d_path_label.setWordWrap(True)
        self.live2d_path_label.setStyleSheet(
            "background-color: #F8FAFC; color: #334155; border: 1px solid #E2E8F0; "
            "border-radius: 8px; padding: 10px 12px; font-size: 12px;"
        )
        self._update_live2d_path_display(saved_path)
        card_layout.addWidget(self.live2d_path_label)

        btn_row = QHBoxLayout()
        self.btn_import_live2d = PrimaryPushButton(FluentIcon.FOLDER_ADD, "选择模型文件夹")
        self.btn_import_live2d.clicked.connect(self.import_live2d_model)
        btn_row.addWidget(self.btn_import_live2d)
        btn_row.addStretch(1)
        card_layout.addLayout(btn_row)

        layout.addWidget(card)
        return panel

    def _build_ai_page(self) -> QWidget:
        scroll, layout = self._create_scroll_page()

        # 1. 人设管理卡片
        card_persona = CardWidget()
        card_persona.setBorderRadius(10)
        card_persona.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        p_layout = QVBoxLayout(card_persona)
        p_layout.setContentsMargins(18, 16, 18, 16)
        p_layout.setSpacing(10)

        p_layout.addWidget(StrongBodyLabel("角色人设"))
        p_hint = CaptionLabel("控制桌宠对话时的语气、性格与背景设定")
        p_hint.setStyleSheet("color: #6B7280;")
        p_layout.addWidget(p_hint)

        persona_row = QHBoxLayout()
        persona_row.setSpacing(10)
        self.persona_choose = ComboBox()
        self._refresh_persona_list()
        self.persona_choose.currentTextChanged.connect(self._on_persona_selected)
        persona_row.addWidget(self.persona_choose, 1)

        self.character_setting = PushButton(FluentIcon.ADD, "导入人设")
        self.character_setting.clicked.connect(self._import_persona_file)
        persona_row.addWidget(self.character_setting)
        p_layout.addLayout(persona_row)

        layout.addWidget(card_persona)

        # 2. 大模型与记忆管理入口卡片
        card_services = CardWidget()
        card_services.setBorderRadius(10)
        card_services.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        s_layout = QVBoxLayout(card_services)
        s_layout.setContentsMargins(18, 16, 18, 16)
        s_layout.setSpacing(14)

        s_layout.addWidget(StrongBodyLabel("模型服务与记忆"))

        # API 配置行
        api_row = QHBoxLayout()
        api_row.setSpacing(12)
        api_icon = IconWidget(FluentIcon.SETTING)
        api_icon.setFixedSize(20, 20)
        api_row.addWidget(api_icon)

        api_text = QVBoxLayout()
        api_text.setSpacing(2)
        api_text.addWidget(StrongBodyLabel("大模型 API 配置"))
        api_desc = CaptionLabel("配置对话模型（LLM）服务商与记忆向量（Embedding）接口")
        api_desc.setStyleSheet("color: #6B7280;")
        api_desc.setWordWrap(True)
        api_text.addWidget(api_desc)
        api_row.addLayout(api_text, 1)

        self.api_setting = PrimaryPushButton("打开配置")
        self.api_setting.clicked.connect(self._open_api_config)
        api_row.addWidget(self.api_setting)
        s_layout.addLayout(api_row)

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setStyleSheet("background-color: #EEF0F4; max-height: 1px; border: none;")
        s_layout.addWidget(divider)

        # 长期记忆管理行
        mem_row = QHBoxLayout()
        mem_row.setSpacing(12)
        mem_icon = IconWidget(FluentIcon.BOOK_SHELF)
        mem_icon.setFixedSize(20, 20)
        mem_row.addWidget(mem_icon)

        mem_text = QVBoxLayout()
        mem_text.setSpacing(2)
        mem_text.addWidget(StrongBodyLabel("长期记忆管理"))
        mem_desc = CaptionLabel("查看、检索或清理桌宠通过 RAG 保存的长期记忆")
        mem_desc.setStyleSheet("color: #6B7280;")
        mem_desc.setWordWrap(True)
        mem_text.addWidget(mem_desc)
        mem_row.addLayout(mem_text, 1)

        self.memory_setting = PushButton("管理记忆")
        self.memory_setting.clicked.connect(self._open_memory_manager)
        mem_row.addWidget(self.memory_setting)
        s_layout.addLayout(mem_row)

        layout.addWidget(card_services)

        # 3. 开发者与调试开关卡片
        card_debug = CardWidget()
        card_debug.setBorderRadius(10)
        card_debug.setStyleSheet("CardWidget { background-color: #FFFFFF; border: 1px solid #E6E8EC; }")
        d_layout = QVBoxLayout(card_debug)
        d_layout.setContentsMargins(18, 16, 18, 16)
        d_layout.setSpacing(12)

        d_layout.addWidget(StrongBodyLabel("开发者与调试"))

        debug_row = QHBoxLayout()
        debug_row.setSpacing(12)
        debug_icon = IconWidget(FluentIcon.COMMAND_PROMPT)
        debug_icon.setFixedSize(20, 20)
        debug_row.addWidget(debug_icon)

        debug_text = QVBoxLayout()
        debug_text.setSpacing(2)
        debug_text.addWidget(StrongBodyLabel("后端日志调试窗口"))
        debug_desc = CaptionLabel("开启后弹出独立窗口，实时查看 Java 后端与本地 MCP 日志")
        debug_desc.setStyleSheet("color: #6B7280;")
        debug_desc.setWordWrap(True)
        debug_text.addWidget(debug_desc)
        debug_row.addLayout(debug_text, 1)

        self.debug_log_switch = SwitchButton()
        self.debug_log_switch.setOnText("开启")
        self.debug_log_switch.setOffText("关闭")
        self.debug_log_switch.checkedChanged.connect(self.debugLogToggled.emit)
        debug_row.addWidget(self.debug_log_switch)
        d_layout.addLayout(debug_row)

        layout.addWidget(card_debug)
        return scroll

    def set_debug_log_checked(self, checked: bool):
        """同步调试开关状态，不触发额外信号"""
        self.debug_log_switch.blockSignals(True)
        self.debug_log_switch.setChecked(bool(checked))
        self.debug_log_switch.blockSignals(False)

    # ------------------------------------------------------------------
    # 状态刷新与信号逻辑
    # ------------------------------------------------------------------
    def _on_tab_changed(self, route_key: str):
        self.main_stack.setCurrentIndex(0 if route_key == "appearance" else 1)

    def _apply_render_mode_ui(self, mode: str, emit_signal: bool = True):
        mode = "live2d" if mode == "live2d" else "livesd"
        changed = (mode != self.current_render_mode)
        self.current_render_mode = mode

        self.mode_card_livesd.set_selected(mode == "livesd")
        self.mode_card_live2d.set_selected(mode == "live2d")
        self.engine_stack.setCurrentIndex(0 if mode == "livesd" else 1)
        self._update_subtitle()

        if emit_signal and changed:
            self.renderModeChanged.emit(mode)

    def _update_subtitle(self):
        if self.current_render_mode == "live2d":
            path = config.user_config.get("live2d_model_path", "")
            model_name = Path(path).name if path else "未导入模型"
            self.subtitle_label.setText(f"当前渲染：Live2D 动态模型（{model_name}）")
        else:
            char_name = self.CHARACTER_NAMES[self.character_id - 1]
            self.subtitle_label.setText(f"当前渲染：LiveSD 静态立绘（{char_name}）")

    def _update_live2d_path_display(self, path: str):
        if path:
            self.live2d_path_label.setText(f"当前模型路径：{path}")
            self.live2d_status_badge.setText("已导入")
            self.live2d_status_badge.setStyleSheet(
                "background-color: #E6F7F8; color: #00858F; border-radius: 11px; "
                "padding: 0 10px; font-size: 11px; font-weight: bold;"
            )
        else:
            self.live2d_path_label.setText("当前尚未导入 Live2D 模型，请点击下方按钮选择模型文件夹。")
            self.live2d_status_badge.setText("未导入")
            self.live2d_status_badge.setStyleSheet(
                "background-color: #F3F4F6; color: #6B7280; border-radius: 11px; "
                "padding: 0 10px; font-size: 11px;"
            )

    def update_size(self, value):
        self.scale_label.setText(f"{value}%")
        self.sizeChanged.emit(value)

    def on_mode_changed(self, mode):
        self.current_mode = mode
        if mode == self.MODE_MANUAL:
            self.character_choose.setEnabled(True)
            self.costume_choose.setEnabled(True)
            self.confirm_costume.setEnabled(True)
        elif mode == self.MODE_CHAR_RANDOM:
            self.character_choose.setEnabled(True)
            self.costume_choose.setEnabled(False)
            self.confirm_costume.setEnabled(True)
        elif mode == self.MODE_ALL_RANDOM:
            self.character_choose.setEnabled(False)
            self.costume_choose.setEnabled(False)
            self.confirm_costume.setEnabled(True)
        self.modeChanged.emit(mode, self.character_id)

    def update_character(self, index):
        self.character_id = index + 1
        self.costume_choose.blockSignals(True)
        self.costume_init()
        self.costume_choose.setCurrentIndex(0)
        self.costume_choose.blockSignals(False)
        self._update_subtitle()

    def confirm_costume_clicked(self):
        self.modeChanged.emit(self.current_mode, self.character_id)
        if self.current_mode == self.MODE_MANUAL:
            costume_id = int(self.costume_choose.currentText())
            self.imageChanged.emit(costume_id)

    def choose_picture(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择图片",
            "",
            "Images (*.png *.jpg);;All Files (*)"
        )
        if file_path:
            print("[info] 选择的图片路径:", file_path)
            self.imageChanged.emit(file_path)

    def costume_init(self):
        self.costume_choose.blockSignals(True)
        self.costume_choose.clear()
        costume_list = [k for k, v in config.costume_config.items() if v.get("characterId") == self.character_id]
        self.costume_choose.addItems(costume_list)
        self.costume_choose.setCurrentIndex(0)
        self.costume_choose.blockSignals(False)

    # ------------------------------------------------------------------
    # Live2D 相关方法
    # ------------------------------------------------------------------
    def on_render_mode_toggled(self, mode):
        """渲染模式切换（保留兼容方法）"""
        self._apply_render_mode_ui(mode, emit_signal=True)

    def import_live2d_model(self):
        """打开文件夹选择对话框，导入 Live2D 模型"""
        from core.Live2D.Live2DManager import Live2DManager

        folder = QFileDialog.getExistingDirectory(
            self,
            "选择 Live2D 模型文件夹",
            "",
            QFileDialog.ShowDirsOnly
        )
        if not folder:
            return

        is_valid, model_name, model_ver = Live2DManager.validate_model_dir(folder)
        if not is_valid:
            QMessageBox.warning(
                self,
                "无效的模型目录",
                "所选文件夹中未找到 Live2D 模型文件\n"
                "(.model3.json 或 .model.json)\n\n"
                "请选择包含模型配置文件的文件夹。"
            )
            return

        self._update_live2d_path_display(folder)
        print(f"[info] 导入 Live2D 模型: {model_name} ({model_ver}) @ {folder}")

        # 自动切换到 Live2D 模式并发送信号
        self._apply_render_mode_ui("live2d", emit_signal=True)
        self.subtitle_label.setText(f"当前渲染：Live2D 动态模型（{model_name}）")
        self.live2dModelChanged.emit(folder)

    # ------------------------------------------------------------------
    # AI 与人设相关方法
    # ------------------------------------------------------------------
    def _open_api_config(self):
        from ui.ApiConfigWindow import ApiConfigWindow
        self.api_window = ApiConfigWindow()
        self.api_window.apiConfigChanged.connect(self.apiConfigChanged.emit)
        self.api_window.show()
        self.api_window.raise_()

    def _open_memory_manager(self):
        from ui.MemoryManagerWindow import MemoryManagerWindow
        self.memory_window = MemoryManagerWindow()
        self.memory_window.show()
        self.memory_window.raise_()

    def _refresh_persona_list(self):
        self.persona_choose.blockSignals(True)
        self.persona_choose.clear()
        personas = list_personas()
        self.persona_choose.addItems(personas)
        current_persona = config.user_config.get("persona", "ran")
        idx = self.persona_choose.findText(current_persona)
        self.persona_choose.setCurrentIndex(idx if idx >= 0 else 0)
        self.persona_choose.blockSignals(False)

    def _on_persona_selected(self, persona_name: str):
        if not persona_name:
            return
        config.user_config["persona"] = persona_name
        with open("resource/config/user.json", "w", encoding="utf-8") as f:
            json.dump(config.user_config, f, ensure_ascii=False, indent=4)
        self.personaChanged.emit(persona_name)
        InfoBar.success(
            title="人设已切换",
            content=f"当前使用人设：{persona_name}",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=2000,
            parent=self
        )

    def _import_persona_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择人设 JSON 文件",
            "",
            "JSON Files (*.json);;All Files (*.*)"
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not data.get("system_prompt"):
                QMessageBox.warning(
                    self,
                    "无效的人设文件",
                    "人设 JSON 文件必须包含非空的 \"system_prompt\" 字段。"
                )
                return
            persona_name = str(data.get("name") or Path(file_path).stem).strip()
            if not persona_name:
                persona_name = Path(file_path).stem
            data["name"] = persona_name
            PERSONA_DIR.mkdir(parents=True, exist_ok=True)
            dest = PERSONA_DIR / f"{persona_name}.json"
            with open(dest, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)

            config.user_config["persona"] = persona_name
            with open("resource/config/user.json", "w", encoding="utf-8") as f:
                json.dump(config.user_config, f, ensure_ascii=False, indent=4)

            self._refresh_persona_list()
            self.personaChanged.emit(persona_name)
            InfoBar.success(
                title="导入成功",
                content=f"已导入并切换到人设：{persona_name}",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2500,
                parent=self
            )
        except Exception as e:
            QMessageBox.warning(self, "导入失败", f"读取人设文件失败：{e}")
