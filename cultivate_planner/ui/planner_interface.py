"""养成材料规划主设置页（`AppSettingProvider(SettingType.INTERFACE)`）。

交互流程（纯离线、零端口监听、零 Cookie 存储）：
1. 在浏览器官方养成指南页通过脚本猫采集并复制 `cultivate_snapshot_v1` JSON；
2. 点击本页「从剪贴板导入」或「粘贴 / 导入文件」加载快照；
3. 按需批量导入 S/A 级或未满级代理人、自由调整培养目标与专武策略，0ms 离线实时核算；
4. 点击「一键写入计划」同步至 OneDragon「体力计划」与「恶名狩猎」。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon_qt.services.app_setting.app_setting_provider import GroupIdMixin
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    DropDownPushButton,
    FluentIcon,
    InfoBar,
    InfoBarPosition,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    SegmentedWidget,
    SimpleCardWidget,
    SpinBox,
    StrongBodyLabel,
    SubtitleLabel,
    TableWidget,
)

from .. import const
from ..bridge.plan_sync import PlanSyncOptions, apply_plan_summary
from ..bridge.state_store import InstancePlannerState, PlannerStateStore
from ..config import CultivatePlannerConfig
from ..core.material_map import MaterialDungeonRegistry
from ..core.models import (
    CORE_SKILL_LABELS,
    NORMAL_SKILL_TYPES,
    CultivateTarget,
    DropRateMode,
    MaterialShortfall,
    PlanCalculationSummary,
    PlannerOptions,
    PlanWriteMode,
    SkillType,
    SynthesisMode,
    WeaponPlanPolicy,
)
from ..core.offline_cost import (
    avatar_level_cap,
    get_agent_base_skills,
    is_agent_unmaxed,
    is_target_fulfilled,
    resolve_effective_weapon,
    weapon_level_cap,
)
from ..core.snapshot import CultivateSnapshot, SnapshotParseError, plan_from_snapshot
from .snapshot_import_dialog import SnapshotImportDialog
from .target_edit_dialog import TargetEditDialog

# 视觉语义色（兼顾深色与浅色 Fluent 主题的可读性）
COLOR_OK = QColor('#2ca36b')
COLOR_WARN = QColor('#d9822b')
COLOR_DANGER = QColor('#d94b4b')
COLOR_INFO = QColor('#3b94e6')
COLOR_GOLD = QColor('#c9961a')
COLOR_PURPLE = QColor('#9b6be3')
COLOR_MUTED = QColor('#8590a3')

CATEGORY_DISPLAY_NAMES: dict[str, str] = {
    'denny': '丁尼',
    'agent_exp': '代理人经验',
    'weapon_exp': '音擎经验',
    'agent_cert': '认证章',
    'skill_chip': '技能芯片',
    'weapon_mod': '音擎组件',
    'expert': '高维数据',
    'notorious': '周本核心',
    'special': '特殊材料',
    'unknown': '未映射材料',
}

CATEGORY_FILTER_GROUPS: dict[str, set[str] | None] = {
    'all': None,
    'basic': {'denny', 'agent_exp', 'weapon_exp'},
    'agent_cert': {'agent_cert'},
    'skill_chip': {'skill_chip'},
    'weapon_mod': {'weapon_mod'},
    'boss': {'expert', 'notorious'},
    'other': {'special', 'unknown'},
}

WEAPON_POLICY_OPTIONS: tuple[tuple[str, str], ...] = (
    ('仅核算已持有专武（含仓库未装）', WeaponPlanPolicy.SIGNATURE_ONLY.value),
    ('优先已持有专武，无则跟当前装备', WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED.value),
    ('始终跟随当前装备音擎', WeaponPlanPolicy.EQUIPPED_ONLY.value),
)

WRITE_MODE_LABELS: dict[str, str] = {
    PlanWriteMode.MANAGED_REPLACE.value: '仅更新本插件托管条目',
    PlanWriteMode.APPEND.value: '追加到现有计划末尾',
    PlanWriteMode.OVERWRITE_ALL.value: '清空并全量覆盖',
}


def _make_kpi_tile(title: str, parent: QWidget) -> tuple[SimpleCardWidget, SubtitleLabel, CaptionLabel]:
    tile = SimpleCardWidget(parent)
    lay = QVBoxLayout(tile)
    lay.setContentsMargins(14, 10, 14, 10)
    lay.setSpacing(2)
    title_lbl = CaptionLabel(title, tile)
    val_lbl = SubtitleLabel('-', tile)
    sub_lbl = CaptionLabel('', tile)
    sub_lbl.setWordWrap(True)
    lay.addWidget(title_lbl)
    lay.addWidget(val_lbl)
    lay.addWidget(sub_lbl)
    return tile, val_lbl, sub_lbl


class CultivatePlannerInterface(VerticalScrollInterface, GroupIdMixin):
    """绝区零养成材料规划富交互界面（快照导入 + 离线实时核算 + 同进程写入计划）。"""

    def __init__(self, ctx: Any, parent=None) -> None:
        VerticalScrollInterface.__init__(
            self,
            content_widget=None,
            object_name='cultivate_planner_interface',
            nav_text_cn=const.APP_NAME,
            nav_icon=FluentIcon.CALENDAR,
            parent=parent,
        )
        self.ctx = ctx
        self._config: CultivatePlannerConfig | None = None
        self._store: PlannerStateStore | None = None
        self._state: InstancePlannerState = InstancePlannerState()
        self._snapshot: CultivateSnapshot | None = None
        self._last_summary: PlanCalculationSummary | None = None
        self._loading_ui: bool = False

    # ─── 顶层布局构建 ─────────────────────────────────────────

    def get_content_widget(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(10)

        layout.addWidget(self._build_header_card(root))
        layout.addWidget(self._build_notice_card(root))

        # 导航分段栏
        self.pivot = SegmentedWidget(root)
        self.stack = QStackedWidget(root)

        targets_page = self._build_targets_tab(self.stack)
        plans_page = self._build_plans_tab(self.stack)
        materials_page = self._build_materials_tab(self.stack)
        settings_page = self._build_settings_tab(self.stack)

        self.stack.addWidget(targets_page)
        self.stack.addWidget(plans_page)
        self.stack.addWidget(materials_page)
        self.stack.addWidget(settings_page)

        self.pivot.addItem('targets', '培养目标', onClick=lambda: self.stack.setCurrentIndex(0))
        self.pivot.addItem('plans', '刷本计划', onClick=lambda: self.stack.setCurrentIndex(1))
        self.pivot.addItem('materials', '材料缺口', onClick=lambda: self.stack.setCurrentIndex(2))
        self.pivot.addItem('settings', '核算与写入设置', onClick=lambda: self.stack.setCurrentIndex(3))
        self.pivot.setCurrentItem('targets')

        layout.addWidget(self.pivot)
        layout.addWidget(self.stack, stretch=1)
        return root

    def _build_header_card(self, parent: QWidget) -> CardWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(SubtitleLabel('养成材料规划', card))
        self.snapshot_status_label = CaptionLabel(
            '尚未导入养成快照。请在浏览器官方养成页使用脚本猫采集并复制 JSON，再点击右侧「从剪贴板导入」。',
            card,
        )
        self.snapshot_status_label.setWordWrap(True)
        title_col.addWidget(self.snapshot_status_label)
        top_row.addLayout(title_col, stretch=1)

        self.paste_import_btn = PushButton(FluentIcon.PASTE, '从剪贴板导入', card)
        self.paste_import_btn.clicked.connect(self._on_import_from_clipboard)
        top_row.addWidget(self.paste_import_btn)

        self.manual_import_btn = PushButton(FluentIcon.DOCUMENT, '粘贴 / 导入文件', card)
        self.manual_import_btn.clicked.connect(self._on_open_import_dialog)
        top_row.addWidget(self.manual_import_btn)

        self.write_plan_btn = PrimaryPushButton(FluentIcon.SAVE, '一键写入计划', card)
        self.write_plan_btn.setEnabled(False)
        self.write_plan_btn.clicked.connect(self._on_write_plans_clicked)
        top_row.addWidget(self.write_plan_btn)

        v.addLayout(top_row)

        # 4 个核心指标概览卡
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        tile1, self.kpi_stamina_val, self.kpi_stamina_sub = _make_kpi_tile('预计消耗电量', card)
        tile2, self.kpi_targets_val, self.kpi_targets_sub = _make_kpi_tile('培养目标进度', card)
        tile3, self.kpi_charge_val, self.kpi_charge_sub = _make_kpi_tile('体力计划条目', card)
        tile4, self.kpi_hunt_val, self.kpi_hunt_sub = _make_kpi_tile('恶名狩猎条目', card)

        self.kpi_stamina_val.setText('0')
        self.kpi_stamina_sub.setText('导入快照后自动离线核算')
        self.kpi_targets_val.setText('0 位')
        self.kpi_targets_sub.setText('待培养 0 · 已达标 0')
        self.kpi_charge_val.setText('0 条')
        self.kpi_charge_sub.setText('实战模拟 / 专业挑战 / 深度追猎')
        self.kpi_hunt_val.setText('0 条')
        self.kpi_hunt_sub.setText('每周免费周本排期')

        for t in (tile1, tile2, tile3, tile4):
            kpi_row.addWidget(t, stretch=1)
        v.addLayout(kpi_row)
        return card

    def _build_notice_card(self, parent: QWidget) -> SimpleCardWidget:
        self.notice_card = SimpleCardWidget(parent)
        lay = QVBoxLayout(self.notice_card)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(2)
        self.notice_title = StrongBodyLabel('核算提示', self.notice_card)
        self.notice_label = CaptionLabel('', self.notice_card)
        self.notice_label.setWordWrap(True)
        lay.addWidget(self.notice_title)
        lay.addWidget(self.notice_label)
        self.notice_card.setVisible(False)
        return self.notice_card

    # ─── Tab 1: 培养目标 ──────────────────────────────────────

    def _build_targets_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        # 第一行：添加 + 批量导入 + 批量操作 + 音擎策略快捷切换
        action_row = QHBoxLayout()
        action_row.setSpacing(6)

        self.add_target_btn = PrimaryPushButton(FluentIcon.ADD, '添加代理人', card)
        self.add_target_btn.clicked.connect(self._on_add_target_clicked)
        action_row.addWidget(self.add_target_btn)

        self.batch_import_btn = DropDownPushButton(FluentIcon.PEOPLE, '快速批量导入', card)
        import_menu = RoundMenu(parent=self.batch_import_btn)
        import_menu.addAction(
            Action(FluentIcon.TAG, '导入全部 S 级（已拥有）', triggered=lambda _c=False: self._batch_import_avatars('S'))
        )
        import_menu.addAction(
            Action(FluentIcon.TAG, '导入全部 A 级（已拥有）', triggered=lambda _c=False: self._batch_import_avatars('A'))
        )
        import_menu.addAction(
            Action(FluentIcon.PEOPLE, '导入全部已拥有代理人', triggered=lambda _c=False: self._batch_import_avatars('all'))
        )
        import_menu.addAction(
            Action(FluentIcon.UP, '仅导入未满级代理人', triggered=lambda _c=False: self._batch_import_avatars('unmaxed'))
        )
        import_menu.addSeparator()
        import_menu.addAction(
            Action(FluentIcon.SYNC, '恢复脚本快照勾选角色', triggered=lambda _c=False: self._batch_import_avatars('snapshot_selected'))
        )
        self.batch_import_btn.setMenu(import_menu)
        action_row.addWidget(self.batch_import_btn)

        self.batch_ops_btn = DropDownPushButton(FluentIcon.EDIT, '批量操作', card)
        ops_menu = RoundMenu(parent=self.batch_ops_btn)
        ops_menu.addAction(Action(FluentIcon.ACCEPT, '全部启用', triggered=lambda _c=False: self._batch_set_enabled(True)))
        ops_menu.addAction(Action(FluentIcon.CANCEL, '全部停用', triggered=lambda _c=False: self._batch_set_enabled(False)))
        ops_menu.addSeparator()
        ops_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '已启用项套用：60级 + 核心F + 技11',
                triggered=lambda _c=False: self._batch_apply_preset(60, 11, 7, 60),
            )
        )
        ops_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '已启用项套用：满配 60级 + 核心F + 技12',
                triggered=lambda _c=False: self._batch_apply_preset(60, 12, 7, 60),
            )
        )
        ops_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '已启用项套用：过渡 60级 + 核心F + 技9',
                triggered=lambda _c=False: self._batch_apply_preset(60, 9, 7, 60),
            )
        )
        ops_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '已启用项套用：仅 60级 + 核心F',
                triggered=lambda _c=False: self._batch_apply_preset(60, 1, 7, 60),
            )
        )
        ops_menu.addSeparator()
        ops_menu.addAction(
            Action(FluentIcon.BROOM, '移除已达标目标', triggered=lambda _c=False: self._batch_remove_fulfilled())
        )
        self.batch_ops_btn.setMenu(ops_menu)
        action_row.addWidget(self.batch_ops_btn)

        self.clear_targets_btn = PushButton(FluentIcon.DELETE, '清空', card)
        self.clear_targets_btn.clicked.connect(self._on_clear_targets_clicked)
        action_row.addWidget(self.clear_targets_btn)

        action_row.addStretch(1)

        action_row.addWidget(CaptionLabel('音擎策略：', card))
        self.weapon_policy_quick_combo = ComboBox(card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_quick_combo.addItem(lbl, userData=val)
        self.weapon_policy_quick_combo.setMinimumWidth(215)
        self.weapon_policy_quick_combo.currentIndexChanged.connect(self._on_quick_weapon_policy_changed)
        action_row.addWidget(self.weapon_policy_quick_combo)
        v.addLayout(action_row)

        # 第二行：搜索 + 过滤 + 计数提示
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.target_search_edit = SearchLineEdit(card)
        self.target_search_edit.setPlaceholderText('搜索代理人名称或音擎名称...')
        self.target_search_edit.setMaximumWidth(260)
        self.target_search_edit.textChanged.connect(self._refresh_target_table)
        filter_row.addWidget(self.target_search_edit)

        self.target_filter_combo = ComboBox(card)
        self.target_filter_combo.addItem('全部目标', userData='all')
        self.target_filter_combo.addItem('仅 S 级', userData='S')
        self.target_filter_combo.addItem('仅 A 级', userData='A')
        self.target_filter_combo.addItem('仅待培养', userData='pending')
        self.target_filter_combo.addItem('仅已达标', userData='fulfilled')
        self.target_filter_combo.setMinimumWidth(120)
        self.target_filter_combo.currentIndexChanged.connect(self._refresh_target_table)
        filter_row.addWidget(self.target_filter_combo)

        filter_row.addStretch(1)
        self.target_count_label = CaptionLabel('当前共 0 位目标', card)
        filter_row.addWidget(self.target_count_label)
        v.addLayout(filter_row)

        # 目标清单表格
        self.target_table = TableWidget(card)
        self.target_table.setColumnCount(7)
        self.target_table.setHorizontalHeaderLabels(
            ['启用', '代理人', '等级 / 突破', '核心技', '普通技 (现 → 目标)', '音擎核算', '操作']
        )
        self.target_table.verticalHeader().setVisible(False)
        self.target_table.verticalHeader().setDefaultSectionSize(42)
        self.target_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.target_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.target_table.setAlternatingRowColors(True)
        hdr = self.target_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.target_table.setColumnWidth(0, 48)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.target_table.setColumnWidth(6, 114)
        self.target_table.setMinimumHeight(340)
        v.addWidget(self.target_table, stretch=1)

        return card

    # ─── Tab 2: 刷本计划 ──────────────────────────────────────

    def _build_plans_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.plan_meta_label = CaptionLabel('导入快照并启用目标后，此处展示拆卡后的副本排期。', card)
        self.plan_meta_label.setWordWrap(True)
        bar.addWidget(self.plan_meta_label, stretch=1)

        self.recalc_btn = PushButton(FluentIcon.SYNC, '立即重算', card)
        self.recalc_btn.clicked.connect(self.recalculate_from_snapshot)
        bar.addWidget(self.recalc_btn)

        self.plan_write_mirror_btn = PrimaryPushButton(FluentIcon.SAVE, '写入一条龙计划', card)
        self.plan_write_mirror_btn.setEnabled(False)
        self.plan_write_mirror_btn.clicked.connect(self._on_write_plans_clicked)
        bar.addWidget(self.plan_write_mirror_btn)
        v.addLayout(bar)

        self.plan_table = TableWidget(card)
        self.plan_table.setColumnCount(6)
        self.plan_table.setHorizontalHeaderLabels(['写入目标', '副本分类 / 关卡', '卡数', '计划场次', '预计电量', '缺口说明'])
        self.plan_table.verticalHeader().setVisible(False)
        self.plan_table.verticalHeader().setDefaultSectionSize(38)
        self.plan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.plan_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.plan_table.setAlternatingRowColors(True)
        hdr = self.plan_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.plan_table.setMinimumHeight(360)
        v.addWidget(self.plan_table, stretch=1)
        return card

    # ─── Tab 3: 材料缺口明细 ──────────────────────────────────

    def _build_materials_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.only_lack_cb = CheckBox('仅显示有缺口材料', card)
        self.only_lack_cb.setChecked(True)
        self.only_lack_cb.stateChanged.connect(self._render_material_table)
        bar.addWidget(self.only_lack_cb)

        self.mat_category_combo = ComboBox(card)
        self.mat_category_combo.addItem('全部类别', userData='all')
        self.mat_category_combo.addItem('丁尼与经验', userData='basic')
        self.mat_category_combo.addItem('代理人认证章', userData='agent_cert')
        self.mat_category_combo.addItem('技能芯片', userData='skill_chip')
        self.mat_category_combo.addItem('音擎组件', userData='weapon_mod')
        self.mat_category_combo.addItem('高维数据与周本', userData='boss')
        self.mat_category_combo.addItem('特殊 / 未映射材料', userData='other')
        self.mat_category_combo.setMinimumWidth(145)
        self.mat_category_combo.currentIndexChanged.connect(self._render_material_table)
        bar.addWidget(self.mat_category_combo)

        self.mat_search_edit = SearchLineEdit(card)
        self.mat_search_edit.setPlaceholderText('搜索材料名称...')
        self.mat_search_edit.setMaximumWidth(220)
        self.mat_search_edit.textChanged.connect(self._render_material_table)
        bar.addWidget(self.mat_search_edit)

        bar.addStretch(1)
        self.material_count_label = CaptionLabel('共 0 项材料', card)
        bar.addWidget(self.material_count_label)
        v.addLayout(bar)

        self.material_table = TableWidget(card)
        self.material_table.setColumnCount(6)
        self.material_table.setHorizontalHeaderLabels(['材料类别', '材料名称', '背包持有', '总需求', '低阶合成抵扣', '净缺口'])
        self.material_table.verticalHeader().setVisible(False)
        self.material_table.verticalHeader().setDefaultSectionSize(36)
        self.material_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.material_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.material_table.setAlternatingRowColors(True)
        hdr = self.material_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.material_table.setMinimumHeight(360)
        v.addWidget(self.material_table, stretch=1)
        return card

    # ─── Tab 4: 核算与写入设置 ────────────────────────────────

    def _build_settings_tab(self, parent: QWidget) -> QWidget:
        wrap = QWidget(parent)
        outer = QVBoxLayout(wrap)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        # 卡 1：材料核算策略
        calc_card = CardWidget(wrap)
        cv = QVBoxLayout(calc_card)
        cv.setContentsMargins(16, 12, 16, 14)
        cv.setSpacing(10)
        cv.addWidget(StrongBodyLabel('材料核算策略（修改后 0ms 实时重算）', calc_card))

        g1 = QGridLayout()
        g1.setHorizontalSpacing(14)
        g1.setVerticalSpacing(8)

        g1.addWidget(BodyLabel('音擎核算策略：', calc_card), 0, 0)
        self.weapon_policy_combo = ComboBox(calc_card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_combo.addItem(lbl, userData=val)
        g1.addWidget(self.weapon_policy_combo, 0, 1)

        g1.addWidget(BodyLabel('每日估算电量：', calc_card), 0, 2)
        self.daily_stamina_spin = SpinBox(calc_card)
        self.daily_stamina_spin.setRange(60, 1000)
        self.daily_stamina_spin.setSingleStep(20)
        self.daily_stamina_spin.setValue(240)
        g1.addWidget(self.daily_stamina_spin, 0, 3)

        g1.addWidget(BodyLabel('三阶材料折算：', calc_card), 1, 0)
        self.synth_combo = ComboBox(calc_card)
        self.synth_combo.addItem('保守单向 3 合 1（高阶不反拆）', userData=SynthesisMode.CONSERVATIVE_UP.value)
        self.synth_combo.addItem('官方双向折算（按 1:3:9 紫等效合算）', userData=SynthesisMode.BIDIRECTIONAL.value)
        g1.addWidget(self.synth_combo, 1, 1)

        g1.addWidget(BodyLabel('掉落率基准：', calc_card), 1, 2)
        self.drop_combo = ComboBox(calc_card)
        self.drop_combo.addItem('期望中值（推荐）', userData=DropRateMode.EXPECTED.value)
        self.drop_combo.addItem('保守下界（宁可多刷 1 卡）', userData=DropRateMode.CONSERVATIVE.value)
        g1.addWidget(self.drop_combo, 1, 3)

        cv.addLayout(g1)

        cb_grid = QGridLayout()
        cb_grid.setHorizontalSpacing(16)
        cb_grid.setVerticalSpacing(6)
        self.inc_denny_cb = CheckBox('包含丁尼（赏金专项）', calc_card)
        self.inc_agent_exp_cb = CheckBox('包含代理人经验（调查专项）', calc_card)
        self.inc_weapon_exp_cb = CheckBox('包含音擎经验（音擎专项）', calc_card)
        self.strip_mindscape_cb = CheckBox('3/5 影画自动剥离 +2/+4 技能加成', calc_card)
        self.strip_mindscape_cb.setChecked(True)
        cb_grid.addWidget(self.inc_denny_cb, 0, 0)
        cb_grid.addWidget(self.inc_agent_exp_cb, 0, 1)
        cb_grid.addWidget(self.inc_weapon_exp_cb, 1, 0)
        cb_grid.addWidget(self.strip_mindscape_cb, 1, 1)
        cv.addLayout(cb_grid)
        outer.addWidget(calc_card)

        # 卡 2：写入一条龙配置
        write_card = CardWidget(wrap)
        wv = QVBoxLayout(write_card)
        wv.setContentsMargins(16, 12, 16, 14)
        wv.setSpacing(10)
        wv.addWidget(StrongBodyLabel('写入一条龙配置', write_card))

        g2 = QGridLayout()
        g2.setHorizontalSpacing(14)
        g2.setVerticalSpacing(8)

        g2.addWidget(BodyLabel('写入计划模式：', write_card), 0, 0)
        self.write_mode_combo = ComboBox(write_card)
        self.write_mode_combo.addItem('仅更新本插件托管条目（保留手动计划）', userData=PlanWriteMode.MANAGED_REPLACE.value)
        self.write_mode_combo.addItem('追加到现有计划末尾', userData=PlanWriteMode.APPEND.value)
        self.write_mode_combo.addItem('清空并全量覆盖', userData=PlanWriteMode.OVERWRITE_ALL.value)
        g2.addWidget(self.write_mode_combo, 0, 1)

        g2.addWidget(BodyLabel('默认预备编队：', write_card), 0, 2)
        self.team_combo = ComboBox(write_card)
        g2.addWidget(self.team_combo, 0, 3)

        g2.addWidget(BodyLabel('恶名狩猎 BUFF：', write_card), 1, 0)
        self.buff_combo = ComboBox(write_card)
        self.buff_combo.addItem('第 1 个 BUFF', userData=1)
        self.buff_combo.addItem('第 2 个 BUFF', userData=2)
        self.buff_combo.addItem('第 3 个 BUFF', userData=3)
        g2.addWidget(self.buff_combo, 1, 1)

        wv.addLayout(g2)

        self.deep_pursuit_cb = CheckBox('周本超出免费 3 次时写入体力计划「深度追猎」（60 电量/次）', write_card)
        self.auto_write_cb = CheckBox('在「一条龙」中运行本应用时自动重算并写入计划', write_card)
        wv.addWidget(self.deep_pursuit_cb)
        wv.addWidget(self.auto_write_cb)
        outer.addWidget(write_card)
        outer.addStretch(1)

        # 绑定设置变更事件
        self.weapon_policy_combo.currentIndexChanged.connect(self._on_settings_weapon_policy_changed)
        self.synth_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.drop_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.write_mode_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.team_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.buff_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.daily_stamina_spin.valueChanged.connect(self._on_strategy_changed)
        self.strip_mindscape_cb.stateChanged.connect(self._on_strip_mindscape_changed)
        for cb in (
            self.inc_denny_cb,
            self.inc_agent_exp_cb,
            self.inc_weapon_exp_cb,
            self.deep_pursuit_cb,
            self.auto_write_cb,
        ):
            cb.stateChanged.connect(self._on_strategy_changed)

        return wrap

    # ─── 生命周期与配置同步 ───────────────────────────────────

    def _get_store(self) -> PlannerStateStore:
        if self._store is None:
            data_dir = self.ctx.get_plugin_data_dir(const.APP_ID)
            self._store = PlannerStateStore(Path(data_dir))
        return self._store

    def _current_weapon_policy(self) -> WeaponPlanPolicy:
        raw = str(self.weapon_policy_combo.currentData() or WeaponPlanPolicy.SIGNATURE_ONLY.value)
        if raw in (m.value for m in WeaponPlanPolicy):
            return WeaponPlanPolicy(raw)
        return WeaponPlanPolicy.SIGNATURE_ONLY

    def on_interface_shown(self) -> None:
        VerticalScrollInterface.on_interface_shown(self)
        self._load_config_and_state()

    def _load_config_and_state(self) -> None:
        self._loading_ui = True
        try:
            idx = self.ctx.current_instance_idx
            self._config = self.ctx.run_context.get_config(
                app_id=const.APP_ID,
                instance_idx=idx,
                group_id=self.group_id,
            )
            store = self._get_store()
            self._state = store.load(idx)
            self._snapshot = store.load_snapshot(idx)
            self._populate_team_combo()

            self._set_combo_by_data(self.weapon_policy_combo, self._config.weapon_policy)
            self._set_combo_by_data(self.weapon_policy_quick_combo, self._config.weapon_policy)
            self._set_combo_by_data(self.synth_combo, self._config.synthesis_mode)
            self._set_combo_by_data(self.drop_combo, self._config.drop_rate_mode)
            self._set_combo_by_data(self.write_mode_combo, self._config.write_mode)
            self._set_combo_by_data(self.team_combo, self._config.predefined_team_idx)
            self._set_combo_by_data(self.buff_combo, self._config.notorious_hunt_buff_num)
            self.daily_stamina_spin.setValue(self._config.daily_stamina)
            self.inc_denny_cb.setChecked(self._config.include_denny)
            self.inc_agent_exp_cb.setChecked(self._config.include_agent_exp)
            self.inc_weapon_exp_cb.setChecked(self._config.include_weapon_exp)
            self.deep_pursuit_cb.setChecked(self._config.allow_deep_pursuit)
            self.auto_write_cb.setChecked(self._config.auto_write_on_run)
            self.strip_mindscape_cb.setChecked(self._state.strip_mindscape_bonus)

            self._refresh_snapshot_banner()
            self._refresh_target_table()
            self._refresh_plan_meta()
        finally:
            self._loading_ui = False

        if self._snapshot is not None and any(t.enabled for t in self._state.targets):
            self.recalculate_from_snapshot()
        else:
            self.render_summary(PlanCalculationSummary())

    def _populate_team_combo(self) -> None:
        self.team_combo.clear()
        self.team_combo.addItem('沿用游戏内当前配队', userData=-1)
        team_cfg = getattr(self.ctx, 'team_config', None)
        if team_cfg is not None:
            for team in getattr(team_cfg, 'team_list', []) or []:
                self.team_combo.addItem(f'预备编队：{team.name}', userData=int(team.idx))

    @staticmethod
    def _set_combo_by_data(combo: ComboBox, value: Any) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def _save_strategy_config(self) -> None:
        if self._loading_ui or self._config is None:
            return
        self._config.weapon_policy = str(
            self.weapon_policy_combo.currentData() or WeaponPlanPolicy.SIGNATURE_ONLY.value
        )
        self._config.synthesis_mode = str(self.synth_combo.currentData() or SynthesisMode.CONSERVATIVE_UP.value)
        self._config.drop_rate_mode = str(self.drop_combo.currentData() or DropRateMode.EXPECTED.value)
        self._config.write_mode = str(self.write_mode_combo.currentData() or PlanWriteMode.MANAGED_REPLACE.value)
        self._config.predefined_team_idx = int(
            self.team_combo.currentData() if self.team_combo.currentData() is not None else -1
        )
        self._config.notorious_hunt_buff_num = int(self.buff_combo.currentData() or 1)
        self._config.daily_stamina = int(self.daily_stamina_spin.value())
        self._config.include_denny = self.inc_denny_cb.isChecked()
        self._config.include_agent_exp = self.inc_agent_exp_cb.isChecked()
        self._config.include_weapon_exp = self.inc_weapon_exp_cb.isChecked()
        self._config.allow_deep_pursuit = self.deep_pursuit_cb.isChecked()
        self._config.auto_write_on_run = self.auto_write_cb.isChecked()

    def _on_quick_weapon_policy_changed(self) -> None:
        if self._loading_ui:
            return
        val = self.weapon_policy_quick_combo.currentData()
        self._loading_ui = True
        self._set_combo_by_data(self.weapon_policy_combo, val)
        self._loading_ui = False
        self._save_strategy_config()
        self._refresh_target_table()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_settings_weapon_policy_changed(self) -> None:
        if self._loading_ui:
            return
        val = self.weapon_policy_combo.currentData()
        self._loading_ui = True
        self._set_combo_by_data(self.weapon_policy_quick_combo, val)
        self._loading_ui = False
        self._save_strategy_config()
        self._refresh_target_table()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_strategy_changed(self) -> None:
        if self._loading_ui:
            return
        self._save_strategy_config()
        self._refresh_plan_meta()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_strip_mindscape_changed(self) -> None:
        if self._loading_ui:
            return
        self._state.strip_mindscape_bonus = self.strip_mindscape_cb.isChecked()
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _refresh_snapshot_banner(self) -> None:
        if self._snapshot is None:
            self.snapshot_status_label.setText(
                '尚未导入养成快照。请在浏览器官方养成页使用脚本猫采集并复制 JSON，再点击右侧「从剪贴板导入」。'
            )
            return
        snap = self._snapshot
        role_txt = (
            f'{snap.role.nickname} ({snap.role.uid} · {snap.role.region} · Lv.{snap.role.level})'
            if snap.role
            else '本地快照'
        )
        ts = f' · 采集于 {snap.exported_at[:19].replace("T", " ")}' if snap.exported_at else ''
        unlocked_cnt = sum(1 for a in snap.avatars if a.unlocked)
        denny = snap.inventory_by_name.get('丁尼', snap.inventory_by_id.get(10, 0))
        agent_exp = snap.inventory_by_name.get('资深调查员记录', snap.inventory_by_id.get(300003, 0))
        wp_exp = snap.inventory_by_name.get('音擎能源模块', snap.inventory_by_id.get(301003, 0))
        cages = snap.inventory_by_name.get('「仓鼠笼」访问器', snap.inventory_by_id.get(100941, 0))
        self.snapshot_status_label.setText(
            f'当前账号：{role_txt}{ts} | 已拥有代理人 {unlocked_cnt} 位（含核心映射 {len(snap.avatar_materials)} 位）\n'
            f'关键库存：丁尼 {denny:,} · 资深调查员记录 {agent_exp:,} · 音擎能源模块 {wp_exp:,} · 仓鼠笼访问器 {cages}'
        )

    def _refresh_plan_meta(self) -> None:
        wm = WRITE_MODE_LABELS.get(
            str(self.write_mode_combo.currentData() or PlanWriteMode.MANAGED_REPLACE.value),
            '仅更新本插件托管条目',
        )
        team_txt = self.team_combo.currentText() or '沿用游戏内当前配队'
        buff_num = int(self.buff_combo.currentData() or 1)
        dp_txt = '开启深度追猎' if self.deep_pursuit_cb.isChecked() else '周本仅走免费恶名狩猎'
        self.plan_meta_label.setText(f'写入模式：{wm} · {team_txt} · 恶名狩猎第 {buff_num} BUFF · {dp_txt}')

    # ─── 快照导入 ─────────────────────────────────────────────

    def _on_import_from_clipboard(self) -> None:
        cb = QApplication.clipboard()
        raw = cb.text() if cb is not None else ''
        if not raw.strip():
            self._notify_warning('剪贴板为空，请先在浏览器脚本猫中执行「采集库存并复制 JSON」。')
            return
        try:
            snap = CultivateSnapshot.from_json_text(raw)
        except SnapshotParseError as exc:
            self._notify_error(f'剪贴板内容不是有效的快照 JSON：{exc}')
            return
        self.import_snapshot(snap)

    def _on_open_import_dialog(self) -> None:
        dlg = SnapshotImportDialog(parent=self.window())
        if dlg.exec() and dlg.parsed_snapshot is not None:
            self.import_snapshot(dlg.parsed_snapshot)

    def _make_default_target(self, av) -> CultivateTarget:
        return CultivateTarget(
            avatar_id=av.avatar_id,
            avatar_name=av.name,
            enabled=True,
            target_level=60,
            include_weapon=True,
            target_weapon_id=None,  # 跟随全局音擎策略（默认仅已持有专武，含仓库未装备）
            target_weapon_name='',
            target_weapon_level=60,
        )

    def import_snapshot(self, snapshot: CultivateSnapshot) -> None:
        """保存并激活导入的快照；同步音擎策略，若目标为空则自动预填快照勾选角色并立即核算。"""
        idx = self.ctx.current_instance_idx
        store = self._get_store()
        self._snapshot = snapshot
        store.save_snapshot(idx, snapshot)

        if snapshot.role is not None:
            self._state.set_game_role(snapshot.role)
        self._state.last_sync_at = snapshot.exported_at

        # 与快照自带的音擎策略对齐
        if snapshot.weapon_policy in (m.value for m in WeaponPlanPolicy):
            self._loading_ui = True
            self._set_combo_by_data(self.weapon_policy_combo, snapshot.weapon_policy)
            self._set_combo_by_data(self.weapon_policy_quick_combo, snapshot.weapon_policy)
            self._loading_ui = False
            if self._config is not None:
                self._config.weapon_policy = snapshot.weapon_policy

        av_map = {a.avatar_id: a for a in snapshot.avatars}
        if not self._state.targets and snapshot.selected_avatar_ids:
            for aid in snapshot.selected_avatar_ids:
                av = av_map.get(aid)
                if av is not None:
                    self._state.targets.append(self._make_default_target(av))
        store.save(idx, self._state)

        self._refresh_snapshot_banner()
        self._refresh_target_table()
        self.recalculate_from_snapshot()
        self._notify_success(
            f'快照导入完成：已加载 {len(snapshot.avatars)} 位代理人与 {len(snapshot.inventory_by_name)} 项背包库存。'
        )

    # ─── 目标管理与批量操作 ───────────────────────────────────

    def _batch_import_avatars(self, mode: str) -> None:
        if self._snapshot is None or not self._snapshot.avatars:
            self._notify_warning('请先导入浏览器采集的快照 JSON。')
            return
        policy = self._current_weapon_policy()
        existing_ids = {t.avatar_id for t in self._state.targets}

        if mode == 'snapshot_selected':
            sel_set = set(self._snapshot.selected_avatar_ids)
            candidates = [a for a in self._snapshot.avatars if a.avatar_id in sel_set]
        elif mode == 'S':
            candidates = [a for a in self._snapshot.avatars if a.unlocked and a.rarity == 'S']
        elif mode == 'A':
            candidates = [a for a in self._snapshot.avatars if a.unlocked and a.rarity == 'A']
        elif mode == 'all':
            candidates = [a for a in self._snapshot.avatars if a.unlocked]
        elif mode == 'unmaxed':
            candidates = [
                a
                for a in self._snapshot.avatars
                if is_agent_unmaxed(a, weapon_catalog=self._snapshot.weapon_catalog, weapon_policy=policy)
            ]
        else:
            candidates = []

        candidates.sort(key=lambda a: (0 if a.rarity == 'S' else 1, -a.level, a.avatar_id))
        added = 0
        for av in candidates:
            if av.avatar_id not in existing_ids:
                self._state.targets.append(self._make_default_target(av))
                existing_ids.add(av.avatar_id)
                added += 1

        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()
        if added > 0:
            self._notify_success(f'已批量新增 {added} 位代理人至培养目标清单。')
        else:
            self._notify_warning('符合条件的代理人已在培养目标清单中。')

    def _batch_set_enabled(self, enabled: bool) -> None:
        if not self._state.targets:
            return
        for t in self._state.targets:
            t.enabled = enabled
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()

    def _batch_apply_preset(self, lv: int, sk: int, core: int, wlv: int) -> None:
        affected = 0
        for t in self._state.targets:
            if not t.enabled:
                continue
            t.target_level = lv
            t.target_skills = {st: sk for st in NORMAL_SKILL_TYPES}
            t.target_skills[SkillType.CORE.value] = core
            t.target_weapon_level = wlv
            affected += 1
        if affected == 0:
            self._notify_warning('当前没有已启用的培养目标。')
            return
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()
        self._notify_success(f'已将预设应用到 {affected} 位已启用的代理人。')

    def _batch_remove_fulfilled(self) -> None:
        if self._snapshot is None or not self._state.targets:
            return
        av_map = {a.avatar_id: a for a in self._snapshot.avatars}
        policy = self._current_weapon_policy()
        kept: list[CultivateTarget] = []
        removed = 0
        for t in self._state.targets:
            av = av_map.get(t.avatar_id)
            if av is not None and is_target_fulfilled(
                av,
                t,
                weapon_catalog=self._snapshot.weapon_catalog,
                weapon_policy=policy,
                strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            ):
                removed += 1
            else:
                kept.append(t)
        self._state.targets = kept
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()
        self._notify_success(f'已移除 {removed} 位已达标的代理人。' if removed else '当前没有已达标的代理人。')

    def _on_add_target_clicked(self) -> None:
        if self._snapshot is None or not self._snapshot.avatars:
            self._notify_warning('请先导入浏览器采集的快照 JSON。')
            return
        dlg = TargetEditDialog(
            self._snapshot.avatars,
            self._snapshot.weapon_catalog,
            existing=None,
            mapped_avatar_ids=set(self._snapshot.avatar_materials.keys()),
            weapon_policy=self._current_weapon_policy(),
            strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            parent=self.window(),
        )
        if dlg.exec():
            new_t = dlg.build_target()
            replaced = False
            for idx, old in enumerate(self._state.targets):
                if old.avatar_id == new_t.avatar_id:
                    self._state.targets[idx] = new_t
                    replaced = True
                    break
            if not replaced:
                self._state.targets.append(new_t)
            self._get_store().save(self.ctx.current_instance_idx, self._state)
            self._refresh_target_table()
            self.recalculate_from_snapshot()

    def _on_edit_target(self, target_idx: int) -> None:
        if target_idx < 0 or target_idx >= len(self._state.targets):
            return
        if self._snapshot is None:
            self._notify_warning('请先导入快照后再编辑目标。')
            return
        dlg = TargetEditDialog(
            self._snapshot.avatars,
            self._snapshot.weapon_catalog,
            existing=self._state.targets[target_idx],
            mapped_avatar_ids=set(self._snapshot.avatar_materials.keys()),
            weapon_policy=self._current_weapon_policy(),
            strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            parent=self.window(),
        )
        if dlg.exec():
            self._state.targets[target_idx] = dlg.build_target()
            self._get_store().save(self.ctx.current_instance_idx, self._state)
            self._refresh_target_table()
            self.recalculate_from_snapshot()

    def _on_delete_target(self, target_idx: int) -> None:
        if target_idx < 0 or target_idx >= len(self._state.targets):
            return
        self._state.targets.pop(target_idx)
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()

    def _on_clear_targets_clicked(self) -> None:
        self._state.targets.clear()
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table()
        self.recalculate_from_snapshot()

    def _on_toggle_target_enabled(self, target_idx: int, checked: bool) -> None:
        if 0 <= target_idx < len(self._state.targets):
            self._state.targets[target_idx].enabled = checked
            self._get_store().save(self.ctx.current_instance_idx, self._state)
            self._refresh_target_table()
            self.recalculate_from_snapshot()

    # ─── 表格渲染 ─────────────────────────────────────────────

    @staticmethod
    def _make_item(
        text: str,
        *,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        color: QColor | None = None,
        bold: bool = False,
        tooltip: str = '',
    ) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setTextAlignment(align)
        if color is not None:
            item.setForeground(color)
        if bold:
            font = item.font()
            font.setWeight(QFont.Weight.DemiBold)
            item.setFont(font)
        if tooltip:
            item.setToolTip(tooltip)
        return item

    def _refresh_target_table(self) -> None:
        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        mapped_ids = set(self._snapshot.avatar_materials.keys()) if self._snapshot else set()
        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus

        kw = self.target_search_edit.text().strip().lower()
        filt = str(self.target_filter_combo.currentData() or 'all')

        visible_rows: list[tuple[int, CultivateTarget, Any, bool, Any]] = []
        enabled_total = 0
        fulfilled_enabled = 0
        pending_enabled = 0

        for real_idx, target in enumerate(self._state.targets):
            av = av_map.get(target.avatar_id)
            fulfilled = (
                is_target_fulfilled(
                    av,
                    target,
                    weapon_catalog=weapon_catalog,
                    weapon_policy=policy,
                    strip_mindscape_bonus=strip_bonus,
                )
                if av is not None
                else False
            )
            if target.enabled:
                enabled_total += 1
                if fulfilled:
                    fulfilled_enabled += 1
                else:
                    pending_enabled += 1

            resolved_wp = (
                resolve_effective_weapon(av, target, weapon_catalog=weapon_catalog, weapon_policy=policy)
                if av is not None
                else None
            )

            # 过滤逻辑
            if filt == 'S' and (av is None or av.rarity != 'S'):
                continue
            if filt == 'A' and (av is None or av.rarity != 'A'):
                continue
            if filt == 'pending' and fulfilled:
                continue
            if filt == 'fulfilled' and not fulfilled:
                continue
            if kw:
                hay = ' '.join(
                    [
                        target.avatar_name or (av.name if av else ''),
                        resolved_wp.name if resolved_wp else '',
                        resolved_wp.signature_name if resolved_wp else '',
                    ]
                ).lower()
                if kw not in hay:
                    continue

            visible_rows.append((real_idx, target, av, fulfilled, resolved_wp))

        # 更新目标 KPI 与分段标题
        total_targets = len(self._state.targets)
        self.kpi_targets_val.setText(f'{enabled_total} / {total_targets} 位')
        self.kpi_targets_sub.setText(f'待培养 {pending_enabled} · 已达标 {fulfilled_enabled}')
        self.target_count_label.setText(
            f'显示 {len(visible_rows)} / {total_targets} 位（已启用 {enabled_total} 位）'
        )
        if 'targets' in self.pivot.items:
            self.pivot.items['targets'].setText(f'培养目标 ({total_targets})')

        # 先彻底清空旧行与单元格内嵌控件，避免重载时产生游离残留控件
        self.target_table.clearContents()
        self.target_table.setRowCount(0)
        self.target_table.setRowCount(len(visible_rows))
        for r, (real_idx, target, av, fulfilled, resolved_wp) in enumerate(visible_rows):
            muted = not target.enabled

            # Col 0: 启用勾选
            cb_wrap = QWidget()
            cb = CheckBox(cb_wrap)
            cb.setChecked(target.enabled)
            cb.stateChanged.connect(
                lambda state, tidx=real_idx: self._on_toggle_target_enabled(
                    tidx, state == Qt.CheckState.Checked.value
                )
            )
            cb_lay = QHBoxLayout(cb_wrap)
            cb_lay.setContentsMargins(0, 0, 0, 0)
            cb_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb_lay.addWidget(cb)
            self.target_table.setCellWidget(r, 0, cb_wrap)

            # Col 1: 代理人 [S/A] 名称 + 影画 + 达标状态
            rarity = av.rarity if av and av.rarity else '?'
            name = target.avatar_name or (av.name if av else str(target.avatar_id))
            rank_tag = f' · {av.rank}影' if av and av.unlocked else (' · 未拥有' if av else '')
            status_suffix = ' ✓' if fulfilled else ''
            name_text = f'[{rarity}] {name}{rank_tag}{status_suffix}'
            name_color = COLOR_MUTED if muted else (COLOR_GOLD if rarity == 'S' else COLOR_PURPLE)
            boss_tip = ''
            if self._snapshot and target.avatar_id in self._snapshot.avatar_materials:
                bm = self._snapshot.avatar_materials[target.avatar_id]
                boss_tip = f'核心材料：{bm.expert_name or "未知"} / {bm.weekly_name or "未知"}'
            else:
                boss_tip = '快照未采集该代理人的核心材料映射'
            self.target_table.setItem(
                r, 1, self._make_item(name_text, color=name_color, bold=not muted, tooltip=boss_tip)
            )

            # Col 2: 等级 / 突破上限
            if av and av.unlocked:
                cap = avatar_level_cap(av.promotes)
                if av.level >= target.target_level:
                    lv_txt = f'Lv.{av.level} ✓'
                    lv_color = COLOR_MUTED if muted else COLOR_OK
                elif av.level == cap and cap < target.target_level:
                    lv_txt = f'Lv.{av.level}/{cap} → {target.target_level}'
                    lv_color = COLOR_MUTED if muted else COLOR_WARN
                else:
                    lv_txt = f'Lv.{av.level}/{cap} → {target.target_level}'
                    lv_color = COLOR_MUTED if muted else None
            else:
                lv_txt = f'Lv.1 → {target.target_level}'
                lv_color = COLOR_MUTED if muted else COLOR_INFO
            self.target_table.setItem(
                r, 2, self._make_item(lv_txt, align=Qt.AlignmentFlag.AlignCenter, color=lv_color)
            )

            # Col 3: 核心技 + 缺核心映射提醒
            core_tgt_num = int(target.target_skills.get(SkillType.CORE.value, 7))
            core_cur_num = av.skills.get(SkillType.CORE.value, 1) if av and av.unlocked else 1
            core_cur = CORE_SKILL_LABELS.get(core_cur_num, '0')
            core_tgt = CORE_SKILL_LABELS.get(core_tgt_num, 'F')
            missing_boss_map = (core_tgt_num > core_cur_num) and (target.avatar_id not in mapped_ids)
            if core_cur_num >= core_tgt_num:
                core_txt = f'{core_cur} ✓'
                core_color = COLOR_MUTED if muted else COLOR_OK
                core_tip = '核心技已达目标'
            elif missing_boss_map:
                core_txt = f'{core_cur} → {core_tgt} (未采映射)'
                core_color = COLOR_MUTED if muted else COLOR_WARN
                core_tip = '该代理人需升级核心技，但当前快照未采集其高维数据/周本材料映射；请在脚本猫中勾选该代理人采集一次。'
            else:
                core_txt = f'{core_cur} → {core_tgt}'
                core_color = COLOR_MUTED if muted else None
                core_tip = boss_tip
            self.target_table.setItem(
                r,
                3,
                self._make_item(
                    core_txt,
                    align=Qt.AlignmentFlag.AlignCenter,
                    color=core_color,
                    tooltip=core_tip,
                ),
            )

            # Col 4: 5 项普通技 (真实基础等级 → 目标)
            base_skills = (
                get_agent_base_skills(av, strip_mindscape_bonus=strip_bonus)
                if av is not None
                else {st: 1 for st in NORMAL_SKILL_TYPES}
            )
            cur_list = [base_skills.get(st, 1) for st in NORMAL_SKILL_TYPES]
            tgt_list = [int(target.target_skills.get(st, 1)) for st in NORMAL_SKILL_TYPES]
            cur_str = '/'.join(str(x) for x in cur_list)
            all_sk_met = all(c >= tg for c, tg in zip(cur_list, tgt_list, strict=True))
            if all_sk_met:
                sk_txt = f'{cur_str} ✓'
                sk_color = COLOR_MUTED if muted else COLOR_OK
            else:
                tgt_str = str(tgt_list[0]) if len(set(tgt_list)) == 1 else '/'.join(str(x) for x in tgt_list)
                sk_txt = f'{cur_str} → {tgt_str}'
                sk_color = COLOR_MUTED if muted else None
            sk_tip = (
                f'普攻/闪避/支援/特殊/连携：当前基础 {cur_str} → 目标 {"/".join(str(x) for x in tgt_list)}'
            )
            self.target_table.setItem(r, 4, self._make_item(sk_txt, color=sk_color, tooltip=sk_tip))

            # Col 5: 音擎核算状态（明确区分专武已装 / 专武仓库未装 / 未持有专武跳过）
            wp_color: QColor | None = COLOR_MUTED if muted else None
            wp_tip = ''
            if resolved_wp is None:
                wp_txt = '待导入快照'
                wp_color = COLOR_MUTED
            elif resolved_wp.weapon_id is None:
                wp_txt = resolved_wp.status_label
                if resolved_wp.signature_name:
                    wp_tip = f'专属音擎「{resolved_wp.signature_name}」未持有；当前策略自动跳过音擎材料。'
                wp_color = COLOR_MUTED
            else:
                wcap = weapon_level_cap(resolved_wp.current_promotes)
                if resolved_wp.current_level >= target.target_weapon_level:
                    wp_txt = f'{resolved_wp.name} [{resolved_wp.status_label}] Lv.{resolved_wp.current_level} ✓'
                    wp_color = COLOR_MUTED if muted else COLOR_OK
                else:
                    wp_txt = (
                        f'{resolved_wp.name} [{resolved_wp.status_label}] '
                        f'Lv.{resolved_wp.current_level}/{wcap} → {target.target_weapon_level}'
                    )
                    if not muted:
                        if resolved_wp.source == 'signature_unequipped':
                            wp_color = COLOR_INFO
                        elif resolved_wp.source == 'signature_equipped':
                            wp_color = None
                        else:
                            wp_color = COLOR_WARN
                wp_tip = (
                    f'{resolved_wp.name} ({resolved_wp.rarity}级) | 状态：{resolved_wp.status_label} | '
                    f'当前 Lv.{resolved_wp.current_level}/{wcap} → 目标 Lv.{target.target_weapon_level}'
                )
            self.target_table.setItem(r, 5, self._make_item(wp_txt, color=wp_color, tooltip=wp_tip))

            # Col 6: 操作按钮
            ops = QWidget()
            ops_lay = QHBoxLayout(ops)
            ops_lay.setContentsMargins(4, 2, 4, 2)
            ops_lay.setSpacing(4)
            edit_btn = PushButton('编辑', ops)
            edit_btn.setFixedWidth(54)
            edit_btn.clicked.connect(lambda _c=False, tidx=real_idx: self._on_edit_target(tidx))
            del_btn = PushButton('删', ops)
            del_btn.setFixedWidth(40)
            del_btn.clicked.connect(lambda _c=False, tidx=real_idx: self._on_delete_target(tidx))
            ops_lay.addWidget(edit_btn)
            ops_lay.addWidget(del_btn)
            self.target_table.setCellWidget(r, 6, ops)

    # ─── 离线即时核算与渲染 ───────────────────────────────────

    def recalculate_from_snapshot(self) -> None:
        """基于本地快照与目标配置 0ms 离线核算并刷新所有视图。"""
        if self._snapshot is None:
            self.render_summary(PlanCalculationSummary())
            return
        self._save_strategy_config()
        opts = self._config.to_planner_options() if self._config else PlannerOptions()
        registry = MaterialDungeonRegistry(custom_override_file=self._get_store().custom_material_map_file)
        summary = plan_from_snapshot(
            snapshot=self._snapshot,
            targets=self._state.targets,
            options=opts,
            strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            registry=registry,
        )
        self.render_summary(summary)

    def render_summary(self, summary: PlanCalculationSummary) -> None:
        self._last_summary = summary
        cp_entries = summary.charge_plan_entries
        nh_entries = summary.notorious_hunt_entries
        cp_cnt = len(cp_entries)
        nh_cnt = len(nh_entries)
        daily = self._config.daily_stamina if self._config else 240

        # 刷新顶部 KPI 指标卡
        self.kpi_stamina_val.setText(f'{summary.total_stamina:,}')
        self.kpi_stamina_sub.setText(
            f'按 {daily}/天 · 约 {summary.estimated_days} 天' if summary.total_stamina > 0 else '当前无需额外电量'
        )
        sim_cnt = sum(1 for e in cp_entries if e.category_name == '实战模拟室')
        exp_cnt = sum(1 for e in cp_entries if e.category_name == '专业挑战室')
        dp_cnt = sum(1 for e in cp_entries if e.category_name == '恶名狩猎')
        self.kpi_charge_val.setText(f'{cp_cnt} 条')
        self.kpi_charge_sub.setText(f'实战模拟 {sim_cnt} · 专业挑战 {exp_cnt} · 深度追猎 {dp_cnt}')
        self.kpi_hunt_val.setText(f'{nh_cnt} 条')
        nh_runs = sum(e.plan_times for e in nh_entries)
        self.kpi_hunt_sub.setText(f'合计免费周本 {nh_runs} 次' if nh_cnt else '暂无周本缺口')

        # 刷新分段标题徽标
        if 'plans' in self.pivot.items:
            self.pivot.items['plans'].setText(f'刷本计划 ({cp_cnt + nh_cnt})')
        lack_cnt = sum(1 for m in summary.material_lines if m.lack > 0)
        if 'materials' in self.pivot.items:
            self.pivot.items['materials'].setText(f'材料缺口 ({lack_cnt})')

        can_write = (cp_cnt + nh_cnt) > 0
        self.write_plan_btn.setEnabled(can_write)
        self.plan_write_mirror_btn.setEnabled(can_write)

        # 刷新提示横幅（特殊材料缺口 / 未映射新版本材料 / 缺失核心映射，自动去重）
        notice_lines: list[str] = []
        if summary.special_materials:
            sp_txt = '、'.join(f'{m.name} ×{m.lack}' for m in summary.special_materials)
            notice_lines.append(f'非副本特殊材料缺口：{sp_txt}（需通过活动 / 商店 / 丽都城募获取）')
        if summary.unmapped_materials:
            un_txt = '、'.join(f'{m.name} ×{m.lack}' for m in summary.unmapped_materials)
            notice_lines.append(
                f'暂未映射副本的新版本材料：{un_txt}（当前 OneDragon 副本库尚未收录，已自动跳过写入；可在 custom_material_map.json 补充）'
            )
        filtered_warns = [
            w for w in summary.warnings
            if not (summary.unmapped_materials and w.startswith('未映射材料：'))
        ]
        if filtered_warns:
            shown_warns = filtered_warns[:3]
            if len(filtered_warns) > 3:
                shown_warns.append(f'另有 {len(filtered_warns) - 3} 条提示，请检查未采集核心映射的代理人。')
            notice_lines.extend(shown_warns)

        if notice_lines:
            self.notice_label.setText('\n'.join(notice_lines))
            self.notice_card.setVisible(True)
        else:
            self.notice_card.setVisible(False)

        # 刷新刷本计划表
        all_entries = [*cp_entries, *nh_entries]
        self.plan_table.setRowCount(len(all_entries))
        for r, entry in enumerate(all_entries):
            is_charge = entry.target_plan == 'charge_plan'
            target_label = '体力计划' if is_charge else '恶名狩猎(免费)'
            dungeon_txt = f'{entry.category_name} / {entry.mission_type_name}'
            if entry.mission_name:
                dungeon_txt += f' / {entry.mission_name}'
            card_txt = f'{entry.card_num} 张' if entry.category_name == '实战模拟室' else '-'
            stamina_txt = f'{entry.total_stamina:,}' if entry.total_stamina > 0 else '免费'

            self.plan_table.setItem(
                r,
                0,
                self._make_item(
                    target_label,
                    align=Qt.AlignmentFlag.AlignCenter,
                    color=COLOR_INFO if is_charge else COLOR_OK,
                    bold=True,
                ),
            )
            self.plan_table.setItem(r, 1, self._make_item(dungeon_txt))
            self.plan_table.setItem(r, 2, self._make_item(card_txt, align=Qt.AlignmentFlag.AlignCenter))
            self.plan_table.setItem(
                r, 3, self._make_item(f'{entry.plan_times} 场', align=Qt.AlignmentFlag.AlignCenter, bold=True)
            )
            self.plan_table.setItem(
                r,
                4,
                self._make_item(
                    stamina_txt,
                    align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    color=COLOR_OK if entry.total_stamina == 0 else None,
                ),
            )
            self.plan_table.setItem(r, 5, self._make_item(entry.lack_summary))

        self._refresh_plan_meta()
        self._render_material_table()

    def _render_material_table(self) -> None:
        lines: list[MaterialShortfall] = self._last_summary.material_lines if self._last_summary else []
        only_lack = self.only_lack_cb.isChecked()
        cat_group = str(self.mat_category_combo.currentData() or 'all')
        allowed_cats = CATEGORY_FILTER_GROUPS.get(cat_group)
        kw = self.mat_search_edit.text().strip().lower()

        filtered: list[MaterialShortfall] = []
        for line in lines:
            if only_lack and line.lack <= 0:
                continue
            if allowed_cats is not None and line.category not in allowed_cats:
                continue
            if kw and kw not in line.name.lower():
                continue
            filtered.append(line)

        total_lack_items = sum(1 for m in lines if m.lack > 0)
        self.material_count_label.setText(
            f'显示 {len(filtered)} / {len(lines)} 项（缺口 {total_lack_items} 项）'
        )

        self.material_table.setRowCount(len(filtered))
        right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for r, line in enumerate(filtered):
            cat_label = CATEGORY_DISPLAY_NAMES.get(line.category, line.category)
            self.material_table.setItem(
                r, 0, self._make_item(cat_label, align=Qt.AlignmentFlag.AlignCenter, color=COLOR_MUTED)
            )
            self.material_table.setItem(r, 1, self._make_item(line.name, bold=line.lack > 0))
            self.material_table.setItem(r, 2, self._make_item(f'{line.owned:,}', align=right_align))
            self.material_table.setItem(r, 3, self._make_item(f'{line.need:,}', align=right_align))
            synth_txt = f'+{line.synthesized:,}' if line.synthesized > 0 else '-'
            self.material_table.setItem(
                r,
                4,
                self._make_item(
                    synth_txt,
                    align=right_align,
                    color=COLOR_INFO if line.synthesized > 0 else COLOR_MUTED,
                ),
            )
            if line.lack > 0:
                lack_item = self._make_item(f'缺 {line.lack:,}', align=right_align, color=COLOR_DANGER, bold=True)
            else:
                lack_item = self._make_item('已足够', align=right_align, color=COLOR_OK)
            self.material_table.setItem(r, 5, lack_item)

    # ─── 写入一条龙计划 ───────────────────────────────────────

    def _on_write_plans_clicked(self) -> None:
        if self._last_summary is None:
            return
        self._save_strategy_config()
        idx = self.ctx.current_instance_idx
        charge_cfg = self.ctx.run_context.get_config(
            app_id='charge_plan',
            instance_idx=idx,
            group_id=DEFAULT_GROUP_ID,
        )
        hunt_cfg = self.ctx.run_context.get_config(
            app_id='notorious_hunt',
            instance_idx=idx,
            group_id=DEFAULT_GROUP_ID,
        )
        cfg = self._config
        write_mode = (
            PlanWriteMode(cfg.write_mode)
            if cfg and cfg.write_mode in (m.value for m in PlanWriteMode)
            else PlanWriteMode.MANAGED_REPLACE
        )
        sync_opts = PlanSyncOptions(
            write_mode=write_mode,
            predefined_team_idx=cfg.predefined_team_idx if cfg else -1,
            auto_battle_config=cfg.auto_battle_config if cfg else '全配队通用',
            notorious_hunt_buff_num=cfg.notorious_hunt_buff_num if cfg else 1,
        )
        res = apply_plan_summary(
            summary=self._last_summary,
            charge_config=charge_cfg,
            notorious_config=hunt_cfg,
            sync_opts=sync_opts,
            existing_managed_charge_ids=self._state.managed_charge_plan_ids,
            existing_managed_notorious_ids=self._state.managed_notorious_hunt_ids,
            ctx=self.ctx,
        )
        self._state.managed_charge_plan_ids = res.new_managed_charge_plan_ids
        self._state.managed_notorious_hunt_ids = res.new_managed_notorious_hunt_ids
        self._get_store().save(idx, self._state)

        msg = (
            f'写入完成：体力计划写入 {res.charge_plan_written} 条（替换旧托管 {res.charge_plan_removed} 条），'
            f'恶名狩猎写入 {res.notorious_hunt_written} 条（替换旧托管 {res.notorious_hunt_removed} 条）。'
            f'切换至「一条龙 → 体力计划 / 恶名狩猎」即可查看。'
        )
        if res.skipped_invalid:
            msg += f'（已跳过 {len(res.skipped_invalid)} 条未收录关卡）'
            self._notify_warning(msg)
        else:
            self._notify_success(msg)

    # ─── 通知辅助 ─────────────────────────────────────────────

    def _notify_success(self, content: str) -> None:
        InfoBar.success('养成材料规划', content, duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _notify_warning(self, content: str) -> None:
        InfoBar.warning('养成材料规划', content, duration=6000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _notify_error(self, content: str) -> None:
        InfoBar.error('养成材料规划', content, duration=7000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
