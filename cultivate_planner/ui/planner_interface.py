"""养成材料规划主设置页（`AppSettingProvider(SettingType.INTERFACE)`）。

交互流程（纯离线、零端口监听、零 Cookie 存储）：
1. 在浏览器官方养成指南页通过采集器完成「采集快照数据」与「复制快照 JSON」；
2. 点击本页「从剪贴板导入」或「导入文件 / 粘贴」加载快照；
3. 在「培养目标」页按需勾选代理人、切换音擎策略或配置个体培养目标，离线自动重算；
4. 点击「写入计划」同步至 OneDragon「体力计划」与「恶名狩猎」。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon_qt.services.app_setting.app_setting_provider import GroupIdMixin
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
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
    PillPushButton,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    SegmentedWidget,
    SpinBox,
    StrongBodyLabel,
    SubtitleLabel,
    TableWidget,
    qconfig,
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
    DungeonFarmEntry,
    MaterialShortfall,
    PlanCalculationSummary,
    PlannerOptions,
    PlanWriteMode,
    ShortfallBadgeItem,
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
from .styles import (
    AgentNameCell,
    BadgeLabel,
    CenteredBadgeCell,
    DungeonNameCell,
    InventoryStrip,
    KpiCard,
    LevelProgressCell,
    MaterialNameCell,
    NoticeBanner,
    ShortfallCellWidget,
    SplitScheduleCell,
    WeaponStatusCell,
    apply_divider_style,
    get_palette,
    make_hdivider,
    make_vdivider,
)
from .target_edit_dialog import TargetEditDialog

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

CATEGORY_BADGE_TONES: dict[str, str] = {
    'denny': 'gold',
    'agent_exp': 'green',
    'weapon_exp': 'cyan',
    'agent_cert': 'blue',
    'skill_chip': 'purple',
    'weapon_mod': 'cyan',
    'expert': 'amber',
    'notorious': 'gold',
    'special': 'purple',
    'unknown': 'red',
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
    ('仅核算已持有专属音擎（含仓库未装备）', WeaponPlanPolicy.SIGNATURE_ONLY.value),
    ('优先已持有专属音擎，未持有则采用当前装备', WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED.value),
    ('始终采用当前装备音擎', WeaponPlanPolicy.EQUIPPED_ONLY.value),
)

WRITE_MODE_LABELS: dict[str, str] = {
    PlanWriteMode.MANAGED_REPLACE.value: '仅更新本插件托管条目',
    PlanWriteMode.APPEND.value: '追加到现有计划末尾',
    PlanWriteMode.OVERWRITE_ALL.value: '清空并全量覆盖',
}

TARGET_FILTER_DEFS: tuple[tuple[str, str], ...] = (
    ('owned', '已拥有'),
    ('S', 'S 级'),
    ('A', 'A 级'),
    ('pending', '待培养'),
    ('enabled', '已勾选'),
    ('fulfilled', '已达标'),
    ('unowned', '未拥有'),
)

PLAN_FILTER_DEFS: tuple[tuple[str, str], ...] = (
    ('all', '全部'),
    ('charge_plan', '体力计划'),
    ('notorious_hunt', '恶名狩猎'),
)

SETTINGS_LABEL_WIDTH = 112


def format_sync_timestamp(raw: str) -> str:
    """将快照导出时间戳转换为本机时区 `YYYY-MM-DD HH:MM`（无时区旧串原样截取）。"""
    text = (raw or '').strip()
    if not text:
        return ''
    try:
        iso = f'{text[:-1]}+00:00' if text.endswith(('Z', 'z')) else text
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime('%Y-%m-%d %H:%M')
    except ValueError:
        return text[:16].replace('T', ' ')


@dataclass
class _AggregatedDungeon:
    """将同一副本关卡的多条拆卡条目聚合为单行展示模型（不影响实际拆卡写入）。"""

    target_plan: str
    category_name: str
    mission_type_name: str
    mission_name: str | None
    splits: list[tuple[str, int]] = field(default_factory=list)
    total_cards: int = 0
    total_runs: int = 0
    stamina_per_run: int = 0
    total_stamina: int = 0
    shortfall_items: list[ShortfallBadgeItem] = field(default_factory=list)
    fallback_summary: str = ''

    @property
    def is_deep_pursuit(self) -> bool:
        return self.target_plan == 'charge_plan' and self.category_name == '恶名狩猎'


@dataclass
class _TargetRowHandle:
    """Tab 1 单行控件句柄，支持勾选/取消勾选时原地刷新样式而不重建表格。"""

    visual_row: int
    checkbox: CheckBox
    agent_cell: AgentNameCell
    level_cell: LevelProgressCell
    core_item: QTableWidgetItem
    core_tone: str
    skill_item: QTableWidgetItem
    skill_tone: str
    weapon_cell: WeaponStatusCell

    def apply_muted(self, muted: bool) -> None:
        pal = get_palette()
        self.agent_cell.set_muted(muted)
        self.level_cell.set_muted(muted)
        self.weapon_cell.set_muted(muted)
        self._apply_item_color(self.core_item, self.core_tone, muted, pal)
        self._apply_item_color(self.skill_item, self.skill_tone, muted, pal)

    @staticmethod
    def _apply_item_color(item: QTableWidgetItem, tone: str, muted: bool, pal) -> None:
        if muted:
            item.setForeground(QColor(pal.text_disabled))
        elif tone and tone in pal.tones:
            item.setForeground(QColor(pal.tones[tone].text))
        else:
            item.setForeground(QColor(pal.text_primary))


def aggregate_plan_entries(summary: PlanCalculationSummary) -> list[_AggregatedDungeon]:
    """按副本关卡聚合刷取计划条目（保留原始顺序与完整拆卡明细）。"""
    grouped: dict[tuple[str, str, str, str], _AggregatedDungeon] = {}
    order: list[tuple[str, str, str, str]] = []

    all_entries: list[DungeonFarmEntry] = [
        *summary.charge_plan_entries,
        *summary.notorious_hunt_entries,
    ]
    for entry in all_entries:
        key = (
            entry.target_plan,
            entry.category_name,
            entry.mission_type_name,
            entry.mission_name or '',
        )
        if key not in grouped:
            grouped[key] = _AggregatedDungeon(
                target_plan=entry.target_plan,
                category_name=entry.category_name,
                mission_type_name=entry.mission_type_name,
                mission_name=entry.mission_name,
                stamina_per_run=entry.stamina_per_run,
                fallback_summary=entry.lack_summary,
            )
            order.append(key)
        agg = grouped[key]
        agg.splits.append((entry.card_num, entry.plan_times))
        agg.total_runs += entry.plan_times
        agg.total_stamina += entry.total_stamina
        if entry.total_cards > 0:
            agg.total_cards = max(agg.total_cards, entry.total_cards)
        elif entry.category_name == '实战模拟室' and entry.card_num.isdigit():
            agg.total_cards += int(entry.card_num) * entry.plan_times
        if entry.shortfall_items:
            seen = {(it.name, it.tier) for it in agg.shortfall_items}
            for item in entry.shortfall_items:
                sig = (item.name, item.tier)
                if sig not in seen:
                    agg.shortfall_items.append(item)
                    seen.add(sig)

    return [grouped[k] for k in order]


class CultivatePlannerInterface(VerticalScrollInterface, GroupIdMixin):
    """绝区零养成材料规划富交互界面（快照导入 + 离线核算 + 同进程写入计划）。"""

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
        self._target_filter_key: str = 'owned'
        self._plan_filter_key: str = 'all'
        self._target_row_handles: dict[int, _TargetRowHandle] = {}
        self._dividers: list[QFrame] = []
        self._theme_connected: bool = False

    # ─── 顶层布局构建 ─────────────────────────────────────────

    def get_content_widget(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(10)

        layout.addWidget(self._build_header_card(root))
        layout.addWidget(self._build_notice_banner(root))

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

        if not self._theme_connected:
            qconfig.themeChanged.connect(self._on_theme_changed)
            self.destroyed.connect(self._disconnect_theme_signal)
            self._theme_connected = True

        return root

    def _disconnect_theme_signal(self) -> None:
        if self._theme_connected:
            try:
                qconfig.themeChanged.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass
            self._theme_connected = False

    def _build_header_card(self, parent: QWidget) -> CardWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)

        # 第 1 行：主标题 + 账号状态徽章 + 右侧 3 个操作按钮
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        title_lbl = SubtitleLabel('养成材料规划', card)
        top_row.addWidget(title_lbl)

        self.status_badge = BadgeLabel('未导入快照', tone='muted', parent=card)
        top_row.addWidget(self.status_badge)
        top_row.addStretch(1)

        self.paste_import_btn = PushButton(FluentIcon.PASTE, '从剪贴板导入', card)
        self.paste_import_btn.clicked.connect(self._on_import_from_clipboard)
        top_row.addWidget(self.paste_import_btn)

        self.manual_import_btn = PushButton(FluentIcon.DOCUMENT, '导入文件 / 粘贴', card)
        self.manual_import_btn.clicked.connect(self._on_open_import_dialog)
        top_row.addWidget(self.manual_import_btn)

        self.write_plan_btn = PrimaryPushButton(FluentIcon.SAVE, '写入计划', card)
        self.write_plan_btn.setEnabled(False)
        self.write_plan_btn.clicked.connect(self._on_write_plans_clicked)
        top_row.addWidget(self.write_plan_btn)
        v.addLayout(top_row)

        # 第 2 行：独立关键库存信息条
        self.inventory_strip = InventoryStrip(card)
        self.inventory_strip.set_empty_hint(
            '尚未导入养成快照。请在浏览器官方养成页完成「采集快照数据」与「复制快照 JSON」，再点击右上角「从剪贴板导入」。'
        )
        v.addWidget(self.inventory_strip)

        # 第 3 行：4 张带语义强调色条的 KPI 指标卡
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.kpi_stamina = KpiCard('预计消耗电量', FluentIcon.SPEED_HIGH, tone='blue', parent=card)
        self.kpi_targets = KpiCard('培养目标进度', FluentIcon.PEOPLE, tone='amber', parent=card)
        self.kpi_charge = KpiCard('体力计划', FluentIcon.CALENDAR, tone='cyan', parent=card)
        self.kpi_hunt = KpiCard('恶名狩猎', FluentIcon.FLAG, tone='green', parent=card)

        self.kpi_stamina.set_value('0', '导入快照后自动离线核算')
        self.kpi_targets.set_value('0 / 0 位', '待培养 0 · 已达标 0')
        self.kpi_charge.set_value('0 条', '实战模拟 / 专业挑战 / 深度追猎')
        self.kpi_hunt.set_value('0 条', '暂无周本缺口')

        for tile in (self.kpi_stamina, self.kpi_targets, self.kpi_charge, self.kpi_hunt):
            kpi_row.addWidget(tile, stretch=1)
        v.addLayout(kpi_row)
        return card

    def _build_notice_banner(self, parent: QWidget) -> NoticeBanner:
        self.notice_banner = NoticeBanner(parent)
        self.notice_card = self.notice_banner
        return self.notice_banner

    # ─── Tab 1: 培养目标 ──────────────────────────────────────

    def _build_targets_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(10)

        # 工具栏第一行：快捷勾选 + 目标预设 + 音擎策略
        action_row = QHBoxLayout()
        action_row.setSpacing(6)

        action_row.addWidget(CaptionLabel('快捷勾选：', card))

        self.quick_select_s_btn = PushButton('只选 S 级', card)
        self.quick_select_s_btn.clicked.connect(lambda _c=False: self._quick_select_targets('S'))
        action_row.addWidget(self.quick_select_s_btn)

        self.quick_select_a_btn = PushButton('只选 A 级', card)
        self.quick_select_a_btn.clicked.connect(lambda _c=False: self._quick_select_targets('A'))
        action_row.addWidget(self.quick_select_a_btn)

        self.quick_select_unmaxed_btn = PushButton('仅选未满级', card)
        self.quick_select_unmaxed_btn.clicked.connect(lambda _c=False: self._quick_select_targets('unmaxed'))
        action_row.addWidget(self.quick_select_unmaxed_btn)

        self.quick_select_all_btn = PushButton('全选', card)
        self.quick_select_all_btn.clicked.connect(lambda _c=False: self._quick_select_targets('all'))
        action_row.addWidget(self.quick_select_all_btn)

        self.quick_select_none_btn = PushButton('取消全选', card)
        self.quick_select_none_btn.clicked.connect(lambda _c=False: self._quick_select_targets('none'))
        action_row.addWidget(self.quick_select_none_btn)

        div = make_vdivider(card, height=20)
        self._dividers.append(div)
        action_row.addWidget(div)

        self.preset_btn = DropDownPushButton(FluentIcon.SETTING, '目标预设', card)
        preset_menu = RoundMenu(parent=self.preset_btn)
        preset_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '60级 / 核心F / 技能11',
                triggered=lambda _c=False: self._batch_apply_preset(60, 11, 7, 60),
            )
        )
        preset_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '60级 / 核心F / 技能12',
                triggered=lambda _c=False: self._batch_apply_preset(60, 12, 7, 60),
            )
        )
        preset_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '60级 / 核心F / 技能9',
                triggered=lambda _c=False: self._batch_apply_preset(60, 9, 7, 60),
            )
        )
        preset_menu.addAction(
            Action(
                FluentIcon.SETTING,
                '60级 / 核心F（不升普通技）',
                triggered=lambda _c=False: self._batch_apply_preset(60, 1, 7, 60),
            )
        )
        self.preset_btn.setMenu(preset_menu)
        action_row.addWidget(self.preset_btn)

        action_row.addStretch(1)

        action_row.addWidget(CaptionLabel('音擎策略：', card))
        self.weapon_policy_quick_combo = ComboBox(card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_quick_combo.addItem(lbl, userData=val)
        self.weapon_policy_quick_combo.setMinimumWidth(276)
        self.weapon_policy_quick_combo.currentIndexChanged.connect(self._on_quick_weapon_policy_changed)
        action_row.addWidget(self.weapon_policy_quick_combo)
        v.addLayout(action_row)

        # 工具栏第二行：视图筛选胶囊组 + 搜索框 + 统计
        filter_row = QHBoxLayout()
        filter_row.setSpacing(5)

        self.target_filter_pills: dict[str, PillPushButton] = {}
        for key, label in TARGET_FILTER_DEFS:
            pill = PillPushButton(label, card)
            pill.setCheckable(True)
            pill.setChecked(key == self._target_filter_key)
            pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            pill.clicked.connect(lambda _c=False, k=key: self._on_target_filter_clicked(k))
            if key == 'unowned':
                pill.setVisible(False)
            self.target_filter_pills[key] = pill
            filter_row.addWidget(pill)

        filter_row.addSpacing(4)
        self.target_search_edit = SearchLineEdit(card)
        self.target_search_edit.setPlaceholderText('搜索代理人 / 音擎')
        self.target_search_edit.setMinimumWidth(162)
        self.target_search_edit.setMaximumWidth(210)
        self.target_search_edit.textChanged.connect(lambda _t='': self._refresh_target_table(preserve_scroll=False))
        filter_row.addWidget(self.target_search_edit)

        filter_row.addStretch(1)
        self.target_count_label = CaptionLabel('已勾选 0 / 0 位', card)
        filter_row.addWidget(self.target_count_label)
        v.addLayout(filter_row)

        # 培养目标清单表格
        self.target_table = TableWidget(card)
        self.target_table.setColumnCount(7)
        self.target_table.setHorizontalHeaderLabels(
            ['勾选', '代理人', '等级 / 突破', '核心技', '普通技 (现 → 目标)', '音擎核算', '操作']
        )
        self.target_table.verticalHeader().setVisible(False)
        self.target_table.verticalHeader().setDefaultSectionSize(46)
        self.target_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.target_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.target_table.setAlternatingRowColors(True)
        self.target_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        hdr = self.target_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.target_table.setColumnWidth(0, 50)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.target_table.setColumnWidth(6, 98)
        self.target_table.setMinimumHeight(380)
        v.addWidget(self.target_table, stretch=1)

        return card

    # ─── Tab 2: 刷本计划 ──────────────────────────────────────

    def _build_plans_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        self.plan_filter_pills: dict[str, PillPushButton] = {}
        for key, label in PLAN_FILTER_DEFS:
            pill = PillPushButton(label, card)
            pill.setCheckable(True)
            pill.setChecked(key == self._plan_filter_key)
            pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            pill.clicked.connect(lambda _c=False, k=key: self._on_plan_filter_clicked(k))
            self.plan_filter_pills[key] = pill
            bar.addWidget(pill)

        bar.addStretch(1)

        self.recalc_btn = PushButton(FluentIcon.SYNC, '重新核算', card)
        self.recalc_btn.clicked.connect(self.recalculate_from_snapshot)
        bar.addWidget(self.recalc_btn)

        self.plan_write_mirror_btn = PrimaryPushButton(FluentIcon.SAVE, '写入计划', card)
        self.plan_write_mirror_btn.setEnabled(False)
        self.plan_write_mirror_btn.clicked.connect(self._on_write_plans_clicked)
        bar.addWidget(self.plan_write_mirror_btn)
        v.addLayout(bar)

        self.plan_meta_label = CaptionLabel('导入快照并勾选培养目标后，此处按副本关卡聚合展示排期与材料缺口。', card)
        self.plan_meta_label.setWordWrap(True)
        v.addWidget(self.plan_meta_label)

        self.plan_table = TableWidget(card)
        self.plan_table.setColumnCount(5)
        self.plan_table.setHorizontalHeaderLabels(['目标计划', '副本关卡', '刷取排期', '预计电量', '缺口材料与数量'])
        self.plan_table.verticalHeader().setVisible(False)
        self.plan_table.verticalHeader().setDefaultSectionSize(56)
        self.plan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.plan_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.plan_table.setAlternatingRowColors(True)
        self.plan_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        hdr = self.plan_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(0, 96)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(1, 200)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(2, 186)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(3, 116)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.plan_table.setMinimumHeight(380)
        v.addWidget(self.plan_table, stretch=1)
        return card

    # ─── Tab 3: 材料缺口 ──────────────────────────────────────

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
        self.mat_category_combo.setMinimumWidth(148)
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
        self.material_table.verticalHeader().setDefaultSectionSize(40)
        self.material_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.material_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.material_table.setAlternatingRowColors(True)
        self.material_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        hdr = self.material_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.material_table.setColumnWidth(0, 108)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.material_table.setColumnWidth(2, 124)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.material_table.setColumnWidth(3, 124)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.material_table.setColumnWidth(4, 112)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.material_table.setColumnWidth(5, 148)
        self.material_table.setMinimumHeight(380)
        v.addWidget(self.material_table, stretch=1)
        return card

    # ─── Tab 4: 核算与写入设置 ────────────────────────────────

    @staticmethod
    def _make_setting_label(text: str, parent: QWidget) -> BodyLabel:
        lbl = BodyLabel(text, parent)
        lbl.setFixedWidth(SETTINGS_LABEL_WIDTH)
        return lbl

    @staticmethod
    def _configure_settings_grid(grid: QGridLayout) -> None:
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        grid.setColumnMinimumWidth(0, SETTINGS_LABEL_WIDTH)
        grid.setColumnMinimumWidth(2, 20)
        grid.setColumnMinimumWidth(3, SETTINGS_LABEL_WIDTH)
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 0)
        grid.setColumnStretch(3, 0)
        grid.setColumnStretch(4, 1)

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

        calc_hdr = QVBoxLayout()
        calc_hdr.setSpacing(2)
        calc_hdr.addWidget(StrongBodyLabel('材料核算策略', calc_card))
        calc_hdr.addWidget(CaptionLabel('调整配置后自动重新核算材料缺口与副本计划。', calc_card))
        cv.addLayout(calc_hdr)

        g1 = QGridLayout()
        self._configure_settings_grid(g1)

        g1.addWidget(self._make_setting_label('音擎核算策略：', calc_card), 0, 0)
        self.weapon_policy_combo = ComboBox(calc_card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_combo.addItem(lbl, userData=val)
        self.weapon_policy_combo.setMinimumWidth(280)
        g1.addWidget(self.weapon_policy_combo, 0, 1)

        g1.addWidget(self._make_setting_label('每日估算电量：', calc_card), 0, 3)
        self.daily_stamina_spin = SpinBox(calc_card)
        self.daily_stamina_spin.setRange(60, 1000)
        self.daily_stamina_spin.setSingleStep(20)
        self.daily_stamina_spin.setValue(240)
        g1.addWidget(self.daily_stamina_spin, 0, 4)

        g1.addWidget(self._make_setting_label('三阶材料折算：', calc_card), 1, 0)
        self.synth_combo = ComboBox(calc_card)
        self.synth_combo.addItem('保守单向 3 合 1（高阶不反拆）', userData=SynthesisMode.CONSERVATIVE_UP.value)
        self.synth_combo.addItem('官方双向折算（按 1:3:9 等效合算）', userData=SynthesisMode.BIDIRECTIONAL.value)
        self.synth_combo.setMinimumWidth(280)
        g1.addWidget(self.synth_combo, 1, 1)

        g1.addWidget(self._make_setting_label('掉落率基准：', calc_card), 1, 3)
        self.drop_combo = ComboBox(calc_card)
        self.drop_combo.addItem('期望中值（推荐）', userData=DropRateMode.EXPECTED.value)
        self.drop_combo.addItem('保守下界（按最低掉落区间估算）', userData=DropRateMode.CONSERVATIVE.value)
        g1.addWidget(self.drop_combo, 1, 4)

        cv.addLayout(g1)

        calc_div = make_hdivider(calc_card)
        self._dividers.append(calc_div)
        cv.addWidget(calc_div)

        # 分组 1：基础专项纳入（与上方左列严格对齐，三项水平舒展排布）
        basic_row = QHBoxLayout()
        basic_row.setContentsMargins(0, 2, 0, 0)
        basic_row.setSpacing(14)
        basic_row.addWidget(self._make_setting_label('基础专项纳入：', calc_card))

        basic_cbs = QHBoxLayout()
        basic_cbs.setContentsMargins(0, 0, 0, 0)
        basic_cbs.setSpacing(20)
        self.inc_denny_cb = CheckBox('包含丁尼（赏金专项）', calc_card)
        self.inc_agent_exp_cb = CheckBox('包含代理人经验（调查专项）', calc_card)
        self.inc_weapon_exp_cb = CheckBox('包含音擎经验（音擎专项）', calc_card)
        basic_cbs.addWidget(self.inc_denny_cb)
        basic_cbs.addWidget(self.inc_agent_exp_cb)
        basic_cbs.addWidget(self.inc_weapon_exp_cb)
        basic_cbs.addStretch(1)
        basic_row.addLayout(basic_cbs, stretch=1)
        cv.addLayout(basic_row)

        # 分组 2：技能等级口径
        skill_row = QHBoxLayout()
        skill_row.setContentsMargins(0, 0, 0, 0)
        skill_row.setSpacing(14)
        skill_row.addWidget(self._make_setting_label('技能等级口径：', calc_card))
        self.strip_mindscape_cb = CheckBox('3/5 影画自动剥离 +2/+4 技能加成', calc_card)
        self.strip_mindscape_cb.setChecked(True)
        skill_row.addWidget(self.strip_mindscape_cb)
        skill_row.addStretch(1)
        cv.addLayout(skill_row)

        outer.addWidget(calc_card)

        # 卡 2：写入一条龙配置
        write_card = CardWidget(wrap)
        wv = QVBoxLayout(write_card)
        wv.setContentsMargins(16, 12, 16, 14)
        wv.setSpacing(10)

        write_hdr = QVBoxLayout()
        write_hdr.setSpacing(2)
        write_hdr.addWidget(StrongBodyLabel('写入一条龙配置', write_card))
        write_hdr.addWidget(CaptionLabel('配置写入 OneDragon 体力计划与恶名狩猎时的合并策略与默认编队。', write_card))
        wv.addLayout(write_hdr)

        g2 = QGridLayout()
        self._configure_settings_grid(g2)

        g2.addWidget(self._make_setting_label('写入计划模式：', write_card), 0, 0)
        self.write_mode_combo = ComboBox(write_card)
        self.write_mode_combo.addItem('仅更新本插件托管条目（保留手动计划）', userData=PlanWriteMode.MANAGED_REPLACE.value)
        self.write_mode_combo.addItem('追加到现有计划末尾', userData=PlanWriteMode.APPEND.value)
        self.write_mode_combo.addItem('清空并全量覆盖', userData=PlanWriteMode.OVERWRITE_ALL.value)
        self.write_mode_combo.setMinimumWidth(280)
        g2.addWidget(self.write_mode_combo, 0, 1)

        g2.addWidget(self._make_setting_label('默认预备编队：', write_card), 0, 3)
        self.team_combo = ComboBox(write_card)
        g2.addWidget(self.team_combo, 0, 4)

        g2.addWidget(self._make_setting_label('恶名狩猎 BUFF：', write_card), 1, 0)
        self.buff_combo = ComboBox(write_card)
        self.buff_combo.addItem('第 1 个 BUFF', userData=1)
        self.buff_combo.addItem('第 2 个 BUFF', userData=2)
        self.buff_combo.addItem('第 3 个 BUFF', userData=3)
        g2.addWidget(self.buff_combo, 1, 1)

        wv.addLayout(g2)

        write_div = make_hdivider(write_card)
        self._dividers.append(write_div)
        wv.addWidget(write_div)

        exec_row = QHBoxLayout()
        exec_row.setContentsMargins(0, 2, 0, 0)
        exec_row.setSpacing(14)
        exec_lbl = self._make_setting_label('自动与周本：', write_card)
        exec_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        exec_row.addWidget(exec_lbl)

        exec_cbs = QVBoxLayout()
        exec_cbs.setContentsMargins(0, 0, 0, 0)
        exec_cbs.setSpacing(10)
        self.deep_pursuit_cb = CheckBox(
            '恶名狩猎超出每周 3 次免费额度时，将剩余场次写入体力计划「深度追猎」（60 电量/场）',
            write_card,
        )
        self.auto_write_cb = CheckBox('在「一条龙」中运行本应用时自动重算并写入计划', write_card)
        exec_cbs.addWidget(self.deep_pursuit_cb)
        exec_cbs.addWidget(self.auto_write_cb)
        exec_row.addLayout(exec_cbs, stretch=1)
        wv.addLayout(exec_row)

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

    # ─── 主题同步与外层滚动区定位 ─────────────────────────────

    def _on_theme_changed(self) -> None:
        self.status_badge.refresh_theme()
        self.inventory_strip.refresh_theme()
        for tile in (self.kpi_stamina, self.kpi_targets, self.kpi_charge, self.kpi_hunt):
            tile.refresh_theme()
        self.notice_banner.refresh_theme()
        for div in self._dividers:
            apply_divider_style(div)
        self._refresh_target_table(preserve_scroll=True)
        if self._last_summary is not None:
            self._render_plan_table()
            self._render_material_table()

    def _outer_scroll_area(self) -> QScrollArea | None:
        return self.findChild(QScrollArea)

    def _capture_scroll_state(self) -> tuple[int, int]:
        table_val = self.target_table.verticalScrollBar().value()
        outer = self._outer_scroll_area()
        outer_val = outer.verticalScrollBar().value() if outer is not None else 0
        return table_val, outer_val

    def _restore_scroll_state(self, table_val: int, outer_val: int) -> None:
        tb_bar = self.target_table.verticalScrollBar()
        tb_bar.setValue(min(table_val, tb_bar.maximum()))
        outer = self._outer_scroll_area()
        if outer is not None:
            o_bar = outer.verticalScrollBar()
            o_bar.setValue(min(outer_val, o_bar.maximum()))

        def _deferred_restore() -> None:
            try:
                tb_bar_d = self.target_table.verticalScrollBar()
                tb_bar_d.setValue(min(table_val, tb_bar_d.maximum()))
                outer_d = self._outer_scroll_area()
                if outer_d is not None:
                    o_bar_d = outer_d.verticalScrollBar()
                    o_bar_d.setValue(min(outer_val, o_bar_d.maximum()))
            except RuntimeError:
                pass

        QTimer.singleShot(0, _deferred_restore)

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

            if self._snapshot is not None:
                self._sync_targets_from_snapshot(self._snapshot)

            self._refresh_snapshot_banner()
            self._refresh_target_table(preserve_scroll=False)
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
        self._refresh_target_table(preserve_scroll=True)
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
        self._refresh_target_table(preserve_scroll=True)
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
        self._refresh_target_table(preserve_scroll=True)
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _refresh_snapshot_banner(self) -> None:
        if self._snapshot is None:
            self.status_badge.setText('未导入快照')
            self.status_badge.set_tone('muted')
            self.inventory_strip.set_empty_hint(
                '尚未导入养成快照。请在浏览器官方养成页完成「采集快照数据」与「复制快照 JSON」，再点击右上角「从剪贴板导入」。'
            )
            return

        snap = self._snapshot
        parts: list[str] = ['已同步']
        if snap.role is not None:
            if snap.role.nickname:
                parts.append(snap.role.nickname)
            if snap.role.level > 0:
                parts.append(f'Lv.{snap.role.level}')
        if snap.exported_at:
            formatted_ts = format_sync_timestamp(snap.exported_at)
            if formatted_ts:
                parts.append(formatted_ts)
        self.status_badge.setText(' · '.join(parts))
        self.status_badge.set_tone('green')

        unlocked_avatars = [a for a in snap.avatars if a.unlocked]
        unlocked_cnt = len(unlocked_avatars)
        mapped_owned = sum(1 for a in unlocked_avatars if a.avatar_id in snap.avatar_materials)
        denny = snap.inventory_by_name.get('丁尼', snap.inventory_by_id.get(10, 0))
        agent_exp = snap.inventory_by_name.get('资深调查员记录', snap.inventory_by_id.get(300003, 0))
        wp_exp = snap.inventory_by_name.get('音擎能源模块', snap.inventory_by_id.get(301003, 0))
        cages = snap.inventory_by_name.get('「仓鼠笼」访问器', snap.inventory_by_id.get(100941, 0))

        map_tone = 'green' if (unlocked_cnt > 0 and mapped_owned >= unlocked_cnt) else 'amber'
        map_tip = (
            '已采集全部已拥有代理人的核心技高维数据与周本材料映射'
            if map_tone == 'green'
            else '部分已拥有代理人未采集核心材料映射，可在浏览器采集器中重新执行全量采集'
        )
        self.inventory_strip.set_items(
            [
                ('已拥有代理人', f'{unlocked_cnt} 位', '', f'快照共包含 {len(snap.avatars)} 位代理人'),
                ('核心映射', f'{mapped_owned}/{unlocked_cnt}', map_tone, map_tip),
                ('丁尼', f'{denny:,}', '', '背包当前持有丁尼'),
                ('资深调查员记录', f'{agent_exp:,}', '', '背包当前持有代理人高阶经验记录'),
                ('音擎能源模块', f'{wp_exp:,}', '', '背包当前持有音擎高阶经验模块'),
                ('仓鼠笼访问器', f'{cages:,}', '', '背包当前持有「仓鼠笼」访问器'),
            ]
        )

    def _refresh_plan_meta(self) -> None:
        wm = WRITE_MODE_LABELS.get(
            str(self.write_mode_combo.currentData() or PlanWriteMode.MANAGED_REPLACE.value),
            '仅更新本插件托管条目',
        )
        team_txt = self.team_combo.currentText() or '沿用游戏内当前配队'
        buff_num = int(self.buff_combo.currentData() or 1)
        dp_txt = '开启深度追猎' if self.deep_pursuit_cb.isChecked() else '恶名狩猎仅使用每周免费额度'

        summary = self._last_summary
        if summary is not None and (summary.charge_plan_entries or summary.notorious_hunt_entries):
            agg_rows = aggregate_plan_entries(summary)
            cp_raw = len(summary.charge_plan_entries)
            cp_stages = sum(1 for r in agg_rows if r.target_plan == 'charge_plan')
            nh_raw = len(summary.notorious_hunt_entries)
            prefix = f'将写入体力计划 {cp_raw} 条（{cp_stages} 个关卡）· 恶名狩猎 {nh_raw} 条 | '
        else:
            prefix = ''
        self.plan_meta_label.setText(f'{prefix}写入模式：{wm} · {team_txt} · 恶名狩猎第 {buff_num} BUFF · {dp_txt}')

    # ─── 快照导入与全量代理人同步 ─────────────────────────────

    def _on_import_from_clipboard(self) -> None:
        cb = QApplication.clipboard()
        raw = cb.text() if cb is not None else ''
        if not raw.strip():
            self._notify_warning('剪贴板为空，请先在浏览器采集器中完成「采集快照数据」并点击「复制快照 JSON」。')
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

    def _make_default_target(self, av, *, enabled: bool = False) -> CultivateTarget:
        return CultivateTarget(
            avatar_id=av.avatar_id,
            avatar_name=av.name,
            enabled=enabled,
            target_level=60,
            include_weapon=True,
            target_weapon_id=None,
            target_weapon_name='',
            target_weapon_level=60,
        )

    def _sync_targets_from_snapshot(self, snapshot: CultivateSnapshot) -> None:
        """将快照中全部代理人自动同步入目标清单，保留已有自定义目标与勾选状态。"""
        existing_map = {t.avatar_id: t for t in self._state.targets}
        is_initial = len(existing_map) == 0
        policy = self._current_weapon_policy()

        initial_enabled_ids: set[int] = set()
        if is_initial:
            if snapshot.selected_avatar_ids:
                initial_enabled_ids = set(snapshot.selected_avatar_ids)
            else:
                initial_enabled_ids = {
                    a.avatar_id
                    for a in snapshot.avatars
                    if a.unlocked
                    and is_agent_unmaxed(
                        a,
                        weapon_catalog=snapshot.weapon_catalog,
                        weapon_policy=policy,
                    )
                }

        def _will_be_enabled(av) -> bool:
            prev = existing_map.get(av.avatar_id)
            if prev is not None:
                return prev.enabled
            return bool(is_initial and av.unlocked and av.avatar_id in initial_enabled_ids)

        sorted_avatars = sorted(
            snapshot.avatars,
            key=lambda a: (
                0 if a.unlocked else 1,
                0 if _will_be_enabled(a) else 1,
                0 if a.rarity == 'S' else 1,
                -a.level,
                a.avatar_id,
            ),
        )

        synced: list[CultivateTarget] = []
        for av in sorted_avatars:
            prev = existing_map.get(av.avatar_id)
            if prev is not None:
                prev.avatar_name = av.name or prev.avatar_name
                synced.append(prev)
            else:
                init_enabled = bool(is_initial and av.unlocked and av.avatar_id in initial_enabled_ids)
                synced.append(self._make_default_target(av, enabled=init_enabled))

        self._state.targets = synced

    def import_snapshot(self, snapshot: CultivateSnapshot) -> None:
        """保存并激活导入的快照；自动同步全部代理人至培养目标清单并立即离线核算。"""
        idx = self.ctx.current_instance_idx
        store = self._get_store()
        self._snapshot = snapshot
        store.save_snapshot(idx, snapshot)

        if snapshot.role is not None:
            self._state.set_game_role(snapshot.role)
        self._state.last_sync_at = snapshot.exported_at

        if snapshot.weapon_policy in (m.value for m in WeaponPlanPolicy):
            self._loading_ui = True
            self._set_combo_by_data(self.weapon_policy_combo, snapshot.weapon_policy)
            self._set_combo_by_data(self.weapon_policy_quick_combo, snapshot.weapon_policy)
            self._loading_ui = False
            if self._config is not None:
                self._config.weapon_policy = snapshot.weapon_policy

        self._sync_targets_from_snapshot(snapshot)
        store.save(idx, self._state)

        self._refresh_snapshot_banner()
        self._refresh_target_table(preserve_scroll=False)
        self.recalculate_from_snapshot()
        unlocked_cnt = sum(1 for a in snapshot.avatars if a.unlocked)
        self._notify_success(
            f'快照导入完成：已加载 {unlocked_cnt} 位已拥有代理人（总计 {len(snapshot.avatars)} 位）与 {len(snapshot.inventory_by_name)} 项背包库存。'
        )

    # ─── 快捷勾选、视图筛选与目标配置 ─────────────────────────

    def _on_target_filter_clicked(self, key: str) -> None:
        self._target_filter_key = key
        for k, pill in self.target_filter_pills.items():
            pill.setChecked(k == key)
        self._refresh_target_table(preserve_scroll=False)

    def _on_plan_filter_clicked(self, key: str) -> None:
        self._plan_filter_key = key
        for k, pill in self.plan_filter_pills.items():
            pill.setChecked(k == key)
        self._render_plan_table()

    def _quick_select_targets(self, mode: str) -> None:
        """快捷勾选：只选 S 级 / 只选 A 级 / 仅选未满级 / 全选 / 取消全选。"""
        if self._snapshot is None or not self._state.targets:
            self._notify_warning('请先导入浏览器采集的快照 JSON。')
            return
        av_map = {a.avatar_id: a for a in self._snapshot.avatars}
        policy = self._current_weapon_policy()
        sel_set = set(self._snapshot.selected_avatar_ids)

        for target in self._state.targets:
            av = av_map.get(target.avatar_id)
            unlocked = bool(av and av.unlocked)
            if mode == 'S':
                target.enabled = unlocked and av is not None and av.rarity == 'S'
            elif mode == 'A':
                target.enabled = unlocked and av is not None and av.rarity == 'A'
            elif mode == 'unmaxed':
                target.enabled = bool(
                    av is not None
                    and unlocked
                    and is_agent_unmaxed(
                        av,
                        weapon_catalog=self._snapshot.weapon_catalog,
                        weapon_policy=policy,
                    )
                )
            elif mode == 'all':
                target.enabled = unlocked
            elif mode == 'none':
                target.enabled = False
            elif mode == 'snapshot_selected':
                target.enabled = unlocked and target.avatar_id in sel_set

        self._get_store().save(self.ctx.current_instance_idx, self._state)

        table_scroll, outer_scroll = self._capture_scroll_state()
        if self._target_filter_key == 'enabled':
            self._refresh_target_table(preserve_scroll=True)
        else:
            for tidx, handle in self._target_row_handles.items():
                if 0 <= tidx < len(self._state.targets):
                    enabled = self._state.targets[tidx].enabled
                    handle.checkbox.blockSignals(True)
                    handle.checkbox.setChecked(enabled)
                    handle.checkbox.blockSignals(False)
                    handle.apply_muted(not enabled)
            self._update_target_counters_and_pills()

        self.recalculate_from_snapshot()
        self._restore_scroll_state(table_scroll, outer_scroll)

    def _batch_import_avatars(self, mode: str) -> None:
        """兼容接口：同步快照全部代理人后按对应条件执行快捷勾选。"""
        if self._snapshot is None or not self._snapshot.avatars:
            self._notify_warning('请先导入浏览器采集的快照 JSON。')
            return
        self._sync_targets_from_snapshot(self._snapshot)
        self._quick_select_targets(mode)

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
            self._notify_warning('当前没有已勾选的代理人。')
            return
        self._get_store().save(self.ctx.current_instance_idx, self._state)
        self._refresh_target_table(preserve_scroll=True)
        self.recalculate_from_snapshot()
        self._notify_success(f'已将预设应用于 {affected} 位已勾选的代理人。')

    def _on_edit_target(self, target_idx: int) -> None:
        if target_idx < 0 or target_idx >= len(self._state.targets):
            return
        if self._snapshot is None:
            self._notify_warning('请先导入快照后再配置培养目标。')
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
            self._refresh_target_table(preserve_scroll=True)
            self.recalculate_from_snapshot()

    def _on_toggle_target_enabled(self, target_idx: int, checked: bool) -> None:
        if not (0 <= target_idx < len(self._state.targets)):
            return
        table_scroll, outer_scroll = self._capture_scroll_state()

        self._state.targets[target_idx].enabled = checked
        self._get_store().save(self.ctx.current_instance_idx, self._state)

        # 仅当当前筛选视图为「已勾选」且取消勾选时该行才会被隐藏，其余场景原地刷新绝不重建表格
        if self._target_filter_key == 'enabled' and not checked:
            self._refresh_target_table(preserve_scroll=True)
        else:
            handle = self._target_row_handles.get(target_idx)
            if handle is not None:
                handle.apply_muted(not checked)
            self._update_target_counters_and_pills()

        self.recalculate_from_snapshot()
        self._restore_scroll_state(table_scroll, outer_scroll)

    # ─── Tab 1 表格渲染与计数统计 ─────────────────────────────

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

    def _compute_target_stats(self) -> tuple[dict[str, int], int, int, int, int]:
        """计算各筛选视图人数以及已勾选/待培养/已达标统计。"""
        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus

        counts = {k: 0 for k, _ in TARGET_FILTER_DEFS}
        enabled_total = 0
        pending_enabled = 0
        fulfilled_enabled = 0
        owned_total = 0

        for target in self._state.targets:
            av = av_map.get(target.avatar_id)
            unlocked = bool(av and av.unlocked)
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
            if unlocked:
                owned_total += 1
                counts['owned'] += 1
                if av is not None and av.rarity == 'S':
                    counts['S'] += 1
                elif av is not None and av.rarity == 'A':
                    counts['A'] += 1
                if fulfilled:
                    counts['fulfilled'] += 1
                else:
                    counts['pending'] += 1
            else:
                counts['unowned'] += 1

            if target.enabled:
                counts['enabled'] += 1
                enabled_total += 1
                if fulfilled:
                    fulfilled_enabled += 1
                else:
                    pending_enabled += 1

        return counts, owned_total, enabled_total, pending_enabled, fulfilled_enabled

    def _update_target_counters_and_pills(self) -> None:
        counts, owned_total, enabled_total, pending_enabled, fulfilled_enabled = self._compute_target_stats()
        for key, base_label in TARGET_FILTER_DEFS:
            pill = self.target_filter_pills[key]
            cnt = counts.get(key, 0)
            pill.setText(f'{base_label} ({cnt})')
            if key == 'unowned':
                pill.setVisible(cnt > 0)

        denom = owned_total if owned_total > 0 else len(self._state.targets)
        self.kpi_targets.set_value(
            f'{enabled_total} / {denom} 位',
            f'待培养 {pending_enabled} · 已达标 {fulfilled_enabled}',
        )
        self.target_count_label.setText(f'已勾选 {enabled_total} / {denom} 位')
        if 'targets' in self.pivot.items:
            self.pivot.items['targets'].setText(f'培养目标 ({enabled_total}/{denom})')

    def _refresh_target_table(self, *, preserve_scroll: bool = True) -> None:
        table_scroll, outer_scroll = self._capture_scroll_state() if preserve_scroll else (0, 0)

        # 避免销毁单元格内嵌控件时焦点跳回顶部引发外层滚动区跳动
        fw = QApplication.focusWidget()
        if fw is not None and self.target_table.isAncestorOf(fw):
            fw.clearFocus()

        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        mapped_ids = set(self._snapshot.avatar_materials.keys()) if self._snapshot else set()
        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus
        pal = get_palette()

        kw = self.target_search_edit.text().strip().lower()
        filt = self._target_filter_key

        visible_rows: list[tuple[int, CultivateTarget, Any, bool, Any]] = []
        for real_idx, target in enumerate(self._state.targets):
            av = av_map.get(target.avatar_id)
            unlocked = bool(av and av.unlocked)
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
            resolved_wp = (
                resolve_effective_weapon(av, target, weapon_catalog=weapon_catalog, weapon_policy=policy)
                if av is not None
                else None
            )

            if filt == 'owned' and not unlocked:
                continue
            if filt == 'S' and not (unlocked and av is not None and av.rarity == 'S'):
                continue
            if filt == 'A' and not (unlocked and av is not None and av.rarity == 'A'):
                continue
            if filt == 'pending' and not (unlocked and not fulfilled):
                continue
            if filt == 'enabled' and not target.enabled:
                continue
            if filt == 'fulfilled' and not (unlocked and fulfilled):
                continue
            if filt == 'unowned' and unlocked:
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

        self._update_target_counters_and_pills()

        self._target_row_handles.clear()
        self.target_table.setUpdatesEnabled(False)
        try:
            self.target_table.clearContents()
            self.target_table.setRowCount(0)
            self.target_table.setRowCount(len(visible_rows))

            for r, (real_idx, target, av, fulfilled, resolved_wp) in enumerate(visible_rows):
                muted = not target.enabled
                self.target_table.setRowHeight(r, 46)

                # Col 0: 启用勾选框（NoFocus 彻底杜绝滚动跳顶）
                cb_wrap = QWidget()
                cb_wrap.setStyleSheet('background: transparent; border: none;')
                cb = CheckBox(cb_wrap)
                cb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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

                # Col 1: 代理人徽章单元格
                rarity = av.rarity if av and av.rarity else '?'
                name = target.avatar_name or (av.name if av else str(target.avatar_id))
                if av and av.unlocked:
                    sub_tag = f'{av.rank}影'
                elif av:
                    sub_tag = '预告' if av.is_teaser else '未拥有'
                else:
                    sub_tag = ''
                if self._snapshot and target.avatar_id in self._snapshot.avatar_materials:
                    bm = self._snapshot.avatar_materials[target.avatar_id]
                    boss_tip = f'核心材料：{bm.expert_name or "未知"} / {bm.weekly_name or "未知"}'
                else:
                    boss_tip = '当前快照未采集该代理人的核心材料映射'
                agent_cell = AgentNameCell(
                    rarity=rarity,
                    name=name,
                    sub_tag=sub_tag,
                    fulfilled=fulfilled,
                    muted=muted,
                    tooltip=boss_tip,
                )
                self.target_table.setCellWidget(r, 1, agent_cell)

                # Col 2: 等级 / 突破状态
                if av and av.unlocked:
                    cap = avatar_level_cap(av.promotes)
                    if av.level >= target.target_level:
                        lv_txt, lv_badge, lv_btone, lv_ttone = f'Lv.{av.level}', '已达标', 'green', 'green'
                    elif av.level == cap and cap < target.target_level:
                        lv_txt, lv_badge, lv_btone, lv_ttone = (
                            f'Lv.{av.level}/{cap} → {target.target_level}',
                            '待突破',
                            'amber',
                            'amber',
                        )
                    else:
                        lv_txt, lv_badge, lv_btone, lv_ttone = (
                            f'Lv.{av.level}/{cap} → {target.target_level}',
                            '',
                            '',
                            '',
                        )
                else:
                    lv_txt, lv_badge, lv_btone, lv_ttone = f'Lv.1 → {target.target_level}', '', '', 'blue'
                level_cell = LevelProgressCell(
                    text=lv_txt,
                    badge_text=lv_badge,
                    badge_tone=lv_btone,
                    text_tone=lv_ttone,
                    muted=muted,
                )
                self.target_table.setCellWidget(r, 2, level_cell)

                # Col 3: 核心技
                core_tgt_num = int(target.target_skills.get(SkillType.CORE.value, 7))
                core_cur_num = av.skills.get(SkillType.CORE.value, 1) if av and av.unlocked else 1
                core_cur = CORE_SKILL_LABELS.get(core_cur_num, '0')
                core_tgt = CORE_SKILL_LABELS.get(core_tgt_num, 'F')
                missing_boss_map = (core_tgt_num > core_cur_num) and (target.avatar_id not in mapped_ids)
                if core_cur_num >= core_tgt_num:
                    core_txt, core_tone, core_tip = f'{core_cur} (已达标)', 'green', '核心技已达到目标等级'
                elif missing_boss_map:
                    core_txt = f'{core_cur} → {core_tgt} (未映射)'
                    core_tone = 'amber'
                    core_tip = '该代理人需升级核心技，但快照未包含其核心材料映射；请在浏览器采集器中重新执行全量采集。'
                else:
                    core_txt, core_tone, core_tip = f'{core_cur} → {core_tgt}', '', boss_tip
                core_color = (
                    QColor(pal.text_disabled)
                    if muted
                    else QColor(pal.tones[core_tone].text if core_tone else pal.text_primary)
                )
                core_item = self._make_item(
                    core_txt,
                    align=Qt.AlignmentFlag.AlignCenter,
                    color=core_color,
                    tooltip=core_tip,
                )
                self.target_table.setItem(r, 3, core_item)

                # Col 4: 5 项普通技 (现 → 目标)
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
                    sk_txt, sk_tone = f'{cur_str} (已达标)', 'green'
                else:
                    tgt_str = str(tgt_list[0]) if len(set(tgt_list)) == 1 else '/'.join(str(x) for x in tgt_list)
                    sk_txt, sk_tone = f'{cur_str} → {tgt_str}', ''
                sk_tip = f'普攻/闪避/支援/特殊/连携：当前基础 {cur_str} → 目标 {"/".join(str(x) for x in tgt_list)}'
                sk_color = (
                    QColor(pal.text_disabled)
                    if muted
                    else QColor(pal.tones[sk_tone].text if sk_tone else pal.text_primary)
                )
                skill_item = self._make_item(sk_txt, color=sk_color, tooltip=sk_tip)
                self.target_table.setItem(r, 4, skill_item)

                # Col 5: 音擎核算彩色徽章
                wp_badge_txt, wp_badge_tone, wp_detail, wp_detail_tone, wp_tip = self._describe_weapon_cell(
                    resolved_wp, target
                )
                weapon_cell = WeaponStatusCell(
                    badge_text=wp_badge_txt,
                    badge_tone=wp_badge_tone,
                    detail_text=wp_detail,
                    detail_tone=wp_detail_tone,
                    muted=muted,
                    tooltip=wp_tip,
                )
                self.target_table.setCellWidget(r, 5, weapon_cell)

                # Col 6: 单个清晰的「配置目标」按钮
                ops = QWidget()
                ops.setStyleSheet('background: transparent; border: none;')
                ops_lay = QHBoxLayout(ops)
                ops_lay.setContentsMargins(6, 4, 6, 4)
                ops_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
                edit_btn = PushButton('配置目标', ops)
                edit_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                edit_btn.setFixedWidth(82)
                edit_btn.clicked.connect(lambda _c=False, tidx=real_idx: self._on_edit_target(tidx))
                ops_lay.addWidget(edit_btn)
                self.target_table.setCellWidget(r, 6, ops)

                self._target_row_handles[real_idx] = _TargetRowHandle(
                    visual_row=r,
                    checkbox=cb,
                    agent_cell=agent_cell,
                    level_cell=level_cell,
                    core_item=core_item,
                    core_tone=core_tone,
                    skill_item=skill_item,
                    skill_tone=sk_tone,
                    weapon_cell=weapon_cell,
                )
        finally:
            self.target_table.setUpdatesEnabled(True)

        if preserve_scroll:
            self._restore_scroll_state(table_scroll, outer_scroll)

    @staticmethod
    def _describe_weapon_cell(resolved_wp: Any, target: CultivateTarget) -> tuple[str, str, str, str, str]:
        if resolved_wp is None:
            return '待导入', 'muted', '', 'muted', '导入快照后显示音擎核算状态'
        if resolved_wp.weapon_id is None:
            if resolved_wp.source == 'missing_signature':
                tip = (
                    f'专属音擎「{resolved_wp.signature_name}」未持有，当前策略自动跳过音擎材料。'
                    if resolved_wp.signature_name
                    else '未持有专属音擎，当前策略自动跳过音擎材料。'
                )
                return '未持有专武', 'muted', resolved_wp.signature_name, 'muted', tip
            return resolved_wp.status_label, 'muted', '', 'muted', resolved_wp.status_label

        wcap = weapon_level_cap(resolved_wp.current_promotes)
        source_tone_map = {
            'signature_equipped': 'blue',
            'signature_unequipped': 'cyan',
            'equipped_non_sig': 'amber',
            'manual': 'purple',
        }
        badge_tone = source_tone_map.get(resolved_wp.source, 'muted')
        if resolved_wp.current_level >= target.target_weapon_level:
            detail = f'{resolved_wp.name} · Lv.{resolved_wp.current_level}'
            detail_tone = 'green'
        else:
            detail = f'{resolved_wp.name} · Lv.{resolved_wp.current_level}/{wcap} → {target.target_weapon_level}'
            detail_tone = ''
        tip = (
            f'{resolved_wp.name}（{resolved_wp.rarity} 级）· 状态：{resolved_wp.status_label} · '
            f'当前 Lv.{resolved_wp.current_level}/{wcap} → 目标 Lv.{target.target_weapon_level}'
        )
        return resolved_wp.status_label, badge_tone, detail, detail_tone, tip

    # ─── 离线核算与 Tab 2 / Tab 3 渲染 ────────────────────────

    def recalculate_from_snapshot(self) -> None:
        """基于本地快照与培养目标离线核算并刷新全部视图。"""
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
        agg_rows = aggregate_plan_entries(summary)
        cp_stages = sum(1 for r in agg_rows if r.target_plan == 'charge_plan')
        daily = self._config.daily_stamina if self._config else 240

        # 刷新顶部 KPI 指标卡
        self.kpi_stamina.set_value(
            f'{summary.total_stamina:,}',
            f'按 {daily}/天 · 约 {summary.estimated_days} 天' if summary.total_stamina > 0 else '当前无需额外电量',
        )
        sim_cnt = sum(1 for e in cp_entries if e.category_name == '实战模拟室')
        exp_cnt = sum(1 for e in cp_entries if e.category_name == '专业挑战室')
        dp_cnt = sum(1 for e in cp_entries if e.category_name == '恶名狩猎')
        self.kpi_charge.set_value(
            f'{cp_cnt} 条',
            f'{cp_stages} 个关卡 · 模拟 {sim_cnt} / 挑战 {exp_cnt} / 追猎 {dp_cnt}',
        )
        nh_runs = sum(e.plan_times for e in nh_entries)
        self.kpi_hunt.set_value(
            f'{nh_cnt} 条',
            f'每周免费额度共 {nh_runs} 场' if nh_cnt else '暂无周本缺口',
        )

        # 刷新分段导航徽标
        if 'plans' in self.pivot.items:
            self.pivot.items['plans'].setText(f'刷本计划 ({len(agg_rows)})')
        lack_cnt = sum(1 for m in summary.material_lines if m.lack > 0)
        if 'materials' in self.pivot.items:
            self.pivot.items['materials'].setText(f'材料缺口 ({lack_cnt})')

        can_write = (cp_cnt + nh_cnt) > 0
        self.write_plan_btn.setEnabled(can_write)
        self.plan_write_mirror_btn.setEnabled(can_write)

        # 刷新核算提示横幅
        notice_lines: list[str] = []
        if summary.special_materials:
            sp_txt = '、'.join(f'{m.name} ×{m.lack}' for m in summary.special_materials)
            notice_lines.append(f'非副本特殊材料缺口：{sp_txt}（需通过活动、商店或丽都城募获取）')
        if summary.unmapped_materials:
            un_txt = '、'.join(f'{m.name} ×{m.lack}' for m in summary.unmapped_materials)
            notice_lines.append(
                f'暂未映射副本的新版本材料：{un_txt}（当前 OneDragon 副本库尚未收录，已自动跳过写入；可在 custom_material_map.json 补充）'
            )
        filtered_warns = [
            w
            for w in summary.warnings
            if not (summary.unmapped_materials and w.startswith('未映射材料：'))
        ]
        if filtered_warns:
            shown_warns = filtered_warns[:3]
            if len(filtered_warns) > 3:
                shown_warns.append(f'另有 {len(filtered_warns) - 3} 条提示，请检查未采集核心映射的代理人。')
            notice_lines.extend(shown_warns)

        self.notice_banner.set_lines(notice_lines)

        self._render_plan_table()
        self._refresh_plan_meta()
        self._render_material_table()

    def _render_plan_table(self) -> None:
        summary = self._last_summary or PlanCalculationSummary()
        all_agg = aggregate_plan_entries(summary)
        pal = get_palette()

        counts = {
            'all': len(all_agg),
            'charge_plan': sum(1 for r in all_agg if r.target_plan == 'charge_plan'),
            'notorious_hunt': sum(1 for r in all_agg if r.target_plan == 'notorious_hunt'),
        }
        for key, base_label in PLAN_FILTER_DEFS:
            self.plan_filter_pills[key].setText(f'{base_label} ({counts[key]})')

        visible = [
            row
            for row in all_agg
            if self._plan_filter_key == 'all' or row.target_plan == self._plan_filter_key
        ]

        self.plan_table.setUpdatesEnabled(False)
        try:
            self.plan_table.clearContents()
            self.plan_table.setRowCount(0)
            self.plan_table.setRowCount(len(visible))

            right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            for r, row in enumerate(visible):
                # Col 0: 目标计划彩色徽章
                if row.is_deep_pursuit:
                    plan_lbl, plan_tone = '深度追猎', 'amber'
                elif row.target_plan == 'charge_plan':
                    plan_lbl, plan_tone = '体力计划', 'blue'
                else:
                    plan_lbl, plan_tone = '恶名狩猎', 'green'
                self.plan_table.setCellWidget(r, 0, CenteredBadgeCell(plan_lbl, plan_tone))

                # Col 1: 副本关卡双行排版
                if row.category_name == '实战模拟室':
                    primary = row.mission_name or row.mission_type_name
                    secondary = f'{row.category_name} · {row.mission_type_name}'
                elif row.category_name == '专业挑战室':
                    primary = row.mission_type_name
                    secondary = '专业挑战室'
                elif row.is_deep_pursuit:
                    primary = row.mission_type_name
                    secondary = '恶名狩猎 · 深度追猎'
                else:
                    primary = row.mission_type_name
                    secondary = '恶名狩猎 · 每周免费'
                self.plan_table.setCellWidget(r, 1, DungeonNameCell(primary, secondary))

                # Col 2: 刷取排期
                is_sim = row.category_name == '实战模拟室'
                if is_sim:
                    sub_txt = f'共 {row.total_cards} 卡 · {row.total_runs} 场'
                elif row.total_stamina == 0:
                    sub_txt = '每周免费额度'
                else:
                    sub_txt = f'{row.stamina_per_run} 电量/场'
                self.plan_table.setCellWidget(
                    r,
                    2,
                    SplitScheduleCell(row.splits, sub_txt, is_combat_sim=is_sim),
                )

                # Col 3: 预计电量
                if row.total_stamina > 0:
                    stamina_item = self._make_item(
                        f'{row.total_stamina:,}',
                        align=right_align,
                        color=QColor(pal.text_primary),
                        bold=True,
                    )
                else:
                    stamina_item = self._make_item(
                        '免费',
                        align=right_align,
                        color=QColor(pal.tones['green'].text),
                        bold=True,
                    )
                self.plan_table.setItem(r, 3, stamina_item)

                # Col 4: 结构化缺口材料与数量徽章组
                shortfall_cell = ShortfallCellWidget(
                    items=row.shortfall_items,
                    category_name=row.category_name,
                    fallback_text=row.fallback_summary,
                )
                self.plan_table.setCellWidget(r, 4, shortfall_cell)
                self.plan_table.setRowHeight(r, shortfall_cell.recommended_row_height())
        finally:
            self.plan_table.setUpdatesEnabled(True)

    def _render_material_table(self) -> None:
        lines: list[MaterialShortfall] = self._last_summary.material_lines if self._last_summary else []
        only_lack = self.only_lack_cb.isChecked()
        cat_group = str(self.mat_category_combo.currentData() or 'all')
        allowed_cats = CATEGORY_FILTER_GROUPS.get(cat_group)
        kw = self.mat_search_edit.text().strip().lower()
        pal = get_palette()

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

        self.material_table.setUpdatesEnabled(False)
        try:
            self.material_table.clearContents()
            self.material_table.setRowCount(0)
            self.material_table.setRowCount(len(filtered))
            right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            for r, line in enumerate(filtered):
                self.material_table.setRowHeight(r, 40)
                cat_label = CATEGORY_DISPLAY_NAMES.get(line.category, line.category)
                cat_tone = CATEGORY_BADGE_TONES.get(line.category, 'muted')
                self.material_table.setCellWidget(r, 0, CenteredBadgeCell(cat_label, cat_tone))
                self.material_table.setCellWidget(
                    r,
                    1,
                    MaterialNameCell(line.name, line.tier, line.category, line.lack > 0),
                )
                self.material_table.setItem(
                    r,
                    2,
                    self._make_item(f'{line.owned:,}', align=right_align, color=QColor(pal.text_secondary)),
                )
                self.material_table.setItem(
                    r,
                    3,
                    self._make_item(f'{line.need:,}', align=right_align, color=QColor(pal.text_primary), bold=line.lack > 0),
                )
                synth_txt = f'+{line.synthesized:,}' if line.synthesized > 0 else '-'
                synth_color = QColor(pal.tones['blue'].text) if line.synthesized > 0 else QColor(pal.text_muted)
                self.material_table.setItem(
                    r,
                    4,
                    self._make_item(synth_txt, align=right_align, color=synth_color, bold=line.synthesized > 0),
                )
                if line.lack > 0:
                    badge_cell = CenteredBadgeCell(f'缺 {line.lack:,}', 'red')
                else:
                    badge_cell = CenteredBadgeCell('充足', 'green')
                self.material_table.setCellWidget(r, 5, badge_cell)
        finally:
            self.material_table.setUpdatesEnabled(True)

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

    # ─── 通知辅助（统一右下角弹出，避免遮挡顶部操作栏）──────────

    def _notify_success(self, content: str) -> None:
        InfoBar.success(
            '养成材料规划',
            content,
            duration=4500,
            position=InfoBarPosition.BOTTOM_RIGHT,
            parent=self.window(),
        )

    def _notify_warning(self, content: str) -> None:
        InfoBar.warning(
            '养成材料规划',
            content,
            duration=5500,
            position=InfoBarPosition.BOTTOM_RIGHT,
            parent=self.window(),
        )

    def _notify_error(self, content: str) -> None:
        InfoBar.error(
            '养成材料规划',
            content,
            duration=6500,
            position=InfoBarPosition.BOTTOM_RIGHT,
            parent=self.window(),
        )
