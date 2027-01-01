"""养成材料规划主设置页（`AppSettingProvider(SettingType.INTERFACE)`）。

交互流程（纯离线、零端口监听、零 Cookie 存储）：
1. 在浏览器官方养成指南页通过采集器完成「采集快照数据」与「复制快照 JSON」；
2. 点击本页「从剪贴板导入」或「导入文件 / 粘贴」加载快照；
3. 在「培养目标」页按需勾选代理人、切换音擎策略或配置个体培养目标，离线自动重算；
4. 点击「写入计划」同步至 OneDragon「体力计划」与「恶名狩猎」。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon_qt.services.app_setting.app_setting_provider import GroupIdMixin
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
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
    MessageBox,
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

try:
    from one_dragon_qt.widgets.draggable_list import DraggableList, DraggableListItem
except ImportError:  # pragma: no cover
    DraggableList = None  # type: ignore[assignment,misc]
    DraggableListItem = None  # type: ignore[assignment,misc]

from .. import const
from ..bridge.plan_progress import (
    PlanProgressReport,
    build_plan_progress,
    compute_plan_fingerprint,
)
from ..bridge.plan_sync import PlanSyncOptions, apply_plan_summary
from ..bridge.state_store import InstancePlannerState, PlannerStateStore
from ..config import CultivatePlannerConfig
from ..core.game_catalog import GameCatalog
from ..core.material_map import MaterialDungeonRegistry
from ..core.models import (
    COMBAT_SIM_STAMINA_PER_CARD,
    CORE_SKILL_LABELS,
    NORMAL_SKILL_TYPES,
    PHASE_BY_ORDER,
    PHASE_LABELS,
    AgentPlanStage,
    CardSplitStrategy,
    CommonResourcePriority,
    CultivateTarget,
    DeepPursuitScope,
    DefaultTargetPreset,
    DropRateMode,
    DungeonFarmEntry,
    MaterialShortfall,
    PhaseDennyPriority,
    PhaseOrder,
    PlanCalculationSummary,
    PlannerOptions,
    PlanScheduleMode,
    PlanWriteMode,
    ShortfallBadgeItem,
    SkillType,
    SynthesisMode,
    WeaponPlanPolicy,
    resolve_max_cards_per_run,
)
from ..core.offline_cost import (
    avatar_level_cap,
    format_recommended_skills_summary,
    get_agent_base_skills,
    is_agent_unmaxed,
    is_target_fulfilled,
    resolve_effective_weapon,
    resolve_recommended_target_skills,
    weapon_level_cap,
)
from ..core.snapshot import CultivateSnapshot, SnapshotParseError, plan_from_snapshot
from .snapshot_import_dialog import SnapshotImportDialog
from .styles import (
    AgentNameCell,
    CenteredBadgeCell,
    DungeonNameCell,
    ElidedBadgeLabel,
    InventoryStrip,
    KpiCard,
    LevelProgressCell,
    MaterialNameCell,
    NoticeBanner,
    PhaseOrderEditor,
    PlanPhaseStrip,
    PlanProgressCell,
    PlanProgressStrip,
    PlanStageHeaderWidget,
    PriorityAgentCard,
    PrioritySummaryStrip,
    ShortfallCellWidget,
    SplitScheduleCell,
    WeaponStatusCell,
    apply_divider_style,
    get_palette,
    make_hdivider,
    make_vdivider,
)
from .target_edit_dialog import TargetEditDialog
from .userscript_guide_dialog import UserscriptGuideDialog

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

DEFAULT_TARGET_PRESET_OPTIONS: tuple[tuple[str, str], ...] = (
    ('固定模板（60级 / 核心F / 技能11）', DefaultTargetPreset.FIXED_11.value),
    ('优先官网推荐方案（无数据时回退固定模板）', DefaultTargetPreset.OFFICIAL_RECOMMENDED.value),
)

SCHEDULE_MODE_OPTIONS: tuple[tuple[str, str], ...] = (
    ('合并总算（按副本优先级）', PlanScheduleMode.AGGREGATE.value),
    ('按代理人顺位（逐位完成）', PlanScheduleMode.SEQUENTIAL_AGENT.value),
    ('按养成阶段（阶段与角色顺序可调）', PlanScheduleMode.PHASE.value),
)

SCHEDULE_MODE_LABELS: dict[str, str] = {
    PlanScheduleMode.AGGREGATE.value: '合并总算',
    PlanScheduleMode.SEQUENTIAL_AGENT.value: '按代理人顺位',
    PlanScheduleMode.PHASE.value: '按养成阶段',
}

# 支持“分段展示”的排程模式（按代理人顺位 / 按养成阶段）；与是否允许拖拽角色顺位是两件事
STAGED_SCHEDULE_MODES: tuple[PlanScheduleMode, ...] = (
    PlanScheduleMode.SEQUENTIAL_AGENT,
    PlanScheduleMode.PHASE,
)

PHASE_ORDER_ITEMS: tuple[tuple[str, str], ...] = tuple(
    (phase_key, PHASE_LABELS[phase_key])
    for phase_key in PHASE_BY_ORDER[PhaseOrder.AVATAR_SKILL_WEAPON]
)

_PHASE_ORDER_BY_KEYS: dict[tuple[str, ...], PhaseOrder] = {
    tuple(phase_keys): order for order, phase_keys in PHASE_BY_ORDER.items()
}

PHASE_ORDER_LABELS: dict[str, str] = {
    PhaseOrder.AVATAR_SKILL_WEAPON.value: '等级→技能核心→音擎',
    PhaseOrder.AVATAR_WEAPON_SKILL.value: '等级→音擎→技能核心',
    PhaseOrder.SKILL_AVATAR_WEAPON.value: '技能核心→等级→音擎',
    PhaseOrder.SKILL_WEAPON_AVATAR.value: '技能核心→音擎→等级',
    PhaseOrder.WEAPON_AVATAR_SKILL.value: '音擎→等级→技能核心',
    PhaseOrder.WEAPON_SKILL_AVATAR.value: '音擎→技能核心→等级',
}

PHASE_DENNY_OPTIONS: tuple[tuple[str, str], ...] = (
    ('跟随阶段（推荐）', PhaseDennyPriority.FOLLOW_PHASE.value),
    ('仅丁尼全局沉底', PhaseDennyPriority.DENNY_GLOBAL_LAST.value),
)

PHASE_DENNY_LABELS: dict[str, str] = {
    PhaseDennyPriority.FOLLOW_PHASE.value: '丁尼跟随阶段',
    PhaseDennyPriority.DENNY_GLOBAL_LAST.value: '仅丁尼全局沉底',
}

PHASE_ORDER_GLYPHS: tuple[str, ...] = ('①', '②', '③', '④', '⑤')

COMMON_PRIORITY_OPTIONS: tuple[tuple[str, str], ...] = (
    ('仅丁尼全局沉底（推荐）', CommonResourcePriority.DENNY_GLOBAL_LAST.value),
    ('丁尼与经验全局沉底', CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST.value),
    ('跟随代理人（角色内沉底）', CommonResourcePriority.FOLLOW_AGENT.value),
)

COMMON_PRIORITY_LABELS: dict[str, str] = {
    CommonResourcePriority.DENNY_GLOBAL_LAST.value: '仅丁尼全局沉底',
    CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST.value: '丁尼与经验全局沉底',
    CommonResourcePriority.FOLLOW_AGENT.value: '跟随代理人',
}

DEEP_PURSUIT_OPTIONS_SEQUENTIAL: tuple[tuple[str, str], ...] = (
    ('关闭（仅使用每周免费额度）', DeepPursuitScope.DISABLED.value),
    ('仅首位待培养代理人', DeepPursuitScope.FIRST_AGENT.value),
    ('全部已勾选代理人', DeepPursuitScope.ALL_AGENTS.value),
)

DEEP_PURSUIT_OPTIONS_AGGREGATE: tuple[tuple[str, str], ...] = (
    ('关闭（仅使用每周免费额度）', DeepPursuitScope.DISABLED.value),
    ('全部已勾选代理人', DeepPursuitScope.ALL_AGENTS.value),
)

DEEP_PURSUIT_LABELS: dict[str, str] = {
    DeepPursuitScope.DISABLED.value: '恶名狩猎仅使用每周免费额度',
    DeepPursuitScope.FIRST_AGENT.value: '深度追猎：仅首位待培养代理人',
    DeepPursuitScope.ALL_AGENTS.value: '深度追猎：全部已勾选代理人',
}

CARD_SPLIT_STRATEGY_OPTIONS: tuple[tuple[str, str], ...] = (
    ('自动匹配每日电量（推荐）', CardSplitStrategy.AUTO_DAILY.value),
    ('固定 4 卡（80 电量/场 · 整除 240/320）', CardSplitStrategy.FIXED_4.value),
    ('固定 3 卡（60 电量/场 · 整除 240/300）', CardSplitStrategy.FIXED_3.value),
    ('固定 2 卡（40 电量/场 · 对齐专业挑战）', CardSplitStrategy.FIXED_2.value),
    ('固定 1 卡（20 电量/场 · 零余留）', CardSplitStrategy.FIXED_1.value),
    ('固定 5 卡（100 电量/场 · 场次最少）', CardSplitStrategy.FIXED_5.value),
)

CARD_SPLIT_QUICK_OPTIONS: tuple[tuple[str, str], ...] = (
    ('自动匹配每日电量', CardSplitStrategy.AUTO_DAILY.value),
    ('固定 4 卡 (80 电量)', CardSplitStrategy.FIXED_4.value),
    ('固定 3 卡 (60 电量)', CardSplitStrategy.FIXED_3.value),
    ('固定 2 卡 (40 电量)', CardSplitStrategy.FIXED_2.value),
    ('固定 1 卡 (20 电量)', CardSplitStrategy.FIXED_1.value),
    ('固定 5 卡 (100 电量)', CardSplitStrategy.FIXED_5.value),
)

CHARGE_PLAN_SOFT_LIMIT = 30
DEFERRED_STAGE_KEY = 'deferred_common'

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


def _format_denny_short(amount: int) -> str:
    """将丁尼数额格式化为简洁中文展示（如 `45 万`、`128.5 万`、`8,500`）。"""
    if amount >= 10_000:
        wan = amount / 10_000
        if amount % 10_000 == 0:
            return f'{int(wan)} 万'
        return f'{wan:.1f} 万'
    return f'{amount:,}'


def _format_exp_short(amount: int) -> str:
    """将经验缺口折算为高阶记录份数展示。"""
    records = max(1, math.ceil(amount / 3000))
    return f'{records:,} 份高阶记录'


if DraggableListItem is not None:

    class _PriorityDraggableItem(DraggableListItem):
        """顺位工作台可拖拽条目包装器（显式固定 56px 项高，杜绝外层滚动区把卡片压扁）。"""

        def __init__(self, avatar_id: int, index: int, card: PriorityAgentCard, parent=None) -> None:
            super().__init__(
                data=avatar_id,
                index=index,
                content_widget=card,
                parent=parent,
                enable_opacity_effect=False,
            )
            self.card = card
            self.setFixedHeight(56)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            lay = self.layout()
            if lay is not None:
                lay.setContentsMargins(0, 3, 0, 3)


@dataclass
class _AggregatedDungeon:
    """将同一阶段内同一副本关卡的多条拆卡条目聚合为单行展示模型（不影响实际拆卡写入）。"""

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
    stage_order: int = 0
    stage_key: str = ''
    stage_label: str = ''
    avatar_id: int | None = None
    avatar_name: str = ''
    entry_refs: list[tuple[str, int]] = field(default_factory=list)

    @property
    def is_deep_pursuit(self) -> bool:
        return self.target_plan == 'charge_plan' and self.category_name == '恶名狩猎'


@dataclass
class _TargetRowHandle:
    """Tab 1 单行控件句柄，支持勾选/取消勾选时原地刷新样式与顺位徽章而不重建表格。"""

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
    """按阶段与副本关卡聚合刷取计划条目（同角色段拆卡聚合，跨角色与全局沉底段绝不误合并）。"""
    grouped: dict[tuple[str, str, str, str, str], _AggregatedDungeon] = {}
    order: list[tuple[str, str, str, str, str]] = []

    tagged: list[tuple[int, int, int, DungeonFarmEntry]] = [
        *((entry.stage_order, 0, idx, entry) for idx, entry in enumerate(summary.charge_plan_entries)),
        *((entry.stage_order, 1, idx, entry) for idx, entry in enumerate(summary.notorious_hunt_entries)),
    ]
    if summary.schedule_mode in STAGED_SCHEDULE_MODES:
        tagged.sort(key=lambda item: (item[0], item[1], item[2]))

    for _, _, idx, entry in tagged:
        key = (
            entry.stage_key,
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
                stage_order=entry.stage_order,
                stage_key=entry.stage_key,
                stage_label=entry.stage_label,
                avatar_id=entry.avatar_id,
                avatar_name=entry.avatar_name,
            )
            order.append(key)
        agg = grouped[key]
        agg.entry_refs.append((entry.target_plan, idx))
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
        self._catalog: GameCatalog = GameCatalog.load_builtin()
        self._state: InstancePlannerState = InstancePlannerState()
        self._snapshot: CultivateSnapshot | None = None
        self._last_summary: PlanCalculationSummary | None = None
        self._loading_ui: bool = False
        self._target_filter_key: str = 'owned'
        self._last_non_priority_filter: str = 'owned'
        self._plan_filter_key: str = 'all'
        self._target_row_handles: dict[int, _TargetRowHandle] = {}
        self._priority_cards: list[PriorityAgentCard] = []
        self._priority_visible_ids: list[int] = []
        self._dividers: list[QFrame] = []
        self._theme_connected: bool = False
        self._daily_reset_warning_active: bool = False
        self._loaded_instance_idx: int | None = None
        self._loaded_snapshot_stamp: tuple[int, int] | None = None
        self._loaded_state_stamp: tuple[int, int, str] | None = None
        self._snapshot_load_error: str = ''
        self._progress_report: PlanProgressReport = PlanProgressReport()
        self._progress_signature: tuple = ()
        self._progress_loop_hint: str = ''
        self._last_agg_rows: list[_AggregatedDungeon] = []
        self._last_plan_fingerprint: str = ''

    # ─── 顶层布局构建 ─────────────────────────────────────────

    def get_content_widget(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(8)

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
        self.pivot.currentItemChanged.connect(self._on_pivot_item_changed)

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
        v.setContentsMargins(14, 11, 14, 11)
        v.setSpacing(8)

        # 第 1 行：主标题 + 账号状态徽章 + 右侧 3 个操作按钮
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        title_lbl = SubtitleLabel('养成材料规划', card)
        top_row.addWidget(title_lbl)

        self.status_badge = ElidedBadgeLabel('未导入快照', tone='muted', parent=card)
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

        # 第 2 行：独立关键库存信息条 + 右侧官方养成页与脚本配置下拉入口
        self.inventory_strip = InventoryStrip(card)
        self.official_guide_btn = DropDownPushButton(FluentIcon.GLOBE, '养成页与脚本', self.inventory_strip)
        self.official_guide_btn.setFixedHeight(28)
        self.official_guide_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.official_guide_btn.setToolTip('打开绝区零官方养成指南页（国服 / 国际服）或配置浏览器采集脚本')
        guide_menu = RoundMenu(parent=self.official_guide_btn)
        self.official_cn_action = Action(
            FluentIcon.LINK,
            '打开国服养成页（米游社）',
            triggered=lambda _c=False: QDesktopServices.openUrl(QUrl(const.OFFICIAL_GUIDE_CN_URL)),
        )
        self.official_cn_action.setData(const.OFFICIAL_GUIDE_CN_URL)
        self.official_global_action = Action(
            FluentIcon.LINK,
            '打开国际服养成页（HoYoLAB）',
            triggered=lambda _c=False: QDesktopServices.openUrl(QUrl(const.OFFICIAL_GUIDE_GLOBAL_URL)),
        )
        self.official_global_action.setData(const.OFFICIAL_GUIDE_GLOBAL_URL)
        self.install_userscript_action = Action(
            FluentIcon.DOWNLOAD,
            '安装 / 配置采集脚本...',
            triggered=lambda _c=False: self._on_open_userscript_guide(),
        )
        guide_menu.addAction(self.official_cn_action)
        guide_menu.addAction(self.official_global_action)
        guide_menu.addSeparator()
        guide_menu.addAction(self.install_userscript_action)
        self.official_guide_btn.setMenu(guide_menu)
        self.inventory_strip.set_trailing_widget(self.official_guide_btn)
        self.inventory_strip.set_empty_hint(
            '尚未导入养成快照。首次使用请点击右侧「养成页与脚本 → 安装 / 配置采集脚本」完成配置，采集复制后点击「从剪贴板导入」。'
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
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)

        # 工具栏第 1 行：排程策略 + 音擎策略 + 目标预设
        strategy_row = QHBoxLayout()
        strategy_row.setSpacing(6)

        strategy_row.addWidget(CaptionLabel('排程策略：', card))
        self.schedule_mode_quick_combo = ComboBox(card)
        for lbl, val in SCHEDULE_MODE_OPTIONS:
            self.schedule_mode_quick_combo.addItem(lbl, userData=val)
        self.schedule_mode_quick_combo.setMinimumWidth(196)
        self.schedule_mode_quick_combo.currentIndexChanged.connect(self._on_quick_schedule_mode_changed)
        strategy_row.addWidget(self.schedule_mode_quick_combo)

        div_strat = make_vdivider(card, height=20)
        self._dividers.append(div_strat)
        strategy_row.addWidget(div_strat)

        strategy_row.addWidget(CaptionLabel('音擎策略：', card))
        self.weapon_policy_quick_combo = ComboBox(card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_quick_combo.addItem(lbl, userData=val)
        self.weapon_policy_quick_combo.setMinimumWidth(276)
        self.weapon_policy_quick_combo.currentIndexChanged.connect(self._on_quick_weapon_policy_changed)
        strategy_row.addWidget(self.weapon_policy_quick_combo)

        strategy_row.addStretch(1)

        self.preset_btn = DropDownPushButton(FluentIcon.SETTING, '目标预设', card)
        preset_menu = RoundMenu(parent=self.preset_btn)
        preset_menu.addAction(
            Action(
                FluentIcon.BOOK_SHELF,
                '套用官网推荐方案（按角色差异化）',
                triggered=lambda _c=False: self._batch_apply_official_recommended(),
            )
        )
        preset_menu.addSeparator()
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
        strategy_row.addWidget(self.preset_btn)
        v.addLayout(strategy_row)

        # 阶段模式专属快捷选项行（仅「按养成阶段」时显示）
        self.phase_quick_row = QWidget(card)
        self.phase_quick_row.setStyleSheet('background: transparent; border: none;')
        pql = QHBoxLayout(self.phase_quick_row)
        pql.setContentsMargins(0, 0, 0, 0)
        pql.setSpacing(6)
        pql.addWidget(CaptionLabel('阶段顺序：', self.phase_quick_row))
        self.phase_order_quick_editor = PhaseOrderEditor(PHASE_ORDER_ITEMS, self.phase_quick_row)
        pql.addWidget(self.phase_order_quick_editor)
        div_phase_quick = make_vdivider(self.phase_quick_row, height=18)
        self._dividers.append(div_phase_quick)
        pql.addWidget(div_phase_quick)
        pql.addWidget(CaptionLabel('丁尼：', self.phase_quick_row))
        self.phase_denny_quick_combo = ComboBox(self.phase_quick_row)
        for lbl, val in PHASE_DENNY_OPTIONS:
            self.phase_denny_quick_combo.addItem(lbl, userData=val)
        self.phase_denny_quick_combo.setMinimumWidth(132)
        pql.addWidget(self.phase_denny_quick_combo)
        pql.addStretch(1)
        v.addWidget(self.phase_quick_row)
        self.phase_quick_row.setVisible(False)

        # 工具栏第 2 行：快捷勾选 + 搜索框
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

        for qbtn in (
            self.quick_select_s_btn,
            self.quick_select_a_btn,
            self.quick_select_unmaxed_btn,
            self.quick_select_all_btn,
            self.quick_select_none_btn,
        ):
            qbtn.setFixedHeight(28)
            qbtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        action_row.addStretch(1)

        self.target_search_edit = SearchLineEdit(card)
        self.target_search_edit.setPlaceholderText('搜索代理人 / 音擎')
        self.target_search_edit.setMinimumWidth(180)
        self.target_search_edit.setMaximumWidth(230)
        self.target_search_edit.textChanged.connect(self._on_target_search_changed)
        action_row.addWidget(self.target_search_edit)
        v.addLayout(action_row)

        # 工具栏第 3 行：视图筛选胶囊组 + 统计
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

        filter_row.addStretch(1)
        self.target_count_label = CaptionLabel('已勾选 0 / 0 位', card)
        filter_row.addWidget(self.target_count_label)
        v.addLayout(filter_row)

        # 条件摘要条：仅「按代理人顺位」模式下显示
        self.priority_summary_strip = PrioritySummaryStrip(card)
        self.priority_summary_strip.adjust_btn.clicked.connect(self._on_toggle_priority_workbench)
        v.addWidget(self.priority_summary_strip)

        # 主体视图栈：0 = 常规培养目标表，1 = 顺位工作台（拖拽 + 置顶/上下移）
        self.target_view_stack = QStackedWidget(card)

        # Page 0: 培养目标清单表格
        self.target_table = TableWidget(self.target_view_stack)
        self.target_table.setColumnCount(7)
        self.target_table.setHorizontalHeaderLabels(
            ['勾选', '代理人', '等级 / 突破', '核心技', '普通技 (现 → 目标)', '音擎核算', '操作']
        )
        self.target_table.verticalHeader().setVisible(False)
        self.target_table.verticalHeader().setDefaultSectionSize(44)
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
        self.target_view_stack.addWidget(self.target_table)

        # Page 1: 顺位工作台（位于普通页面容器内，不使用 MessageBoxBase，避免拖拽透明效果偏移）
        self.priority_workbench = QWidget(self.target_view_stack)
        pw_lay = QVBoxLayout(self.priority_workbench)
        pw_lay.setContentsMargins(0, 2, 0, 0)
        pw_lay.setSpacing(8)

        pw_bar = QHBoxLayout()
        pw_bar.setContentsMargins(2, 0, 2, 0)
        pw_bar.setSpacing(8)
        self.priority_workbench_hint = CaptionLabel(
            '拖动卡片或使用右侧按钮调整顺位，排程将按自上而下顺序依次完成各代理人材料；取消勾选不会丢失已排顺位。',
            self.priority_workbench,
        )
        self.priority_workbench_hint.setWordWrap(True)
        pw_bar.addWidget(self.priority_workbench_hint, stretch=1)

        self.reset_priority_btn = PushButton(FluentIcon.HISTORY, '重置默认顺位', self.priority_workbench)
        self.reset_priority_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reset_priority_btn.clicked.connect(self._on_reset_priority_order)
        pw_bar.addWidget(self.reset_priority_btn)

        self.exit_priority_btn = PushButton('返回目标列表', self.priority_workbench)
        self.exit_priority_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.exit_priority_btn.clicked.connect(self._on_exit_priority_workbench)
        pw_bar.addWidget(self.exit_priority_btn)
        pw_lay.addLayout(pw_bar)

        self.priority_scroll_area = QScrollArea(self.priority_workbench)
        self.priority_scroll_area.setWidgetResizable(True)
        self.priority_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.priority_scroll_area.setStyleSheet(
            'QScrollArea { background: transparent; border: none; }'
            'QScrollArea > QWidget > QWidget { background: transparent; }'
        )
        self.priority_scroll_area.setMinimumHeight(340)

        self._priority_list_container = QWidget(self.priority_scroll_area)
        self._priority_list_container.setStyleSheet('background: transparent; border: none;')
        self._priority_container_layout = QVBoxLayout(self._priority_list_container)
        self._priority_container_layout.setContentsMargins(0, 0, 2, 0)
        self._priority_container_layout.setSpacing(4)

        if DraggableList is not None:
            self.priority_drag_list: Any = DraggableList(self._priority_list_container)
            self.priority_drag_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            drag_lay = self.priority_drag_list.layout()
            if drag_lay is not None:
                drag_lay.setContentsMargins(0, 0, 8, 4)
                drag_lay.setSpacing(2)
            self.priority_drag_list.order_changed.connect(self._on_priority_drag_order_changed)
            self._priority_container_layout.addWidget(self.priority_drag_list)
            self._priority_fallback_layout: QVBoxLayout | None = None
        else:  # pragma: no cover
            self.priority_drag_list = None
            self._priority_fallback_layout = QVBoxLayout()
            self._priority_fallback_layout.setContentsMargins(0, 0, 0, 4)
            self._priority_fallback_layout.setSpacing(6)
            self._priority_container_layout.addLayout(self._priority_fallback_layout)

        self.priority_empty_label = CaptionLabel(
            '当前没有已勾选的代理人，请点击「返回目标列表」勾选培养目标后再调整顺位。',
            self._priority_list_container,
        )
        self.priority_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.priority_empty_label.setVisible(False)
        self._priority_container_layout.addWidget(self.priority_empty_label)
        self._priority_container_layout.addStretch(1)

        self.priority_scroll_area.setWidget(self._priority_list_container)
        pw_lay.addWidget(self.priority_scroll_area, stretch=1)

        self.target_view_stack.addWidget(self.priority_workbench)
        self.target_view_stack.setCurrentIndex(0)
        v.addWidget(self.target_view_stack, stretch=1)

        return card

    # ─── Tab 2: 刷本计划 ──────────────────────────────────────

    def _build_plans_tab(self, parent: QWidget) -> QWidget:
        card = CardWidget(parent)
        v = QVBoxLayout(card)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)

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

        div_plan_card = make_vdivider(card, height=20)
        self._dividers.append(div_plan_card)
        bar.addWidget(div_plan_card)

        bar.addWidget(CaptionLabel('模拟室拆卡：', card))
        self.card_split_quick_combo = ComboBox(card)
        for lbl, val in CARD_SPLIT_QUICK_OPTIONS:
            self.card_split_quick_combo.addItem(lbl, userData=val)
        self.card_split_quick_combo.setMinimumWidth(182)
        self.card_split_quick_combo.currentIndexChanged.connect(self._on_quick_card_split_changed)
        bar.addWidget(self.card_split_quick_combo)

        bar.addStretch(1)

        self.recalc_btn = PushButton(FluentIcon.SYNC, '重新核算', card)
        self.recalc_btn.clicked.connect(self.recalculate_from_snapshot)
        bar.addWidget(self.recalc_btn)

        self.plan_write_mirror_btn = PrimaryPushButton(FluentIcon.SAVE, '写入计划', card)
        self.plan_write_mirror_btn.setEnabled(False)
        self.plan_write_mirror_btn.clicked.connect(self._on_write_plans_clicked)
        bar.addWidget(self.plan_write_mirror_btn)
        v.addLayout(bar)

        self.plan_progress_strip = PlanProgressStrip(card)
        self.plan_progress_strip.refresh_requested.connect(self._on_refresh_progress_clicked)
        v.addWidget(self.plan_progress_strip)

        self.plan_meta_label = CaptionLabel('导入快照并勾选培养目标后，此处按副本关卡聚合展示排期与材料缺口。', card)
        self.plan_meta_label.setWordWrap(True)
        v.addWidget(self.plan_meta_label)

        self.plan_phase_strip = PlanPhaseStrip(card)
        v.addWidget(self.plan_phase_strip)

        self.plan_table = TableWidget(card)
        self.plan_table.setColumnCount(6)
        self.plan_table.setHorizontalHeaderLabels(
            ['目标计划', '副本关卡', '刷取排期', '预计电量', '执行进度', '缺口材料与数量']
        )
        self.plan_table.verticalHeader().setVisible(False)
        self.plan_table.verticalHeader().setDefaultSectionSize(56)
        self.plan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.plan_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.plan_table.setAlternatingRowColors(True)
        self.plan_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        hdr = self.plan_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(0, 84)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(1, 178)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(2, 178)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(3, 110)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.plan_table.setColumnWidth(4, 108)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.plan_table.setColumnHidden(4, True)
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
        grid.setVerticalSpacing(8)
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
        outer.setSpacing(8)

        # 卡 1：材料核算策略
        calc_card = CardWidget(wrap)
        cv = QVBoxLayout(calc_card)
        cv.setContentsMargins(16, 10, 16, 12)
        cv.setSpacing(8)

        calc_hdr = QHBoxLayout()
        calc_hdr.setSpacing(10)
        calc_hdr.addWidget(StrongBodyLabel('材料核算策略', calc_card))
        calc_hdr.addWidget(CaptionLabel('调整配置后自动重新核算材料缺口与副本计划。', calc_card))
        calc_hdr.addStretch(1)
        cv.addLayout(calc_hdr)

        g1 = QGridLayout()
        self._configure_settings_grid(g1)

        g1.addWidget(self._make_setting_label('排程策略：', calc_card), 0, 0)
        self.schedule_mode_combo = ComboBox(calc_card)
        for lbl, val in SCHEDULE_MODE_OPTIONS:
            self.schedule_mode_combo.addItem(lbl, userData=val)
        self.schedule_mode_combo.setMinimumWidth(280)
        g1.addWidget(self.schedule_mode_combo, 0, 1)

        g1.addWidget(self._make_setting_label('通用资源沉底：', calc_card), 0, 3)
        self.common_priority_combo = ComboBox(calc_card)
        for lbl, val in COMMON_PRIORITY_OPTIONS:
            self.common_priority_combo.addItem(lbl, userData=val)
        g1.addWidget(self.common_priority_combo, 0, 4)

        g1.addWidget(self._make_setting_label('音擎核算策略：', calc_card), 1, 0)
        self.weapon_policy_combo = ComboBox(calc_card)
        for lbl, val in WEAPON_POLICY_OPTIONS:
            self.weapon_policy_combo.addItem(lbl, userData=val)
        self.weapon_policy_combo.setMinimumWidth(280)
        g1.addWidget(self.weapon_policy_combo, 1, 1)

        g1.addWidget(self._make_setting_label('三阶材料折算：', calc_card), 1, 3)
        self.synth_combo = ComboBox(calc_card)
        self.synth_combo.addItem('保守单向 3 合 1（高阶不反拆）', userData=SynthesisMode.CONSERVATIVE_UP.value)
        self.synth_combo.addItem('官方双向折算（按 1:3:9 等效合算）', userData=SynthesisMode.BIDIRECTIONAL.value)
        g1.addWidget(self.synth_combo, 1, 4)

        g1.addWidget(self._make_setting_label('掉落率基准：', calc_card), 2, 0)
        self.drop_combo = ComboBox(calc_card)
        self.drop_combo.addItem('期望中值（推荐）', userData=DropRateMode.EXPECTED.value)
        self.drop_combo.addItem('保守下界（按最低掉落区间估算）', userData=DropRateMode.CONSERVATIVE.value)
        self.drop_combo.setMinimumWidth(280)
        g1.addWidget(self.drop_combo, 2, 1)

        g1.addWidget(self._make_setting_label('每日估算电量：', calc_card), 2, 3)
        self.daily_stamina_spin = SpinBox(calc_card)
        self.daily_stamina_spin.setRange(60, 1000)
        self.daily_stamina_spin.setSingleStep(20)
        self.daily_stamina_spin.setValue(240)
        g1.addWidget(self.daily_stamina_spin, 2, 4)

        g1.addWidget(self._make_setting_label('模拟室拆卡：', calc_card), 3, 0)
        self.card_split_combo = ComboBox(calc_card)
        for lbl, val in CARD_SPLIT_STRATEGY_OPTIONS:
            self.card_split_combo.addItem(lbl, userData=val)
        self.card_split_combo.setMinimumWidth(280)
        g1.addWidget(self.card_split_combo, 3, 1)

        g1.addWidget(self._make_setting_label('当前拆卡效果：', calc_card), 3, 3)
        split_status_wrap = QWidget(calc_card)
        split_status_wrap.setStyleSheet('background: transparent; border: none;')
        split_status_lay = QHBoxLayout(split_status_wrap)
        split_status_lay.setContentsMargins(0, 0, 0, 0)
        split_status_lay.setSpacing(6)
        self.card_split_status_badge = ElidedBadgeLabel(
            '4 卡/场（80 电量）· 每日 3 场零余留',
            tone='green',
            compact=False,
            parent=split_status_wrap,
        )
        split_status_lay.addWidget(self.card_split_status_badge)
        split_status_lay.addStretch(1)
        g1.addWidget(split_status_wrap, 3, 4)

        g1.addWidget(self._make_setting_label('阶段顺序：', calc_card), 4, 0)
        self.phase_order_editor = PhaseOrderEditor(PHASE_ORDER_ITEMS, calc_card)
        g1.addWidget(self.phase_order_editor, 4, 1)

        g1.addWidget(self._make_setting_label('阶段丁尼：', calc_card), 4, 3)
        self.phase_denny_combo = ComboBox(calc_card)
        for lbl, val in PHASE_DENNY_OPTIONS:
            self.phase_denny_combo.addItem(lbl, userData=val)
        self.phase_denny_combo.setMinimumWidth(180)
        g1.addWidget(self.phase_denny_combo, 4, 4)

        cv.addLayout(g1)

        self.common_priority_hint_label = CaptionLabel(
            '合并总算模式已默认将丁尼排在副本队列末尾；切换为「按代理人顺位」后可配置通用资源沉底策略。',
            calc_card,
        )
        self.common_priority_hint_label.setWordWrap(True)
        cv.addWidget(self.common_priority_hint_label)

        self.card_split_hint_label = CaptionLabel(
            '实战模拟室单卡消耗 20 电量；每日估算电量可按自然满体 240、含浓缩咖啡 300 或含汀曼特调 320 设置，自动模式将选取可整除每日电量的最大卡数。',
            calc_card,
        )
        self.card_split_hint_label.setWordWrap(True)
        cv.addWidget(self.card_split_hint_label)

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

        # 分组 3：新角色默认培养目标
        default_target_row = QHBoxLayout()
        default_target_row.setContentsMargins(0, 0, 0, 0)
        default_target_row.setSpacing(14)
        default_target_row.addWidget(self._make_setting_label('新角色默认目标：', calc_card))
        self.default_target_preset_combo = ComboBox(calc_card)
        for lbl, val in DEFAULT_TARGET_PRESET_OPTIONS:
            self.default_target_preset_combo.addItem(lbl, userData=val)
        self.default_target_preset_combo.setMinimumWidth(280)
        default_target_row.addWidget(self.default_target_preset_combo)
        default_target_row.addWidget(
            CaptionLabel('仅作用于新同步代理人，不覆盖已手动调整的目标。', calc_card)
        )
        default_target_row.addStretch(1)
        cv.addLayout(default_target_row)

        outer.addWidget(calc_card)

        # 卡 2：写入一条龙配置
        write_card = CardWidget(wrap)
        wv = QVBoxLayout(write_card)
        wv.setContentsMargins(16, 10, 16, 12)
        wv.setSpacing(8)

        write_hdr = QHBoxLayout()
        write_hdr.setSpacing(10)
        write_hdr.addWidget(StrongBodyLabel('写入一条龙配置', write_card))
        write_hdr.addWidget(CaptionLabel('配置写入 OneDragon 体力计划与恶名狩猎时的合并策略与默认编队。', write_card))
        write_hdr.addStretch(1)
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

        g2.addWidget(self._make_setting_label('深度追猎范围：', write_card), 1, 3)
        self.deep_pursuit_combo = ComboBox(write_card)
        for lbl, val in DEEP_PURSUIT_OPTIONS_AGGREGATE:
            self.deep_pursuit_combo.addItem(lbl, userData=val)
        g2.addWidget(self.deep_pursuit_combo, 1, 4)

        wv.addLayout(g2)

        self.deep_pursuit_hint_label = CaptionLabel(
            '恶名狩猎超出每周 3 次免费额度时，深度追猎按 60 电量/场写入体力计划；「仅首位待培养代理人」仅在顺位模式下可用。',
            write_card,
        )
        self.deep_pursuit_hint_label.setWordWrap(True)
        wv.addWidget(self.deep_pursuit_hint_label)

        write_div = make_hdivider(write_card)
        self._dividers.append(write_div)
        wv.addWidget(write_div)

        exec_row = QHBoxLayout()
        exec_row.setContentsMargins(0, 2, 0, 0)
        exec_row.setSpacing(14)
        exec_lbl = self._make_setting_label('自动运行：', write_card)
        exec_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        exec_row.addWidget(exec_lbl)

        self.auto_write_cb = CheckBox('在「一条龙」中运行本应用时自动重算并写入计划', write_card)
        exec_row.addWidget(self.auto_write_cb)
        exec_row.addStretch(1)
        wv.addLayout(exec_row)

        outer.addWidget(write_card)
        outer.addStretch(1)

        # 绑定设置变更事件
        self.schedule_mode_combo.currentIndexChanged.connect(self._on_settings_schedule_mode_changed)
        self.phase_order_quick_editor.order_changed.connect(
            lambda _order: self._on_phase_option_changed('order_quick')
        )
        self.phase_order_editor.order_changed.connect(
            lambda _order: self._on_phase_option_changed('order')
        )
        self.phase_denny_quick_combo.currentIndexChanged.connect(
            lambda _i=0: self._on_phase_option_changed('denny_quick')
        )
        self.phase_denny_combo.currentIndexChanged.connect(
            lambda _i=0: self._on_phase_option_changed('denny')
        )
        self.common_priority_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.weapon_policy_combo.currentIndexChanged.connect(self._on_settings_weapon_policy_changed)
        self.default_target_preset_combo.currentIndexChanged.connect(self._on_default_target_preset_changed)
        self.card_split_combo.currentIndexChanged.connect(self._on_settings_card_split_changed)
        self.synth_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.drop_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.write_mode_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.team_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.buff_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.deep_pursuit_combo.currentIndexChanged.connect(self._on_strategy_changed)
        self.daily_stamina_spin.valueChanged.connect(self._on_strategy_changed)
        self.strip_mindscape_cb.stateChanged.connect(self._on_strip_mindscape_changed)
        for cb in (
            self.inc_denny_cb,
            self.inc_agent_exp_cb,
            self.inc_weapon_exp_cb,
            self.auto_write_cb,
        ):
            cb.stateChanged.connect(self._on_strategy_changed)

        return wrap

    # ─── 主题同步与外层滚动区定位 ─────────────────────────────

    def _on_theme_changed(self) -> None:
        self.status_badge.refresh_theme()
        self.card_split_status_badge.refresh_theme()
        self.inventory_strip.refresh_theme()
        for tile in (self.kpi_stamina, self.kpi_targets, self.kpi_charge, self.kpi_hunt):
            tile.refresh_theme()
        self.notice_banner.refresh_theme()
        self.priority_summary_strip.refresh_theme()
        self.plan_progress_strip.refresh_theme()
        self.plan_phase_strip.refresh_theme()
        self.phase_order_editor.refresh_theme()
        self.phase_order_quick_editor.refresh_theme()
        for card in self._priority_cards:
            card.refresh_theme()
        for div in self._dividers:
            apply_divider_style(div)
        self._refresh_target_table(preserve_scroll=True)
        if self._last_summary is not None:
            self._render_plan_table()
            self._render_material_table()

    def _outer_scroll_area(self) -> QScrollArea | None:
        priority_sa = getattr(self, 'priority_scroll_area', None)
        for child in self.findChildren(QScrollArea):
            if child is not priority_sa:
                return child
        return None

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
            getter = getattr(self.ctx, 'get_plugin_data_dir', None)
            if callable(getter):
                data_dir = Path(getter(const.APP_ID))
            else:
                from one_dragon.utils import os_utils

                data_dir = Path(os_utils.get_path_under_work_dir('plugin_data', const.APP_ID))
            self._store = PlannerStateStore(data_dir)
        return self._store

    def _sync_external_written_metadata(self, instance_idx: int) -> bool:
        """若磁盘状态已被后台应用或跨入口更新，先合并最新写入元数据再保存/写入，防止反写覆盖托管 ID。"""
        if instance_idx != self._loaded_instance_idx:
            return False
        store = self._get_store()
        disk_stamp = store.state_stamp(instance_idx)
        if disk_stamp is None or disk_stamp == self._loaded_state_stamp:
            return False
        disk_state = store.load(instance_idx)
        if store.last_state_error:
            return False
        self._state.managed_charge_plan_ids = list(disk_state.managed_charge_plan_ids)
        self._state.managed_notorious_hunt_ids = list(disk_state.managed_notorious_hunt_ids)
        self._state.written_charge_plan_ids = list(disk_state.written_charge_plan_ids)
        self._state.written_notorious_hunt_ids = list(disk_state.written_notorious_hunt_ids)
        self._state.last_written_snapshot_at = disk_state.last_written_snapshot_at
        self._state.last_written_plan_hash = disk_state.last_written_plan_hash
        self._loaded_state_stamp = disk_stamp
        return True

    def _save_state(self, instance_idx: int | None = None, *, merge_external_meta: bool = True) -> None:
        idx = self.ctx.current_instance_idx if instance_idx is None else instance_idx
        if merge_external_meta:
            self._sync_external_written_metadata(idx)
        store = self._get_store()
        store.save(idx, self._state)
        self._loaded_state_stamp = store.state_stamp(idx)

    def _current_weapon_policy(self) -> WeaponPlanPolicy:
        raw = str(self.weapon_policy_combo.currentData() or WeaponPlanPolicy.SIGNATURE_ONLY.value)
        if raw in (m.value for m in WeaponPlanPolicy):
            return WeaponPlanPolicy(raw)
        return WeaponPlanPolicy.SIGNATURE_ONLY

    def _current_schedule_mode(self) -> PlanScheduleMode:
        raw = str(self.schedule_mode_combo.currentData() or PlanScheduleMode.AGGREGATE.value)
        if raw in (m.value for m in PlanScheduleMode):
            return PlanScheduleMode(raw)
        return PlanScheduleMode.AGGREGATE

    def _current_common_resource_priority(self) -> CommonResourcePriority:
        raw = str(
            self.common_priority_combo.currentData()
            or CommonResourcePriority.DENNY_GLOBAL_LAST.value
        )
        if raw in (m.value for m in CommonResourcePriority):
            return CommonResourcePriority(raw)
        return CommonResourcePriority.DENNY_GLOBAL_LAST

    def _current_phase_order(self) -> PhaseOrder:
        return _PHASE_ORDER_BY_KEYS.get(
            tuple(self.phase_order_editor.order()),
            PhaseOrder.AVATAR_SKILL_WEAPON,
        )

    def _set_phase_order_editors(self, order_value: str) -> None:
        """按配置值同步快捷行与设置页的阶段顺序卡片（不触发重新核算信号）。"""
        try:
            order = PhaseOrder(str(order_value))
        except ValueError:
            order = PhaseOrder.AVATAR_SKILL_WEAPON
        keys = PHASE_BY_ORDER[order]
        self.phase_order_editor.set_order(keys)
        self.phase_order_quick_editor.set_order(keys)

    def _current_phase_denny_priority(self) -> PhaseDennyPriority:
        raw = str(self.phase_denny_combo.currentData() or PhaseDennyPriority.FOLLOW_PHASE.value)
        if raw in (m.value for m in PhaseDennyPriority):
            return PhaseDennyPriority(raw)
        return PhaseDennyPriority.FOLLOW_PHASE

    def _current_deep_pursuit_scope(self) -> DeepPursuitScope:
        raw = str(self.deep_pursuit_combo.currentData() or DeepPursuitScope.DISABLED.value)
        if raw in (m.value for m in DeepPursuitScope):
            scope = DeepPursuitScope(raw)
        else:
            scope = DeepPursuitScope.DISABLED
        if (
            self._current_schedule_mode() != PlanScheduleMode.SEQUENTIAL_AGENT
            and scope == DeepPursuitScope.FIRST_AGENT
        ):
            return DeepPursuitScope.DISABLED
        return scope

    def _persisted_deep_pursuit_scope_value(self) -> str:
        """持久化深度追猎设置时保留顺位模式的 FIRST_AGENT 偏好，不被其它模式的降级值覆盖。"""
        combo_raw = str(self.deep_pursuit_combo.currentData() or DeepPursuitScope.DISABLED.value)
        if self._current_schedule_mode() == PlanScheduleMode.PHASE:
            # 阶段模式不提供 FIRST_AGENT，但保留顺位模式原有的该偏好，切回顺位模式时恢复
            stored = self._config.deep_pursuit_scope if self._config is not None else ''
            if stored == DeepPursuitScope.FIRST_AGENT.value and combo_raw != DeepPursuitScope.ALL_AGENTS.value:
                return stored
        return combo_raw

    def _current_card_split_strategy(self) -> CardSplitStrategy:
        raw = str(self.card_split_combo.currentData() or CardSplitStrategy.AUTO_DAILY.value)
        if raw in (m.value for m in CardSplitStrategy):
            return CardSplitStrategy(raw)
        return CardSplitStrategy.AUTO_DAILY

    def _current_default_target_preset(self) -> DefaultTargetPreset:
        raw = str(self.default_target_preset_combo.currentData() or DefaultTargetPreset.FIXED_11.value)
        if raw in (m.value for m in DefaultTargetPreset):
            return DefaultTargetPreset(raw)
        return DefaultTargetPreset.FIXED_11

    def _resolved_card_split_info(self) -> tuple[int, int, int, int]:
        """返回当前生效的 `(单场卡数, 单场耗电, 每日完整场数, 每日余留电量)`。"""
        daily = max(COMBAT_SIM_STAMINA_PER_CARD, int(self.daily_stamina_spin.value()))
        cards = resolve_max_cards_per_run(self._current_card_split_strategy(), daily)
        cost = cards * COMBAT_SIM_STAMINA_PER_CARD
        runs, remainder = divmod(daily, cost)
        return cards, cost, runs, remainder

    def _refresh_card_split_status(self) -> None:
        cards, cost, runs, remainder = self._resolved_card_split_info()
        daily = int(self.daily_stamina_spin.value())
        if remainder == 0:
            text = f'{cards} 卡/场（{cost} 电量）· 每日 {runs} 场零余留'
            tone = 'green'
        else:
            text = f'{cards} 卡/场（{cost} 电量）· 每日余留 {remainder} 电量'
            tone = 'amber'
        self.card_split_status_badge.setText(text)
        self.card_split_status_badge.set_tone(tone)
        self.card_split_quick_combo.setToolTip(f'按每日 {daily} 电量核算：{text}')

    def _supports_priority_order(self) -> bool:
        """顺位模式与养成阶段模式都复用同一份「培养顺位」（阶段模式阶段内按此顺位逐个完成）。"""
        return self._current_schedule_mode() in (
            PlanScheduleMode.SEQUENTIAL_AGENT,
            PlanScheduleMode.PHASE,
        )

    def _is_priority_workbench_active(self) -> bool:
        return self._supports_priority_order() and self._target_filter_key == 'enabled'

    def _sync_schedule_dependent_controls(self, preferred_deep_scope: str | None = None) -> None:
        """根据当前排程策略刷新联动控件状态（沉底策略可用性、深度追猎选项、顺位摘要条与工作台视图）。"""
        mode = self._current_schedule_mode()
        is_sequential = mode == PlanScheduleMode.SEQUENTIAL_AGENT
        is_phase = mode == PlanScheduleMode.PHASE

        self.common_priority_combo.setEnabled(is_sequential)
        if is_sequential:
            self.common_priority_hint_label.setText(
                '按代理人顺位模式下优先完成前序代理人材料；全局沉底资源将在全部顺位代理人硬材料完成后统一刷取。'
            )
        elif is_phase:
            self.common_priority_hint_label.setText(
                '按养成阶段：阶段内按「培养顺位」逐个代理人扣库存、用共享余料并排本，阶段间按阶段顺序结转余料；丁尼使用独立的「阶段丁尼」选项，不改变顺位模式的沉底设置。'
            )
        else:
            self.common_priority_hint_label.setText(
                '合并总算模式已默认将丁尼排在副本队列末尾；切换为「按代理人顺位」后可配置通用资源沉底策略。'
            )

        # 阶段模式专属控件的显示与可用性（顺位工作台与阶段分组互不混用）
        self.phase_quick_row.setVisible(is_phase)
        for widget in (
            self.phase_order_editor,
            self.phase_order_quick_editor,
            self.phase_denny_combo,
            self.phase_denny_quick_combo,
        ):
            widget.setEnabled(is_phase)

        target_dp = preferred_deep_scope
        if target_dp is None:
            target_dp = str(
                self.deep_pursuit_combo.currentData()
                or (self._config.deep_pursuit_scope if self._config else DeepPursuitScope.DISABLED.value)
            )
        if not is_sequential and target_dp == DeepPursuitScope.FIRST_AGENT.value:
            target_dp = DeepPursuitScope.DISABLED.value

        options = DEEP_PURSUIT_OPTIONS_SEQUENTIAL if is_sequential else DEEP_PURSUIT_OPTIONS_AGGREGATE
        self.deep_pursuit_combo.blockSignals(True)
        self.deep_pursuit_combo.clear()
        for lbl, val in options:
            self.deep_pursuit_combo.addItem(lbl, userData=val)
        self._set_combo_by_data(self.deep_pursuit_combo, target_dp)
        self.deep_pursuit_combo.blockSignals(False)

        self.priority_summary_strip.setVisible(is_sequential or is_phase)
        self.target_view_stack.setCurrentIndex(1 if self._is_priority_workbench_active() else 0)

    def _has_external_state_or_snapshot_change(self) -> bool:
        idx = self.ctx.current_instance_idx
        store = self._get_store()
        return (
            idx != self._loaded_instance_idx
            or store.snapshot_stamp(idx) != self._loaded_snapshot_stamp
            or store.state_stamp(idx) != self._loaded_state_stamp
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._init:
            self.on_interface_shown()
            return
        if self._loading_ui:
            return
        if self._has_external_state_or_snapshot_change():
            self._load_config_and_state()
        else:
            # 每次打开页面读取一次 OneDragon 实时进度（不做定时轮询）
            self._refresh_live_progress()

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
            raw_snap = store.load_snapshot(idx)
            self._snapshot = self._catalog.enrich_snapshot(raw_snap) if raw_snap is not None else None
            self._snapshot_load_error = store.last_snapshot_error
            self._loaded_instance_idx = idx
            self._loaded_snapshot_stamp = store.snapshot_stamp(idx)
            self._loaded_state_stamp = store.state_stamp(idx)
            self._populate_team_combo()

            self._set_combo_by_data(self.schedule_mode_combo, self._config.schedule_mode)
            self._set_combo_by_data(self.schedule_mode_quick_combo, self._config.schedule_mode)
            self._set_phase_order_editors(self._config.phase_order)
            self._set_combo_by_data(self.phase_denny_combo, self._config.phase_denny_priority)
            self._set_combo_by_data(self.phase_denny_quick_combo, self._config.phase_denny_priority)
            self._set_combo_by_data(self.common_priority_combo, self._config.common_resource_priority)
            self._set_combo_by_data(self.weapon_policy_combo, self._config.weapon_policy)
            self._set_combo_by_data(self.weapon_policy_quick_combo, self._config.weapon_policy)
            self._set_combo_by_data(self.default_target_preset_combo, self._config.default_target_preset)
            self._set_combo_by_data(self.card_split_combo, self._config.card_split_strategy)
            self._set_combo_by_data(self.card_split_quick_combo, self._config.card_split_strategy)
            self._set_combo_by_data(self.synth_combo, self._config.synthesis_mode)
            self._set_combo_by_data(self.drop_combo, self._config.drop_rate_mode)
            self._set_combo_by_data(self.write_mode_combo, self._config.write_mode)
            self._set_combo_by_data(self.team_combo, self._config.predefined_team_idx)
            self._set_combo_by_data(self.buff_combo, self._config.notorious_hunt_buff_num)
            self.daily_stamina_spin.setValue(self._config.daily_stamina)
            self.inc_denny_cb.setChecked(self._config.include_denny)
            self.inc_agent_exp_cb.setChecked(self._config.include_agent_exp)
            self.inc_weapon_exp_cb.setChecked(self._config.include_weapon_exp)
            self.auto_write_cb.setChecked(self._config.auto_write_on_run)
            self.strip_mindscape_cb.setChecked(self._state.strip_mindscape_bonus)

            self._sync_schedule_dependent_controls(preferred_deep_scope=self._config.deep_pursuit_scope)

            if self._snapshot is not None:
                self._sync_targets_from_snapshot(self._snapshot)

            self._refresh_snapshot_banner()
            self._refresh_card_split_status()
            self._refresh_active_target_view(preserve_scroll=False)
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
        self._config.schedule_mode = self._current_schedule_mode().value
        self._config.phase_order = self._current_phase_order().value
        self._config.phase_denny_priority = self._current_phase_denny_priority().value
        self._config.common_resource_priority = self._current_common_resource_priority().value
        self._config.weapon_policy = str(
            self.weapon_policy_combo.currentData() or WeaponPlanPolicy.SIGNATURE_ONLY.value
        )
        self._config.default_target_preset = self._current_default_target_preset().value
        self._config.card_split_strategy = self._current_card_split_strategy().value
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
        self._config.deep_pursuit_scope = self._persisted_deep_pursuit_scope_value()
        self._config.auto_write_on_run = self.auto_write_cb.isChecked()

    def _apply_schedule_mode_change(self, val: Any, *, from_quick: bool) -> None:
        if self._loading_ui:
            return
        self._loading_ui = True
        try:
            if from_quick:
                self._set_combo_by_data(self.schedule_mode_combo, val)
            else:
                self._set_combo_by_data(self.schedule_mode_quick_combo, val)
            self._sync_schedule_dependent_controls(
                preferred_deep_scope=(self._config.deep_pursuit_scope if self._config else None)
            )
        finally:
            self._loading_ui = False

        self._save_strategy_config()
        self._refresh_active_target_view(preserve_scroll=True)
        self._refresh_plan_meta()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_quick_schedule_mode_changed(self) -> None:
        self._apply_schedule_mode_change(self.schedule_mode_quick_combo.currentData(), from_quick=True)

    def _on_settings_schedule_mode_changed(self) -> None:
        self._apply_schedule_mode_change(self.schedule_mode_combo.currentData(), from_quick=False)

    def _on_phase_option_changed(self, source: str) -> None:
        """阶段模式专属选项（阶段顺序 / 阶段丁尼）快捷与设置入口双向同步。"""
        if self._loading_ui:
            return
        self._loading_ui = True
        try:
            if source == 'order_quick':
                self.phase_order_editor.set_order(self.phase_order_quick_editor.order())
            elif source == 'order':
                self.phase_order_quick_editor.set_order(self.phase_order_editor.order())
            elif source == 'denny_quick':
                self._set_combo_by_data(self.phase_denny_combo, self.phase_denny_quick_combo.currentData())
            elif source == 'denny':
                self._set_combo_by_data(self.phase_denny_quick_combo, self.phase_denny_combo.currentData())
        finally:
            self._loading_ui = False
        self._save_strategy_config()
        self._refresh_plan_meta()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_quick_weapon_policy_changed(self) -> None:
        if self._loading_ui:
            return
        val = self.weapon_policy_quick_combo.currentData()
        self._loading_ui = True
        self._set_combo_by_data(self.weapon_policy_combo, val)
        self._loading_ui = False
        self._save_strategy_config()
        self._refresh_active_target_view(preserve_scroll=True)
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
        self._refresh_active_target_view(preserve_scroll=True)
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _apply_card_split_change(self, val: Any, *, from_quick: bool) -> None:
        if self._loading_ui:
            return
        self._loading_ui = True
        try:
            if from_quick:
                self._set_combo_by_data(self.card_split_combo, val)
            else:
                self._set_combo_by_data(self.card_split_quick_combo, val)
        finally:
            self._loading_ui = False

        self._save_strategy_config()
        self._refresh_card_split_status()
        self._refresh_plan_meta()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_quick_card_split_changed(self) -> None:
        self._apply_card_split_change(self.card_split_quick_combo.currentData(), from_quick=True)

    def _on_settings_card_split_changed(self) -> None:
        self._apply_card_split_change(self.card_split_combo.currentData(), from_quick=False)

    def _on_strategy_changed(self) -> None:
        if self._loading_ui:
            return
        self._save_strategy_config()
        self._refresh_card_split_status()
        self._refresh_plan_meta()
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_strip_mindscape_changed(self) -> None:
        if self._loading_ui:
            return
        self._state.strip_mindscape_bonus = self.strip_mindscape_cb.isChecked()
        self._save_state()
        self._refresh_active_target_view(preserve_scroll=True)
        if self._snapshot is not None:
            self.recalculate_from_snapshot()

    def _on_default_target_preset_changed(self) -> None:
        if self._loading_ui:
            return
        self._save_strategy_config()

    def _refresh_snapshot_banner(self) -> None:
        if self._snapshot is None:
            self.status_badge.setText('未导入快照')
            self.status_badge.set_tone('muted')
            self.inventory_strip.set_empty_hint(
                '尚未导入养成快照。首次使用请点击右侧「养成页与脚本 → 安装 / 配置采集脚本」完成配置，采集复制后点击「从剪贴板导入」。'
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
        mapped_owned = sum(1 for a in unlocked_avatars if snap.has_complete_core_mapping(a.avatar_id))
        denny = snap.inventory_by_name.get('丁尼', snap.inventory_by_id.get(10, 0))
        agent_exp = snap.inventory_by_name.get('资深调查员记录', snap.inventory_by_id.get(300003, 0))
        wp_exp = snap.inventory_by_name.get('音擎能源模块', snap.inventory_by_id.get(301003, 0))
        cages = snap.inventory_by_name.get('「仓鼠笼」访问器', snap.inventory_by_id.get(100941, 0))

        map_tone = 'green' if (unlocked_cnt > 0 and mapped_owned >= unlocked_cnt) else 'amber'
        map_tip = (
            '已采集全部已拥有代理人的核心技高维数据与周本材料映射'
            if map_tone == 'green'
            else '部分已拥有代理人缺少完整核心材料映射，可在浏览器采集器中重新采集'
        )
        self.inventory_strip.set_items(
            [
                ('代理人', f'{unlocked_cnt} 位', '', f'已拥有 {unlocked_cnt} 位代理人（快照共包含 {len(snap.avatars)} 位）'),
                ('核心映射', f'{mapped_owned}/{unlocked_cnt}', map_tone, map_tip),
                ('丁尼', f'{denny:,}', '', '背包当前持有丁尼'),
                ('资深记录', f'{agent_exp:,}', '', '背包当前持有资深调查员记录（代理人高阶经验）'),
                ('音擎模块', f'{wp_exp:,}', '', '背包当前持有音擎能源模块（音擎高阶经验）'),
                ('仓鼠笼', f'{cages:,}', '', '背包当前持有「仓鼠笼」访问器'),
            ]
        )

    def _refresh_plan_meta(self, agg_rows: list[_AggregatedDungeon] | None = None) -> None:
        wm = WRITE_MODE_LABELS.get(
            str(self.write_mode_combo.currentData() or PlanWriteMode.MANAGED_REPLACE.value),
            '仅更新本插件托管条目',
        )
        team_txt = self.team_combo.currentText() or '沿用游戏内当前配队'
        buff_num = int(self.buff_combo.currentData() or 1)
        sched_mode = self._current_schedule_mode()
        sched_lbl = SCHEDULE_MODE_LABELS.get(sched_mode.value, '合并总算')
        if sched_mode == PlanScheduleMode.SEQUENTIAL_AGENT:
            common_lbl = COMMON_PRIORITY_LABELS.get(
                self._current_common_resource_priority().value,
                '仅丁尼全局沉底',
            )
            sched_txt = f'策略：{sched_lbl}（{common_lbl}）'
        elif sched_mode == PlanScheduleMode.PHASE:
            order_lbl = PHASE_ORDER_LABELS.get(self._current_phase_order().value, '')
            denny_lbl = PHASE_DENNY_LABELS.get(self._current_phase_denny_priority().value, '')
            sched_txt = f'策略：{sched_lbl}（{order_lbl} · {denny_lbl} · 阶段内按角色顺位）'
        else:
            sched_txt = f'策略：{sched_lbl}'
        dp_txt = DEEP_PURSUIT_LABELS.get(
            self._current_deep_pursuit_scope().value,
            '恶名狩猎仅使用每周免费额度',
        )
        cards, cost, _runs, remainder = self._resolved_card_split_info()
        daily = int(self.daily_stamina_spin.value())
        if remainder == 0:
            card_txt = f'模拟室：{cards} 卡/场（{cost} 电量）'
        else:
            card_txt = f'模拟室：{cards} 卡/场（{cost} 电量，按 {daily} 估算每日余 {remainder}）'

        summary = self._last_summary
        if summary is not None and (summary.charge_plan_entries or summary.notorious_hunt_entries):
            rows = agg_rows if agg_rows is not None else (self._last_agg_rows or aggregate_plan_entries(summary))
            cp_raw = len(summary.charge_plan_entries)
            cp_stages = sum(1 for r in rows if r.target_plan == 'charge_plan')
            nh_raw = len(summary.notorious_hunt_entries)
            fulfilled_skipped = (
                sum(1 for st in summary.agent_stages if st.already_fulfilled)
                if summary.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT
                else 0
            )
            skip_note = f' · 已达标跳过 {fulfilled_skipped} 位' if fulfilled_skipped > 0 else ''
            prefix = f'将写入体力计划 {cp_raw} 条（{cp_stages} 个关卡）· 恶名狩猎 {nh_raw} 条{skip_note} | '
        else:
            prefix = ''
        self.plan_meta_label.setText(
            f'{prefix}{sched_txt} · {card_txt} · 写入模式：{wm} · {team_txt} · 恶名狩猎第 {buff_num} BUFF · {dp_txt}'
        )

    # ─── 计划执行进度（OneDragon 实时 run_times） ─────────────

    def _get_live_plan_configs(self) -> tuple[Any, Any]:
        """只读获取当前实例的体力计划与恶名狩猎配置（与一条龙执行器共享同进程配置对象）。"""
        try:
            idx = self.ctx.current_instance_idx
            getter = self.ctx.run_context.get_config
        except AttributeError:
            return None, None
        charge_cfg = None
        hunt_cfg = None
        try:
            charge_cfg = getter(app_id='charge_plan', instance_idx=idx, group_id=DEFAULT_GROUP_ID)
        except Exception:  # noqa: BLE001 - 宿主 ApplicationRunContext 在应用未注册时抛出裸 Exception
            charge_cfg = None
        try:
            hunt_cfg = getter(app_id='notorious_hunt', instance_idx=idx, group_id=DEFAULT_GROUP_ID)
        except Exception:  # noqa: BLE001
            hunt_cfg = None
        return charge_cfg, hunt_cfg

    def _is_plan_synced_with_written(
        self,
        summary: PlanCalculationSummary,
        plan_fp: str | None = None,
    ) -> bool:
        """当前核算方案是否与上次写入一条龙的快照时间戳及方案指纹均一致。"""
        snap_ts = (self._snapshot.exported_at if self._snapshot is not None else '') or self._state.last_sync_at
        if (
            self._state.last_written_snapshot_at
            and snap_ts
            and self._state.last_written_snapshot_at != snap_ts
        ):
            return False
        stored = self._state.last_written_plan_hash
        if not stored:
            return False
        fp = plan_fp if plan_fp is not None else compute_plan_fingerprint(summary)
        return stored == fp

    def _compute_progress_report(self, plan_fp: str | None = None) -> PlanProgressReport:
        summary = self._last_summary or PlanCalculationSummary()
        self._progress_loop_hint = ''
        if not self._is_plan_synced_with_written(summary, plan_fp=plan_fp):
            return build_plan_progress(summary, managed_charge_ids=[], managed_hunt_ids=[])
        charge_cfg, hunt_cfg = self._get_live_plan_configs()
        loop_on = bool(
            (summary.charge_plan_entries and getattr(charge_cfg, 'loop', False))
            or (summary.notorious_hunt_entries and getattr(hunt_cfg, 'loop', False))
        )
        if loop_on:
            self._progress_loop_hint = (
                '注：OneDragon 计划当前开启「循环」，整轮全部完成后下一轮执行时会自动清零 run_times。'
            )
        return build_plan_progress(
            summary,
            charge_config=charge_cfg,
            hunt_config=hunt_cfg,
            managed_charge_ids=self._state.managed_charge_plan_ids,
            managed_hunt_ids=self._state.managed_notorious_hunt_ids,
            written_charge_ids=self._state.written_charge_plan_ids or None,
            written_hunt_ids=self._state.written_notorious_hunt_ids or None,
        )

    def _row_progress_detail(self, row: _AggregatedDungeon) -> tuple[int, int, bool, str]:
        executed, planned, tracked, tip = self._progress_report.resolve_row_progress(
            row.entry_refs,
            target_plan=row.target_plan,
            category_name=row.category_name,
            mission_type_name=row.mission_type_name,
            stage_key=row.stage_key,
        )
        return executed, planned if planned > 0 else row.total_runs, tracked, tip

    def _row_progress_values(self, row: _AggregatedDungeon) -> tuple[int, int, bool]:
        executed, planned, tracked, _tip = self._row_progress_detail(row)
        return executed, planned, tracked

    def _update_progress_strip(
        self,
        agg_rows: list[_AggregatedDungeon] | None = None,
        plan_fp: str | None = None,
    ) -> None:
        summary = self._last_summary or PlanCalculationSummary()
        report = self._progress_report
        rows = agg_rows if agg_rows is not None else (self._last_agg_rows or aggregate_plan_entries(summary))
        daily = max(1, int(self._config.daily_stamina if self._config else 240))

        if not rows:
            self.plan_progress_strip.set_progress(
                state='empty',
                ratio=0.0,
                detail='导入快照并勾选培养目标后显示执行进度',
            )
            return
        if not report.is_tracked:
            if not self._is_plan_synced_with_written(summary, plan_fp=plan_fp):
                if (
                    self._state.managed_charge_plan_ids
                    or self._state.managed_notorious_hunt_ids
                    or self._state.written_charge_plan_ids
                    or self._state.written_notorious_hunt_ids
                    or self._state.last_written_plan_hash
                    or self._state.last_written_snapshot_at
                ):
                    detail = '当前快照或核算方案已变更且尚未写入，写入计划后按新方案显示执行进度'
                else:
                    detail = '尚未写入计划，写入后可在此查看一条龙执行进度'
            elif report.all_skipped:
                detail = f'当前全部 {report.skipped_entries} 条关卡暂未在 OneDragon 副本库收录，写入时已跳过'
            elif report.missing_entries > 0:
                detail = (
                    f'已写入的 {report.missing_entries} 条托管计划均已从一条龙移除或改配目标副本，'
                    '重新写入后可恢复执行进度追踪'
                )
            elif (
                self._state.managed_charge_plan_ids
                or self._state.managed_notorious_hunt_ids
                or self._state.written_charge_plan_ids
                or self._state.written_notorious_hunt_ids
            ):
                detail = '未在一条龙中找到已写入的托管计划，重新写入后可查看执行进度'
            else:
                detail = '尚未写入计划，写入后可在此查看一条龙执行进度'
            self.plan_progress_strip.set_progress(state='empty', ratio=0.0, detail=detail)
            return

        total = report.total_runs
        executed = min(report.executed_runs, total)
        tracked_count = 0
        completed_items = 0
        for row in rows:
            ex, pl, tracked = self._row_progress_values(row)
            if tracked:
                tracked_count += 1
                if pl > 0 and ex >= pl:
                    completed_items += 1
        total_items = tracked_count if tracked_count > 0 else len(rows)

        note_parts: list[str] = []
        if report.skipped_entries > 0:
            note_parts.append(f'跳过未收录 {report.skipped_entries} 条')
        if report.missing_entries > 0:
            note_parts.append(f'已移除 {report.missing_entries} 条')
        extra_note = f' · {"，".join(note_parts)}' if note_parts else ''

        if total <= 0:
            self.plan_progress_strip.set_progress(
                state='empty',
                ratio=0.0,
                detail='当前没有需要执行的刷本计划',
            )
            return

        if executed <= 0:
            eff_stamina = report.effective_total_stamina
            stamina_txt = f'{eff_stamina:,} 电量' if eff_stamina > 0 else '无需电量'
            detail = f'已写入 {total_items} 项 · 共 {total} 场 / {stamina_txt} · 尚未开始执行{extra_note}'
            tooltip = f'{detail}\n{self._progress_loop_hint}' if self._progress_loop_hint else detail
            self.plan_progress_strip.set_progress(
                state='pending',
                ratio=0.0,
                detail=detail,
                tooltip=tooltip,
            )
        elif executed >= total:
            detail = f'已执行 {executed}/{total} 场 · {total_items} 项全部完成{extra_note} · 可导入最新快照重新规划'
            tooltip = f'{detail}\n{self._progress_loop_hint}' if self._progress_loop_hint else detail
            self.plan_progress_strip.set_progress(
                state='done',
                ratio=1.0,
                detail=detail,
                tooltip=tooltip,
            )
        else:
            remaining_stamina = report.remaining_stamina
            detail = f'已执行 {executed}/{total} 场 · 完成 {completed_items}/{total_items} 项'
            if remaining_stamina > 0:
                detail += f' · 剩余电量 {remaining_stamina:,}（约 {remaining_stamina / daily:.1f} 天）'
            else:
                detail += f' · 剩余 {total - executed} 场'
            detail += extra_note
            tooltip = f'{detail}\n{self._progress_loop_hint}' if self._progress_loop_hint else detail
            self.plan_progress_strip.set_progress(
                state='running',
                ratio=executed / total,
                detail=detail,
                tooltip=tooltip,
            )

    def _refresh_live_progress(self, *, force: bool = False) -> None:
        """读取实时计划配置并在进度变化（或强制刷新）时更新总览条与刷本计划表格。"""
        if self._loading_ui:
            return
        if self._has_external_state_or_snapshot_change():
            self._load_config_and_state()
            return
        if self._last_summary is None:
            return
        summary = self._last_summary
        plan_fp = self._last_plan_fingerprint or compute_plan_fingerprint(summary)
        report = self._compute_progress_report(plan_fp=plan_fp)
        sig = (report.signature(), plan_fp, self._progress_loop_hint)
        if not force and sig == self._progress_signature:
            return
        self._progress_report = report
        self._progress_signature = sig
        self._update_progress_strip(agg_rows=self._last_agg_rows, plan_fp=plan_fp)
        scroll = self.plan_table.verticalScrollBar().value()
        outer = self._outer_scroll_area()
        outer_scroll = outer.verticalScrollBar().value() if outer is not None else 0
        self._render_plan_table(agg_rows=self._last_agg_rows)
        self.plan_table.verticalScrollBar().setValue(min(scroll, self.plan_table.verticalScrollBar().maximum()))
        if outer is not None:
            outer.verticalScrollBar().setValue(min(outer_scroll, outer.verticalScrollBar().maximum()))

    def _on_pivot_item_changed(self, key: str) -> None:
        if key == 'plans' and not self._loading_ui and self._last_summary is not None:
            self._refresh_live_progress()

    def _on_refresh_progress_clicked(self) -> None:
        self._refresh_live_progress(force=True)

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

    def _on_open_userscript_guide(self) -> None:
        dlg = UserscriptGuideDialog(parent=self.window())
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()

    def _on_open_import_dialog(self) -> None:
        idx = self.ctx.current_instance_idx
        store = self._get_store()
        last_json = store.load_snapshot_raw_text(idx)
        last_summary = self.status_badge.text() if self._snapshot is not None else ''
        dlg = SnapshotImportDialog(
            parent=self.window(),
            last_json=last_json,
            last_summary=last_summary,
            on_open_guide=self._on_open_userscript_guide,
        )
        try:
            if dlg.exec() and dlg.parsed_snapshot is not None:
                self.import_snapshot(dlg.parsed_snapshot)
        finally:
            dlg.deleteLater()

    def _make_default_target(self, av, *, enabled: bool = False) -> CultivateTarget:
        target = CultivateTarget(
            avatar_id=av.avatar_id,
            avatar_name=av.name,
            enabled=enabled,
            target_level=60,
            include_weapon=True,
            target_weapon_id=None,
            target_weapon_name='',
            target_weapon_level=60,
        )
        if self._current_default_target_preset() == DefaultTargetPreset.OFFICIAL_RECOMMENDED:
            rec_skills = resolve_recommended_target_skills(
                av, strip_mindscape_bonus=self._state.strip_mindscape_bonus
            )
            if rec_skills is not None:
                target.target_skills = rec_skills
        return target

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
        if not self._state.priority_avatar_ids and snapshot.selected_avatar_ids:
            seed_ids = [*snapshot.selected_avatar_ids, *(t.avatar_id for t in synced)]
            self._state.ensure_priority_order(seed_ids)
        else:
            self._state.ensure_priority_order([t.avatar_id for t in synced])

    def import_snapshot(self, snapshot: CultivateSnapshot) -> None:
        """保存并激活导入的快照；运行时叠加内置静态游戏库（实采 > 内置），同步全部代理人并立即离线核算。"""
        idx = self.ctx.current_instance_idx
        store = self._get_store()
        enriched = self._catalog.enrich_snapshot(snapshot)
        self._snapshot = enriched
        self._snapshot_load_error = ''
        save_error = ''
        try:
            store.save_snapshot(idx, snapshot)
        except OSError as exc:
            save_error = f'快照文件写入失败（重启后可能无法自动恢复）：{exc}'

        if enriched.role is not None:
            self._state.set_game_role(enriched.role)
        self._state.last_sync_at = enriched.exported_at

        if enriched.weapon_policy in (m.value for m in WeaponPlanPolicy):
            self._loading_ui = True
            self._set_combo_by_data(self.weapon_policy_combo, enriched.weapon_policy)
            self._set_combo_by_data(self.weapon_policy_quick_combo, enriched.weapon_policy)
            self._loading_ui = False
            if self._config is not None:
                self._config.weapon_policy = enriched.weapon_policy

        self._sync_external_written_metadata(idx)
        self._sync_targets_from_snapshot(enriched)
        try:
            store.save(idx, self._state)
        except OSError as exc:
            if not save_error:
                save_error = f'插件状态文件写入失败（重启后可能无法自动恢复）：{exc}'

        self._loaded_instance_idx = idx
        self._loaded_snapshot_stamp = store.snapshot_stamp(idx)
        self._loaded_state_stamp = store.state_stamp(idx)

        self._refresh_snapshot_banner()
        self._refresh_active_target_view(preserve_scroll=False)
        self.recalculate_from_snapshot()
        unlocked_cnt = sum(1 for a in snapshot.avatars if a.unlocked)
        if save_error:
            self._snapshot_load_error = save_error
            self._refresh_notice_banner()
            self._notify_error(save_error)
        else:
            self._notify_success(
                f'快照导入完成：已加载 {unlocked_cnt} 位已拥有代理人（总计 {len(snapshot.avatars)} 位）与 {len(snapshot.inventory_by_name)} 项背包库存。'
            )

    # ─── 顺位队列管理与工作台交互 ─────────────────────────────

    def _enabled_rank_map(self) -> dict[int, int]:
        self._state.ensure_priority_order()
        return {
            target.avatar_id: rank
            for rank, target in enumerate(self._state.ordered_enabled_targets(), start=1)
        }

    def _describe_agent_brief(self, target: CultivateTarget, av: Any, resolved_wp: Any) -> str:
        """生成简洁单行培养目标摘要，供顺位卡片与刷本计划分组头共用。"""
        if av is None:
            return f'目标 Lv.{target.target_level}'

        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        if is_target_fulfilled(
            av,
            target,
            weapon_catalog=weapon_catalog,
            weapon_policy=policy,
            strip_mindscape_bonus=strip_bonus,
        ):
            return '当前目标已全部达标（不消耗电量）'

        parts: list[str] = []
        if av.unlocked:
            cap = avatar_level_cap(av.promotes)
            if av.level < target.target_level:
                parts.append(f'Lv.{av.level}/{cap} → {target.target_level}')
            else:
                parts.append(f'Lv.{av.level}')
        else:
            parts.append(f'Lv.1 → {target.target_level}')

        core_cur_num = av.skills.get(SkillType.CORE.value, 1) if av.unlocked else 1
        core_tgt_num = int(target.target_skills.get(SkillType.CORE.value, 7))
        if core_cur_num < core_tgt_num:
            c_cur = CORE_SKILL_LABELS.get(core_cur_num, '0')
            c_tgt = CORE_SKILL_LABELS.get(core_tgt_num, 'F')
            parts.append(f'核心 {c_cur}→{c_tgt}')

        base_skills = get_agent_base_skills(av, strip_mindscape_bonus=strip_bonus)
        cur_list = [base_skills.get(st, 1) for st in NORMAL_SKILL_TYPES]
        tgt_list = [int(target.target_skills.get(st, 1)) for st in NORMAL_SKILL_TYPES]
        if any(c < tg for c, tg in zip(cur_list, tgt_list, strict=True)):
            tgt_str = str(tgt_list[0]) if len(set(tgt_list)) == 1 else '/'.join(str(x) for x in tgt_list)
            parts.append(f'技能 {"/".join(str(x) for x in cur_list)} → {tgt_str}')

        if (
            resolved_wp is not None
            and resolved_wp.weapon_id is not None
            and resolved_wp.current_level < target.target_weapon_level
        ):
            parts.append(f'{resolved_wp.name} Lv.{resolved_wp.current_level}→{target.target_weapon_level}')

        return ' · '.join(parts)

    def _refresh_priority_summary_strip(self) -> None:
        supported = self._supports_priority_order()
        self.priority_summary_strip.setVisible(supported)
        if not supported:
            return

        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus

        self._state.ensure_priority_order()
        ordered = self._state.ordered_enabled_targets()
        seq_items: list[tuple[int, str, bool]] = []
        for rank, target in enumerate(ordered, start=1):
            av = av_map.get(target.avatar_id)
            name = target.avatar_name or (av.name if av else f'代理人#{target.avatar_id}')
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
            seq_items.append((rank, name, fulfilled))

        self.priority_summary_strip.set_sequence(
            seq_items,
            in_workbench=self._is_priority_workbench_active(),
        )

    def _sync_target_table_rank_badges(self) -> None:
        supported = self._supports_priority_order()
        rank_map = self._enabled_rank_map() if supported else {}
        for tidx, handle in self._target_row_handles.items():
            if 0 <= tidx < len(self._state.targets):
                target = self._state.targets[tidx]
                handle.agent_cell.set_rank(
                    rank_map.get(target.avatar_id) if (supported and target.enabled) else None
                )

    def _clear_priority_workbench_items(self) -> None:
        for card in self._priority_cards:
            card.hide()
        self._priority_cards.clear()
        self._priority_visible_ids.clear()
        if self.priority_drag_list is not None:
            for item in list(getattr(self.priority_drag_list, '_items', [])):
                item.hide()
                item.setParent(None)
            self.priority_drag_list.clear()
            self.priority_drag_list.setFixedHeight(0)
        elif self._priority_fallback_layout is not None:  # pragma: no cover
            while self._priority_fallback_layout.count():
                item = self._priority_fallback_layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

    def _refresh_priority_workbench(self, *, preserve_scroll: bool = True) -> None:
        scroll_val = self.priority_scroll_area.verticalScrollBar().value() if preserve_scroll else 0
        self._clear_priority_workbench_items()

        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        policy = self._current_weapon_policy()
        strip_bonus = self._state.strip_mindscape_bonus
        kw = self.target_search_edit.text().strip().lower()

        self._state.ensure_priority_order()
        ordered = self._state.ordered_enabled_targets()
        visible: list[tuple[int, CultivateTarget, Any, bool, Any]] = []
        for rank, target in enumerate(ordered, start=1):
            av = av_map.get(target.avatar_id)
            resolved_wp = (
                resolve_effective_weapon(av, target, weapon_catalog=weapon_catalog, weapon_policy=policy)
                if av is not None
                else None
            )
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
            visible.append((rank, target, av, fulfilled, resolved_wp))

        self._update_target_counters_and_pills()
        self._refresh_priority_summary_strip()

        if not visible:
            if kw and ordered:
                self.priority_empty_label.setText('未找到匹配的已勾选代理人，请清空搜索词后查看完整顺位列表。')
            else:
                self.priority_empty_label.setText('当前没有已勾选的代理人，请点击「返回目标列表」勾选培养目标后再调整顺位。')
            self.priority_empty_label.setVisible(True)
            if self.priority_drag_list is not None:
                self.priority_drag_list.setVisible(False)
            return

        self.priority_empty_label.setVisible(False)
        if self.priority_drag_list is not None:
            self.priority_drag_list.setVisible(True)

        total_vis = len(visible)
        for pos, (_global_rank, target, av, fulfilled, resolved_wp) in enumerate(visible):
            rarity = av.rarity if av and av.rarity else '?'
            name = target.avatar_name or (av.name if av else f'代理人#{target.avatar_id}')
            if av and av.unlocked:
                sub_tag = f'{av.rank}影'
            elif av:
                sub_tag = '预告' if av.is_teaser else '未拥有'
            else:
                sub_tag = ''
            brief = self._describe_agent_brief(target, av, resolved_wp)
            card = PriorityAgentCard(
                avatar_id=target.avatar_id,
                rank=pos + 1,
                total_count=total_vis,
                rarity=rarity,
                name=name,
                sub_tag=sub_tag,
                progress_text=brief,
                fulfilled=fulfilled,
                tooltip=f'{name} · {brief}',
            )
            card.move_top_requested.connect(lambda aid: self._move_priority_agent(aid, 'top'))
            card.move_up_requested.connect(lambda aid: self._move_priority_agent(aid, 'up'))
            card.move_down_requested.connect(lambda aid: self._move_priority_agent(aid, 'down'))
            card.edit_requested.connect(self._on_edit_target_by_avatar_id)
            self._priority_cards.append(card)
            self._priority_visible_ids.append(target.avatar_id)

            if self.priority_drag_list is not None and DraggableListItem is not None:
                drag_item = _PriorityDraggableItem(
                    avatar_id=target.avatar_id,
                    index=pos,
                    card=card,
                    parent=self.priority_drag_list,
                )
                self.priority_drag_list.add_list_item(drag_item)
            elif self._priority_fallback_layout is not None:  # pragma: no cover
                self._priority_fallback_layout.addWidget(card)

        if self.priority_drag_list is not None:
            # 每条 56px + 2px 间距 + 顶部/底部留白，显式固定总高以确保 QScrollArea 正常滚动且不压扁卡片
            total_h = total_vis * 56 + max(0, total_vis - 1) * 2 + 8
            self.priority_drag_list.setFixedHeight(total_h)
            self._priority_list_container.adjustSize()

        if preserve_scroll:
            sb = self.priority_scroll_area.verticalScrollBar()
            sb.setValue(min(scroll_val, sb.maximum()))

    def _apply_visible_priority_order(self, new_visible_ids: list[int]) -> None:
        """将可见子集的新顺位写回 `priority_avatar_ids` 对应槽位，完整保留未勾选或隐藏角色原顺位。"""
        self._state.ensure_priority_order()
        ordered_unique: list[int] = []
        seen: set[int] = set()
        for raw in new_visible_ids:
            aid = int(raw)
            if aid not in seen:
                seen.add(aid)
                ordered_unique.append(aid)

        if not ordered_unique:
            return

        current = list(self._state.priority_avatar_ids)
        for aid in ordered_unique:
            if aid not in current:
                current.append(aid)

        slots = [idx for idx, aid in enumerate(current) if aid in seen]
        for slot_idx, aid in zip(slots, ordered_unique, strict=True):
            current[slot_idx] = aid

        self._state.priority_avatar_ids = current
        self._save_state()

    def _on_priority_drag_order_changed(self, new_data_list: list[Any]) -> None:
        """响应 DraggableList 拖拽排程完成信号：原地更新卡片编号并立即持久化与重算。"""
        new_ids: list[int] = []
        for raw in new_data_list:
            try:
                new_ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        if not new_ids:
            return

        self._apply_visible_priority_order(new_ids)
        self._priority_visible_ids = list(new_ids)

        card_by_id = {c.avatar_id: c for c in self._priority_cards}
        reordered_cards = [card_by_id[aid] for aid in new_ids if aid in card_by_id]
        self._priority_cards = reordered_cards
        total = len(reordered_cards)
        for idx, card in enumerate(reordered_cards):
            card.update_position(idx + 1, total)

        self._refresh_priority_summary_strip()
        self._sync_target_table_rank_badges()
        self.recalculate_from_snapshot()

    def _move_priority_agent(self, avatar_id: int, action: str) -> None:
        """通过置顶 / 上移 / 下移按钮调整代理人顺位，并立即保存与重算。"""
        base_ids = (
            list(self._priority_visible_ids)
            if self._priority_visible_ids
            else [t.avatar_id for t in self._state.ordered_enabled_targets()]
        )
        if avatar_id not in base_ids:
            return
        idx = base_ids.index(avatar_id)
        if action == 'top':
            if idx == 0:
                return
            base_ids.pop(idx)
            base_ids.insert(0, avatar_id)
        elif action == 'up':
            if idx <= 0:
                return
            base_ids[idx - 1], base_ids[idx] = base_ids[idx], base_ids[idx - 1]
        elif action == 'down':
            if idx >= len(base_ids) - 1:
                return
            base_ids[idx + 1], base_ids[idx] = base_ids[idx], base_ids[idx + 1]
        else:
            return

        self._apply_visible_priority_order(base_ids)
        self._refresh_priority_workbench(preserve_scroll=True)
        self._sync_target_table_rank_badges()
        self.recalculate_from_snapshot()

    def _on_reset_priority_order(self) -> None:
        default_ids = [t.avatar_id for t in self._state.targets]
        self._state.reset_priority_order(default_ids)
        self._save_state()
        self._refresh_active_target_view(preserve_scroll=False)
        self.recalculate_from_snapshot()
        self._notify_success('已重置为默认培养顺位。')

    def _on_toggle_priority_workbench(self) -> None:
        if self._is_priority_workbench_active():
            self._on_exit_priority_workbench()
        else:
            self._on_target_filter_clicked('enabled')

    def _on_exit_priority_workbench(self) -> None:
        target_key = self._last_non_priority_filter if self._last_non_priority_filter != 'enabled' else 'owned'
        self._on_target_filter_clicked(target_key)

    def _on_edit_target_by_avatar_id(self, avatar_id: int) -> None:
        for idx, target in enumerate(self._state.targets):
            if target.avatar_id == avatar_id:
                self._on_edit_target(idx)
                return

    def _refresh_active_target_view(self, *, preserve_scroll: bool = True) -> None:
        in_workbench = self._is_priority_workbench_active()
        self.target_view_stack.setCurrentIndex(1 if in_workbench else 0)
        if in_workbench:
            self._refresh_priority_workbench(preserve_scroll=preserve_scroll)
        else:
            self._refresh_target_table(preserve_scroll=preserve_scroll)
            self._refresh_priority_summary_strip()

    def _on_target_search_changed(self, _text: str = '') -> None:
        self._refresh_active_target_view(preserve_scroll=False)

    # ─── 快捷勾选、视图筛选与目标配置 ─────────────────────────

    def _on_target_filter_clicked(self, key: str) -> None:
        if key != 'enabled':
            self._last_non_priority_filter = key
        self._target_filter_key = key
        for k, pill in self.target_filter_pills.items():
            pill.setChecked(k == key)
        self._refresh_active_target_view(preserve_scroll=False)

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

        self._state.ensure_priority_order()
        self._save_state()

        table_scroll, outer_scroll = self._capture_scroll_state()
        if self._is_priority_workbench_active():
            self._refresh_priority_workbench(preserve_scroll=False)
        elif self._target_filter_key == 'enabled':
            self._refresh_target_table(preserve_scroll=True)
            self._refresh_priority_summary_strip()
        else:
            for tidx, handle in self._target_row_handles.items():
                if 0 <= tidx < len(self._state.targets):
                    enabled = self._state.targets[tidx].enabled
                    handle.checkbox.blockSignals(True)
                    handle.checkbox.setChecked(enabled)
                    handle.checkbox.blockSignals(False)
                    handle.apply_muted(not enabled)
            self._sync_target_table_rank_badges()
            self._update_target_counters_and_pills()
            self._refresh_priority_summary_strip()

        self.recalculate_from_snapshot()
        if not self._is_priority_workbench_active():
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
        self._save_state()
        self._refresh_active_target_view(preserve_scroll=True)
        self.recalculate_from_snapshot()
        self._notify_success(f'已将预设应用于 {affected} 位已勾选的代理人。')

    def _batch_apply_official_recommended(self) -> None:
        if self._snapshot is None:
            self._notify_warning('请先导入浏览器采集的快照 JSON。')
            return
        av_map = {a.avatar_id: a for a in self._snapshot.avatars}
        enabled_targets = [t for t in self._state.targets if t.enabled]
        if not enabled_targets:
            self._notify_warning('当前没有已勾选的代理人。')
            return
        applied = 0
        skipped = 0
        for t in enabled_targets:
            av = av_map.get(t.avatar_id)
            if av is None:
                skipped += 1
                continue
            rec_skills = resolve_recommended_target_skills(
                av, strip_mindscape_bonus=self._state.strip_mindscape_bonus
            )
            if rec_skills is None:
                skipped += 1
                continue
            t.target_level = 60
            t.target_skills = rec_skills
            t.target_weapon_level = 60
            applied += 1
        if applied == 0:
            self._notify_warning(
                '当前快照不包含所选代理人的官网推荐技能数据，请更新采集脚本至 v0.5.1 并重新采集导入。'
            )
            return
        self._save_state()
        self._refresh_active_target_view(preserve_scroll=True)
        self.recalculate_from_snapshot()
        if skipped > 0:
            self._notify_success(
                f'已为 {applied} 位代理人套用官网推荐目标（另有 {skipped} 位暂无推荐数据，保留原目标）。'
            )
        else:
            self._notify_success(f'已为 {applied} 位已勾选的代理人套用官网推荐目标。')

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
            mapped_avatar_ids=self._snapshot.complete_mapped_avatar_ids,
            weapon_policy=self._current_weapon_policy(),
            strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            parent=self.window(),
        )
        if dlg.exec():
            self._state.targets[target_idx] = dlg.build_target()
            self._state.ensure_priority_order()
            self._save_state()
            self._refresh_active_target_view(preserve_scroll=True)
            self.recalculate_from_snapshot()

    def _on_toggle_target_enabled(self, target_idx: int, checked: bool) -> None:
        if not (0 <= target_idx < len(self._state.targets)):
            return
        table_scroll, outer_scroll = self._capture_scroll_state()

        self._state.targets[target_idx].enabled = checked
        self._state.ensure_priority_order()
        self._save_state()

        # 仅当当前筛选视图为「已勾选」且取消勾选时该行才会被隐藏，其余场景原地刷新绝不重建表格
        if self._is_priority_workbench_active():
            self._refresh_priority_workbench(preserve_scroll=True)
        elif self._target_filter_key == 'enabled' and not checked:
            self._refresh_target_table(preserve_scroll=True)
            self._refresh_priority_summary_strip()
        else:
            handle = self._target_row_handles.get(target_idx)
            if handle is not None:
                handle.apply_muted(not checked)
            self._sync_target_table_rank_badges()
            self._update_target_counters_and_pills()
            self._refresh_priority_summary_strip()

        self.recalculate_from_snapshot()
        if not self._is_priority_workbench_active():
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
        mapped_ids = self._snapshot.complete_mapped_avatar_ids if self._snapshot else set()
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

        rank_map = self._enabled_rank_map() if self._supports_priority_order() else {}

        self._target_row_handles.clear()
        self.target_table.setUpdatesEnabled(False)
        try:
            self.target_table.clearContents()
            self.target_table.setRowCount(0)
            self.target_table.setRowCount(len(visible_rows))

            for r, (real_idx, target, av, fulfilled, resolved_wp) in enumerate(visible_rows):
                muted = not target.enabled
                self.target_table.setRowHeight(r, 44)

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
                    if bm.is_complete:
                        boss_tip = f'核心材料：{bm.expert_name} / {bm.weekly_name}'
                    else:
                        boss_tip = (
                            f'部分核心映射：{bm.expert_name or "未知"} / '
                            f'{bm.weekly_name or "未知"}（信息不完整，请在采集器中重新采集）'
                        )
                else:
                    boss_tip = '当前快照未采集该代理人的核心材料映射'
                agent_cell = AgentNameCell(
                    rarity=rarity,
                    name=name,
                    sub_tag=sub_tag,
                    fulfilled=fulfilled,
                    muted=muted,
                    tooltip=boss_tip,
                    rank_order=rank_map.get(target.avatar_id),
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
                    core_tip = '该代理人需升级核心技，但快照未包含完整核心材料映射；请在浏览器采集器中重新采集（未拥有角色请先在「未拥有」中加选）。'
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
                if av is not None and av.recommended_skills:
                    rec_line = format_recommended_skills_summary(av)
                    if rec_line:
                        plan_label = av.recommended_plan_name or '官网养成方案'
                        sk_tip += f'\n官网方案（{plan_label}）：{rec_line}'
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
                edit_btn.setFixedSize(82, 28)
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
        self._state.ensure_priority_order()
        ordered_targets = self._state.ordered_enabled_targets()
        opts = self._config.to_planner_options() if self._config else PlannerOptions()
        registry = MaterialDungeonRegistry(custom_override_file=self._get_store().custom_material_map_file)
        summary = plan_from_snapshot(
            snapshot=self._snapshot,
            targets=ordered_targets,
            options=opts,
            strip_mindscape_bonus=self._state.strip_mindscape_bonus,
            registry=registry,
        )
        self.render_summary(summary)

    def _is_onedragon_daily_reset_enabled(self, charge_cfg: Any = None) -> bool:
        """只读检测 OneDragon 体力计划是否开启了「每日重置」。"""
        cfg = charge_cfg
        if cfg is None:
            try:
                cfg = self.ctx.run_context.get_config(
                    app_id='charge_plan',
                    instance_idx=self.ctx.current_instance_idx,
                    group_id=DEFAULT_GROUP_ID,
                )
            except Exception:  # noqa: BLE001 - 宿主 ApplicationRunContext 在应用未注册时抛出裸 Exception
                return False
        return bool(getattr(cfg, 'daily_reset_plan_times', False))

    def _refresh_notice_banner(self, *, charge_cfg: Any = None) -> None:
        summary = self._last_summary or PlanCalculationSummary()
        notice_lines: list[str] = []
        if self._snapshot_load_error:
            notice_lines.append(self._snapshot_load_error)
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

        cp_cnt = len(summary.charge_plan_entries)
        if cp_cnt > CHARGE_PLAN_SOFT_LIMIT:
            if summary.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT:
                notice_lines.append(
                    f'当前体力计划共生成 {cp_cnt} 条（超过 {CHARGE_PLAN_SOFT_LIMIT} 条），写入后 OneDragon 体力计划页卡片较多。'
                    '可在「核算与写入设置」中切换「丁尼与经验全局沉底」，或暂取消勾选靠后代理人分批推进（取消勾选不会丢失已排顺位）。'
                )
            elif summary.schedule_mode == PlanScheduleMode.PHASE:
                notice_lines.append(
                    f'当前体力计划共生成 {cp_cnt} 条（超过 {CHARGE_PLAN_SOFT_LIMIT} 条），写入后 OneDragon 体力计划页卡片较多。'
                    '可在「核算与写入设置」中调整阶段顺序、阶段丁尼或模拟室拆卡策略以减少条目。'
                )
            else:
                notice_lines.append(
                    f'当前体力计划共生成 {cp_cnt} 条（超过 {CHARGE_PLAN_SOFT_LIMIT} 条），写入后 OneDragon 体力计划页卡片较多，建议按需分批勾选代理人。'
                )

        self._daily_reset_warning_active = cp_cnt > 0 and self._is_onedragon_daily_reset_enabled(charge_cfg)
        if self._daily_reset_warning_active:
            notice_lines.append(
                '检测到 OneDragon「体力计划」已开启「每日重置」，跨日多角色计划可能于次日清零已运行次数并重复执行首项，建议前往体力计划页关闭该选项。'
            )

        self.notice_banner.set_lines(notice_lines)

    def render_summary(self, summary: PlanCalculationSummary) -> None:
        self._last_summary = summary
        agg_rows = aggregate_plan_entries(summary)
        plan_fp = compute_plan_fingerprint(summary)
        self._last_agg_rows = agg_rows
        self._last_plan_fingerprint = plan_fp
        self._progress_report = self._compute_progress_report(plan_fp=plan_fp)
        self._progress_signature = (self._progress_report.signature(), plan_fp, self._progress_loop_hint)
        cp_entries = summary.charge_plan_entries
        nh_entries = summary.notorious_hunt_entries
        cp_cnt = len(cp_entries)
        nh_cnt = len(nh_entries)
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
        deep_runs = sum(entry.plan_times for entry in cp_entries if entry.category_name == '恶名狩猎')
        hunt_detail = '暂无周本缺口'
        if nh_runs:
            policy = f'含追猎 {deep_runs} 场' if deep_runs else '按周免费刷取'
            hunt_detail = f'共需 {nh_runs} 场 · {policy}'
        self.kpi_hunt.set_value(f'{nh_cnt} 条', hunt_detail)

        # 刷新分段导航徽标
        if 'plans' in self.pivot.items:
            self.pivot.items['plans'].setText(f'刷本计划 ({len(agg_rows)})')
        lack_cnt = sum(1 for m in summary.material_lines if m.lack > 0)
        if 'materials' in self.pivot.items:
            self.pivot.items['materials'].setText(f'材料缺口 ({lack_cnt})')

        can_write = (cp_cnt + nh_cnt) > 0
        self.write_plan_btn.setEnabled(can_write)
        self.plan_write_mirror_btn.setEnabled(can_write)

        self._refresh_notice_banner()
        self._update_progress_strip(agg_rows=agg_rows, plan_fp=plan_fp)
        self._render_plan_table(agg_rows=agg_rows)
        self._refresh_plan_meta(agg_rows=agg_rows)
        self._render_material_table()

    # ─── 按养成阶段：阶段摘要与分组头 ─────────────────────────

    def _phase_stage_status_badge(
        self,
        stage: AgentPlanStage,
        stage_rows: list[_AggregatedDungeon],
    ) -> tuple[str, str]:
        """阶段表格分组头右侧状态徽章：区分无需培养 / 材料已齐 / 待刷取 / 数据不完整等。"""
        has_entries = any(r.total_runs > 0 for r in stage_rows)
        if stage.missing_agents:
            return '数据不完整', 'amber'
        if stage.unplanned_note:
            return ('部分资源未纳入', 'amber') if has_entries else (stage.unplanned_note, 'amber')
        if has_entries:
            return '', 'muted'
        if stage.agent_count == 0:
            return '无需培养', 'muted'
        if (
            stage.deferred_denny_lack > 0
            and self._current_phase_denny_priority() == PhaseDennyPriority.DENNY_GLOBAL_LAST
        ):
            return '丁尼已排至末尾', 'amber'
        return '材料已齐', 'green'

    def _phase_progress_warning(self, refs: list[tuple[str, int]]) -> str:
        all_skipped = bool(refs)
        for target_plan, index in refs:
            progress = self._progress_report.entry_progress(target_plan, index)
            all_skipped = all_skipped and progress.skipped
            if not progress.matched and not progress.skipped and progress.plan_id:
                return '进度未匹配'
        return '已跳过' if all_skipped else ''

    def _phase_overview_status(
        self,
        stage: AgentPlanStage,
        stage_rows: list[_AggregatedDungeon],
    ) -> tuple[str, str]:
        """阶段总览条每行右侧状态（含执行进度）。"""
        has_entries = any(r.total_runs > 0 for r in stage_rows)
        if has_entries:
            stage_refs = [ref for row in stage_rows for ref in row.entry_refs]
            warning = self._phase_progress_warning(stage_refs)
            executed, planned, tracked = self._progress_report.sum_refs(
                stage_refs, dedup_deep_pursuit=True,
            )
            if warning:
                base_text, base_tone = warning, 'amber'
            elif tracked and planned > 0:
                if executed >= planned:
                    base_text, base_tone = '已完成', 'green'
                elif executed > 0:
                    base_text, base_tone = f'已执行 {executed}/{planned} 场', 'blue'
                else:
                    base_text, base_tone = f'待刷取（0/{planned} 场）', 'blue'
            else:
                base_text, base_tone = '待刷取', 'blue'
            if stage.missing_agents:
                return f'{base_text} · 数据不完整', 'amber'
            if stage.unplanned_note:
                return f'{base_text} · 部分未纳入', 'amber'
            return base_text, base_tone
        if stage.missing_agents:
            return '数据不完整', 'amber'
        if stage.unplanned_note:
            return ('部分资源未纳入', 'amber')
        if stage.agent_count == 0:
            return '无需培养', 'muted'
        if (
            stage.deferred_denny_lack > 0
            and self._current_phase_denny_priority() == PhaseDennyPriority.DENNY_GLOBAL_LAST
        ):
            return '丁尼已排至末尾', 'amber'
        return '材料已齐', 'green'

    def _refresh_phase_strip(
        self,
        summary: PlanCalculationSummary,
        all_agg: list[_AggregatedDungeon],
    ) -> None:
        if summary.schedule_mode != PlanScheduleMode.PHASE or not summary.agent_stages:
            self.plan_phase_strip.setVisible(False)
            return
        rows_by_stage: dict[str, list[_AggregatedDungeon]] = {}
        seg_to_phase = {seg.stage_key: seg.phase_key for seg in summary.phase_avatar_stages}
        for row in all_agg:
            key = row.stage_key
            phase_group = key if key in PHASE_LABELS else seg_to_phase.get(key, key)
            rows_by_stage.setdefault(phase_group, []).append(row)
        daily = max(1, int(self._config.daily_stamina if self._config else 240))
        overview_rows: list[tuple[str, str, str, str, str, str]] = []
        for st in summary.agent_stages:
            if st.stage_key == DEFERRED_STAGE_KEY or not st.phase_key:
                continue
            srows = rows_by_stage.get(st.stage_key, [])
            status_text, status_tone = self._phase_overview_status(st, srows)
            glyph = (
                PHASE_ORDER_GLYPHS[st.order - 1]
                if 1 <= st.order <= len(PHASE_ORDER_GLYPHS)
                else f'阶段{st.order}'
            )
            hunt_runs = sum(r.total_runs for r in srows if r.target_plan == 'notorious_hunt')
            if st.total_stamina > 0:
                stamina_txt = f'{st.total_stamina:,} 电量'
            elif hunt_runs > 0:
                stamina_txt = f'免费周本 {hunt_runs} 场'
            else:
                stamina_txt = '0 电量'
            overview_rows.append(
                (
                    glyph,
                    st.stage_label or PHASE_LABELS.get(st.phase_key, ''),
                    f'{st.agent_count} 位',
                    stamina_txt,
                    status_text,
                    status_tone,
                )
            )
        deferred_rows = [r for r in all_agg if r.stage_key == DEFERRED_STAGE_KEY]
        if summary.total_stamina > 0:
            total_txt = (
                f'合计 {summary.total_stamina:,} 电量 · 按每日 {daily} 电量估算约 {summary.estimated_days} 天'
            )
            if deferred_rows:
                total_txt += ' · 含末尾沉底丁尼'
        else:
            total_txt = f'合计 0 电量 · 当前无需额外电量 · 按每日 {daily} 电量估算'
        self.plan_phase_strip.set_phases(overview_rows, total_txt)
        self.plan_phase_strip.setVisible(True)

    def _build_phase_stage_header(
        self,
        stage: AgentPlanStage,
        stage_rows: list[_AggregatedDungeon],
        progress_text: str,
        progress_tone: str,
    ) -> PlanStageHeaderWidget:
        status_text, status_tone = self._phase_stage_status_badge(stage, stage_rows)
        has_entries = any(r.total_runs > 0 for r in stage_rows)
        hunt_runs = sum(r.total_runs for r in stage_rows if r.target_plan == 'notorious_hunt')
        subtitle_parts = [f'{stage.agent_count} 位代理人']
        if stage.missing_agents:
            subtitle_parts.append(f'缺失数据：{"、".join(stage.missing_agents)}')
        elif stage.unplanned_note and not has_entries:
            subtitle_parts.append(stage.unplanned_note)

        if stage.total_stamina > 0:
            metrics_text = f'本段 {stage.total_stamina:,} 电量'
            if hunt_runs > 0:
                metrics_text += f' · 周本共需 {hunt_runs} 场'
            metrics_text += f' · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'blue'
        elif hunt_runs > 0:
            metrics_text = f'仅每周免费周本 {hunt_runs} 场 · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'cyan'
        else:
            metrics_text = f'本段 0 电量 · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'green' if (stage.agent_count > 0 and not stage.missing_agents and not stage.unplanned_note) else 'muted'
        if status_text in ('丁尼已排至末尾', '部分资源未纳入', '数据不完整') and not has_entries:
            accent_tone = 'amber'

        widget = PlanStageHeaderWidget(
            lead_badge=f'阶段{stage.order}',
            lead_tone='blue' if stage.order == 1 else 'cyan',
            title=stage.stage_label or PHASE_LABELS.get(stage.phase_key, f'阶段{stage.order}'),
            subtitle=' · '.join(subtitle_parts),
            status_text=status_text,
            status_tone=status_tone,
            metrics_text=metrics_text,
            accent_tone=accent_tone,
            progress_text=progress_text,
            progress_tone=progress_tone,
        )
        if stage.unplanned_note:
            tooltip = stage.unplanned_note
            if widget.status_badge is not None:
                widget.status_badge.setToolTip(tooltip)
            widget.setToolTip(tooltip)
        return widget

    def _build_phase_avatar_stage_header(
        self,
        stage: AgentPlanStage,
        stage_rows: list[_AggregatedDungeon],
        progress_text: str,
        progress_tone: str,
    ) -> PlanStageHeaderWidget:
        """阶段模式下阶段内按角色顺位的一段（二级分组头）。"""
        has_entries = any(r.total_runs > 0 for r in stage_rows)
        hunt_runs = sum(r.total_runs for r in stage_rows if r.target_plan == 'notorious_hunt')
        phase_lbl = PHASE_LABELS.get(stage.phase_key, f'阶段{stage.order}')
        priority_order = stage.priority_order or stage.order
        subtitle = f'{phase_lbl} · 培养顺位第 {priority_order} 位'

        status_text = ''
        status_tone = 'muted'
        if stage.missing_agents:
            status_text, status_tone = '数据不完整', 'amber'
        elif stage.unplanned_note:
            status_text, status_tone = '部分资源未纳入', 'amber'
        elif not has_entries:
            if (
                stage.deferred_denny_lack > 0
                and self._current_phase_denny_priority() == PhaseDennyPriority.DENNY_GLOBAL_LAST
            ):
                status_text = '丁尼已排至末尾'
                status_tone = 'amber'
            elif stage.hard_material_fulfilled or stage.already_fulfilled:
                status_text = '材料已齐'
                status_tone = 'green'

        if stage.total_stamina > 0:
            metrics_text = f'本段 {stage.total_stamina:,} 电量'
            if hunt_runs > 0:
                metrics_text += f' · 周本共需 {hunt_runs} 场'
            metrics_text += f' · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'blue'
        elif hunt_runs > 0:
            metrics_text = f'仅每周免费周本 {hunt_runs} 场 · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'cyan'
        elif status_text == '丁尼已排至末尾':
            metrics_text = f'硬材料已齐 · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'amber'
        else:
            metrics_text = f'本段 0 电量 · 累计第 {stage.cumulative_days} 天'
            accent_tone = 'green' if (stage.hard_material_fulfilled and not stage.missing_agents and not stage.unplanned_note) else 'muted'
        if status_text in ('丁尼已排至末尾', '部分资源未纳入', '数据不完整') and not has_entries:
            accent_tone = 'amber'

        widget = PlanStageHeaderWidget(
            lead_badge=f'#{priority_order}',
            lead_tone='blue' if priority_order == 1 else 'cyan',
            title=stage.avatar_name or stage.stage_label or f'代理人#{stage.avatar_id}',
            subtitle=subtitle,
            status_text=status_text,
            status_tone=status_tone,
            metrics_text=metrics_text,
            accent_tone=accent_tone,
            progress_text=progress_text,
            progress_tone=progress_tone,
            sub_level=True,
        )
        tip_parts: list[str] = []
        if stage.missing_agents:
            tip_parts.append(f'缺少核心材料映射：{"、".join(stage.missing_agents)}')
        if stage.unplanned_note:
            tip_parts.append(stage.unplanned_note)
        if tip_parts:
            tooltip = '；'.join(tip_parts)
            if widget.status_badge is not None:
                widget.status_badge.setToolTip(tooltip)
            widget.setToolTip(tooltip)
        return widget

    def _build_stage_header_widget(
        self,
        stage_key: str,
        stage_info: AgentPlanStage | None,
        stage_rows: list[_AggregatedDungeon],
        summary: PlanCalculationSummary,
    ) -> PlanStageHeaderWidget:
        daily = max(1, self._config.daily_stamina if self._config else 240)

        stage_refs = [ref for row in stage_rows for ref in row.entry_refs]
        stage_executed, stage_planned, stage_tracked = self._progress_report.sum_refs(
            stage_refs,
            dedup_deep_pursuit=True,
        )
        progress_text = ''
        progress_tone = 'muted'
        if summary.schedule_mode == PlanScheduleMode.PHASE:
            progress_text = self._phase_progress_warning(stage_refs)
        if progress_text:
            progress_tone = 'amber'
        elif stage_tracked and stage_planned > 0:
            if stage_executed >= stage_planned:
                progress_text = '已完成'
                progress_tone = 'green'
            elif stage_executed > 0:
                progress_text = f'{stage_executed}/{stage_planned} 场'
                progress_tone = 'blue'

        if (
            summary.schedule_mode == PlanScheduleMode.PHASE
            and stage_info is not None
            and stage_key != DEFERRED_STAGE_KEY
        ):
            if stage_info.avatar_id > 0:
                return self._build_phase_avatar_stage_header(
                    stage_info, stage_rows, progress_text, progress_tone
                )
            return self._build_phase_stage_header(stage_info, stage_rows, progress_text, progress_tone)

        if stage_key == DEFERRED_STAGE_KEY or stage_info is None:
            stamina = sum(r.total_stamina for r in stage_rows)
            days = round(stamina / daily, 1)
            title = (stage_rows[0].stage_label if stage_rows else '') or '全局沉底 · 通用资源'
            deferred_subtitle = (
                '全部阶段完成后统一刷取'
                if summary.schedule_mode == PlanScheduleMode.PHASE
                else '全部顺位代理人硬材料完成后统一刷取'
            )
            return PlanStageHeaderWidget(
                lead_badge='全局沉底',
                lead_tone='amber',
                title=title,
                subtitle=deferred_subtitle,
                metrics_text=f'本段 {stamina:,} 电量 · 约 {days} 天 · 全部累计 {summary.estimated_days} 天',
                accent_tone='amber',
                progress_text=progress_text,
                progress_tone=progress_tone,
            )

        av_map = {a.avatar_id: a for a in (self._snapshot.avatars if self._snapshot else [])}
        target_map = {t.avatar_id: t for t in self._state.targets}
        av = av_map.get(stage_info.avatar_id)
        target = target_map.get(stage_info.avatar_id)
        weapon_catalog = self._snapshot.weapon_catalog if self._snapshot else {}
        policy = self._current_weapon_policy()
        resolved_wp = (
            resolve_effective_weapon(av, target, weapon_catalog=weapon_catalog, weapon_policy=policy)
            if (av is not None and target is not None)
            else None
        )
        subtitle = self._describe_agent_brief(target, av, resolved_wp) if target is not None else ''

        common_priority = self._current_common_resource_priority()
        inc_denny = self.inc_denny_cb.isChecked()
        inc_agent_exp = self.inc_agent_exp_cb.isChecked()
        inc_weapon_exp = self.inc_weapon_exp_cb.isChecked()

        status_text = ''
        status_tone = 'muted'
        if common_priority == CommonResourcePriority.DENNY_GLOBAL_LAST and inc_denny:
            if stage_info.deferred_denny_lack > 0:
                status_text = f'另需 {_format_denny_short(stage_info.deferred_denny_lack)} 丁尼（已沉底）'
                status_tone = 'amber'
            else:
                status_text = '库存丁尼可直接满足'
                status_tone = 'green'
        elif common_priority == CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST:
            deferred_parts: list[str] = []
            if inc_denny and stage_info.deferred_denny_lack > 0:
                deferred_parts.append(f'丁尼 {_format_denny_short(stage_info.deferred_denny_lack)}')
            if inc_agent_exp and stage_info.deferred_agent_exp_lack > 0:
                deferred_parts.append(f'代理人经验 {_format_exp_short(stage_info.deferred_agent_exp_lack)}')
            if inc_weapon_exp and stage_info.deferred_weapon_exp_lack > 0:
                deferred_parts.append(f'音擎经验 {_format_exp_short(stage_info.deferred_weapon_exp_lack)}')
            if deferred_parts:
                status_text = f'另需 {"、".join(deferred_parts)}（已沉底）'
                status_tone = 'amber'
            elif inc_denny or inc_agent_exp or inc_weapon_exp:
                status_text = '库存丁尼与经验可直接满足'
                status_tone = 'green'

        if not stage_rows and stage_info.hard_material_fulfilled:
            metrics_text = f'硬材料已齐 · 累计第 {stage_info.cumulative_days} 天'
            accent_tone = 'green'
        elif stage_info.total_stamina > 0:
            metrics_text = (
                f'本段 {stage_info.total_stamina:,} 电量 · 约 {stage_info.estimated_days} 天'
                f' · 累计第 {stage_info.cumulative_days} 天'
            )
            accent_tone = 'blue'
        else:
            metrics_text = f'仅每周免费周本 · 累计第 {stage_info.cumulative_days} 天'
            accent_tone = 'cyan'

        return PlanStageHeaderWidget(
            lead_badge=f'#{stage_info.order}',
            lead_tone='blue' if stage_info.order == 1 else 'cyan',
            title=stage_info.avatar_name or f'代理人#{stage_info.avatar_id}',
            subtitle=subtitle,
            status_text=status_text,
            status_tone=status_tone,
            metrics_text=metrics_text,
            accent_tone=accent_tone,
            progress_text=progress_text,
            progress_tone=progress_tone,
        )

    def _render_plan_table(self, agg_rows: list[_AggregatedDungeon] | None = None) -> None:
        summary = self._last_summary or PlanCalculationSummary()
        all_agg = agg_rows if agg_rows is not None else (self._last_agg_rows or aggregate_plan_entries(summary))
        pal = get_palette()
        show_progress_col = self._progress_report.is_tracked or self._progress_report.all_skipped
        self.plan_table.setColumnHidden(4, not show_progress_col)
        if show_progress_col:
            self.plan_table.setColumnWidth(4, 108)
        self._refresh_phase_strip(summary, all_agg)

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

        render_rows: list[tuple[str, Any]] = []
        if summary.schedule_mode in STAGED_SCHEDULE_MODES:
            stage_map = {st.stage_key: st for st in summary.agent_stages}
            phase_header_rows: dict[str, list[_AggregatedDungeon]] = {}
            if summary.schedule_mode == PlanScheduleMode.PHASE:
                stage_map.update({st.stage_key: st for st in summary.phase_avatar_stages})
                for row in all_agg:
                    segment = stage_map.get(row.stage_key)
                    if segment is not None and segment.phase_key:
                        phase_header_rows.setdefault(segment.phase_key, []).append(row)
                        if segment.avatar_id:
                            phase_header_rows.setdefault(segment.stage_key, []).append(row)
            rows_by_stage: dict[str, list[_AggregatedDungeon]] = {}
            stage_order_keys: list[str] = []
            for row in visible:
                if row.stage_key not in rows_by_stage:
                    rows_by_stage[row.stage_key] = []
                    stage_order_keys.append(row.stage_key)
                rows_by_stage[row.stage_key].append(row)

            ordered_display_keys: list[str] = []
            seen_keys: set[str] = set()
            if summary.schedule_mode == PlanScheduleMode.PHASE:
                show_all = self._plan_filter_key == 'all'
                for phase_st in summary.agent_stages:
                    if phase_st.stage_key == DEFERRED_STAGE_KEY:
                        continue
                    phase_segs = [
                        seg
                        for seg in summary.phase_avatar_stages
                        if seg.phase_key == phase_st.phase_key
                    ]
                    visible_segs: list[AgentPlanStage] = []
                    for seg in phase_segs:
                        seg_rows = rows_by_stage.get(seg.stage_key, [])
                        has_deferred_only = (
                            not seg.already_fulfilled
                            and (
                                seg.deferred_denny_lack > 0
                                or seg.deferred_agent_exp_lack > 0
                                or seg.deferred_weapon_exp_lack > 0
                            )
                        )
                        if seg_rows or (show_all and (has_deferred_only or seg.unplanned_note or seg.missing_agents)):
                            visible_segs.append(seg)
                    if show_all or visible_segs:
                        ordered_display_keys.append(phase_st.stage_key)
                        seen_keys.add(phase_st.stage_key)
                    for seg in visible_segs:
                        ordered_display_keys.append(seg.stage_key)
                        seen_keys.add(seg.stage_key)
                for skey in stage_order_keys:
                    if skey not in seen_keys:
                        ordered_display_keys.append(skey)
                        seen_keys.add(skey)
            elif self._plan_filter_key == 'all':
                for st in summary.agent_stages:
                    has_rows = st.stage_key in rows_by_stage
                    has_deferred_only = (
                        not st.already_fulfilled
                        and (
                            st.deferred_denny_lack > 0
                            or st.deferred_agent_exp_lack > 0
                            or st.deferred_weapon_exp_lack > 0
                        )
                    )
                    if has_rows or has_deferred_only:
                        ordered_display_keys.append(st.stage_key)
                        seen_keys.add(st.stage_key)
                for skey in stage_order_keys:
                    if skey not in seen_keys:
                        ordered_display_keys.append(skey)
                        seen_keys.add(skey)
            else:
                # 切换「体力计划 / 恶名狩猎」胶囊时仅展示含可见子项的分组头
                ordered_display_keys = list(stage_order_keys)

            for skey in ordered_display_keys:
                srows = rows_by_stage.get(skey, [])
                stage_info = stage_map.get(skey)
                header_widget = self._build_stage_header_widget(
                    stage_key=skey,
                    stage_info=stage_info,
                    stage_rows=phase_header_rows.get(skey, srows),
                    summary=summary,
                )
                render_rows.append(('header', header_widget))
                for row in srows:
                    render_rows.append(('data', row))
        else:
            render_rows = [('data', row) for row in visible]

        self.plan_table.setUpdatesEnabled(False)
        try:
            self.plan_table.clearSpans()
            self.plan_table.clearContents()
            self.plan_table.setRowCount(0)
            self.plan_table.setRowCount(len(render_rows))

            right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            for r, (kind, payload) in enumerate(render_rows):
                if kind == 'header':
                    self.plan_table.setSpan(r, 0, 1, 6)
                    self.plan_table.setCellWidget(r, 0, payload)
                    self.plan_table.setRowHeight(r, 40)
                    continue

                row: _AggregatedDungeon = payload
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

                # Col 4: 执行进度（按聚合行汇总已执行 / 计划场次；隐藏列时跳过构造单元格控件）
                if show_progress_col:
                    executed_runs, planned_runs, tracked, tip = self._row_progress_detail(row)
                    is_skipped = (not tracked) and self._progress_report.refs_all_skipped(row.entry_refs)
                    is_missing = (not tracked) and (not is_skipped)
                    self.plan_table.setCellWidget(
                        r,
                        4,
                        PlanProgressCell(
                            executed_runs,
                            planned_runs,
                            tracked=tracked,
                            skipped=is_skipped,
                            missing=is_missing,
                            tooltip_override=tip,
                        ),
                    )

                # Col 5: 结构化缺口材料与数量徽章组
                shortfall_cell = ShortfallCellWidget(
                    items=row.shortfall_items,
                    category_name=row.category_name,
                    fallback_text=row.fallback_summary,
                )
                self.plan_table.setCellWidget(r, 5, shortfall_cell)
                self.plan_table.setRowHeight(r, max(56, shortfall_cell.recommended_row_height()))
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

    def _confirm_overwrite_running_plans(self, charge_runs: int, hunt_runs: int) -> bool:
        """旧托管计划已有已运行进度且未更新快照时，弹出二次确认防止误清零进度。"""
        parts: list[str] = []
        if charge_runs > 0:
            parts.append(f'体力计划已执行 {charge_runs} 场')
        if hunt_runs > 0:
            parts.append(f'恶名狩猎已执行 {hunt_runs} 场')
        progress_desc = '、'.join(parts)
        content = (
            f'检测到现有托管计划已有运行进度（{progress_desc}），且尚未重新导入最新游戏快照。'
            '继续覆盖写入会将已运行次数重置为 0，可能导致重复刷取。'
            '建议先在浏览器重新采集并导入快照后再写入；是否仍要继续覆盖写入？'
        )
        box = MessageBox('确认覆盖写入计划', content, self.window())
        box.yesButton.setText('确认覆盖写入')
        box.cancelButton.setText('取消')
        try:
            return bool(box.exec())
        finally:
            box.deleteLater()

    def _on_write_plans_clicked(self) -> None:
        if self._last_summary is None:
            return
        self._save_strategy_config()
        idx = self.ctx.current_instance_idx
        self._sync_external_written_metadata(idx)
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

        # 写入前防呆检查：快照未更新且旧托管计划已有已运行场次时弹出二次确认
        snap_ts = (self._snapshot.exported_at if self._snapshot is not None else '') or self._state.last_sync_at
        is_same_snapshot = bool(
            self._state.last_written_snapshot_at
            and snap_ts
            and self._state.last_written_snapshot_at == snap_ts
        )
        if is_same_snapshot and write_mode != PlanWriteMode.APPEND:
            managed_charge_set = set(self._state.managed_charge_plan_ids)
            managed_hunt_set = set(self._state.managed_notorious_hunt_ids)
            if write_mode == PlanWriteMode.OVERWRITE_ALL:
                charge_runs = sum(
                    max(0, int(getattr(p, 'run_times', 0)))
                    for p in getattr(charge_cfg, 'plan_list', []) or []
                )
                hunt_runs = sum(
                    max(0, int(getattr(p, 'run_times', 0)))
                    for p in getattr(hunt_cfg, 'plan_list', []) or []
                )
            else:
                charge_runs = sum(
                    max(0, int(getattr(p, 'run_times', 0)))
                    for p in getattr(charge_cfg, 'plan_list', []) or []
                    if getattr(p, 'plan_id', None) and p.plan_id in managed_charge_set
                )
                hunt_runs = sum(
                    max(0, int(getattr(p, 'run_times', 0)))
                    for p in getattr(hunt_cfg, 'plan_list', []) or []
                    if getattr(p, 'plan_id', None) and p.plan_id in managed_hunt_set
                )
            if (charge_runs + hunt_runs) > 0 and not self._confirm_overwrite_running_plans(charge_runs, hunt_runs):
                return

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
        self._state.written_charge_plan_ids = res.charge_entry_plan_ids
        self._state.written_notorious_hunt_ids = res.hunt_entry_plan_ids
        if snap_ts:
            self._state.last_written_snapshot_at = snap_ts
        self._state.last_written_plan_hash = (
            compute_plan_fingerprint(self._last_summary) if self._last_summary is not None else ''
        )
        self._save_state(idx, merge_external_meta=False)
        self._refresh_live_progress(force=True)

        daily_reset_enabled = self._is_onedragon_daily_reset_enabled(charge_cfg)
        self._refresh_notice_banner(charge_cfg=charge_cfg)

        msg = (
            f'写入完成：体力计划写入 {res.charge_plan_written} 条（替换旧托管 {res.charge_plan_removed} 条），'
            f'恶名狩猎写入 {res.notorious_hunt_written} 条（替换旧托管 {res.notorious_hunt_removed} 条）。'
            f'切换至「一条龙 → 体力计划 / 恶名狩猎」即可查看。'
        )
        if res.skipped_invalid:
            msg += f'（已跳过 {len(res.skipped_invalid)} 条未收录关卡）'
        if daily_reset_enabled:
            msg += ' 提示：检测到体力计划已开启「每日重置」，跨日多角色任务建议关闭该选项以免次日进度归零。'

        if res.skipped_invalid or daily_reset_enabled:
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
