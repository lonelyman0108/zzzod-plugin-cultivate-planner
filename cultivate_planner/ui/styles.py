"""养成材料规划插件统一样式系统与主题感知视觉组件（兼容 qfluentwidgets 浅色 / 深色双主题）。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, IconWidget, isDarkTheme

from ..core.models import ShortfallBadgeItem


@dataclass(frozen=True)
class ToneSpec:
    """语义色板单元（强调色、浅底色、边框色、文字色）。"""

    accent: str
    bg: str
    border: str
    text: str


@dataclass(frozen=True)
class ThemePalette:
    """浅色 / 深色双主题完整视觉 Token。"""

    is_dark: bool
    card_bg: str
    card_border: str
    subtle_bg: str
    subtle_border: str
    kpi_bg: str
    kpi_border: str
    divider: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    notice_bg: str
    notice_border: str
    notice_stripe: str
    notice_title: str
    notice_text: str
    tones: dict[str, ToneSpec]


LIGHT_PALETTE = ThemePalette(
    is_dark=False,
    card_bg='#ffffff',
    card_border='rgba(15, 23, 42, 0.09)',
    subtle_bg='#f5f7fb',
    subtle_border='rgba(15, 23, 42, 0.08)',
    kpi_bg='#fafbfe',
    kpi_border='rgba(15, 23, 42, 0.10)',
    divider='rgba(15, 23, 42, 0.10)',
    text_primary='#18202c',
    text_secondary='#475569',
    text_muted='#64748b',
    text_disabled='#6b7280',
    notice_bg='#fffbeb',
    notice_border='rgba(217, 119, 6, 0.30)',
    notice_stripe='#d97706',
    notice_title='#92400e',
    notice_text='#78350f',
    tones={
        'blue': ToneSpec('#0078d4', 'rgba(0, 120, 212, 0.10)', 'rgba(0, 120, 212, 0.26)', '#005a9e'),
        'cyan': ToneSpec('#0284c7', 'rgba(2, 132, 199, 0.10)', 'rgba(2, 132, 199, 0.26)', '#0369a1'),
        'amber': ToneSpec('#d97706', 'rgba(217, 119, 6, 0.11)', 'rgba(217, 119, 6, 0.28)', '#b45309'),
        'green': ToneSpec('#059669', 'rgba(5, 150, 105, 0.10)', 'rgba(5, 150, 105, 0.28)', '#047857'),
        'red': ToneSpec('#dc2626', 'rgba(220, 38, 38, 0.10)', 'rgba(220, 38, 38, 0.26)', '#b91c1c'),
        'gold': ToneSpec('#c98a00', 'rgba(217, 153, 18, 0.14)', 'rgba(201, 138, 0, 0.34)', '#8f5d00'),
        'purple': ToneSpec('#7c3aed', 'rgba(124, 58, 237, 0.10)', 'rgba(124, 58, 237, 0.28)', '#6d28d9'),
        'muted': ToneSpec('#64748b', 'rgba(100, 116, 139, 0.10)', 'rgba(100, 116, 139, 0.22)', '#475569'),
        'disabled': ToneSpec('#94a3b8', 'rgba(148, 163, 184, 0.12)', 'rgba(148, 163, 184, 0.26)', '#64748b'),
        'tier1': ToneSpec('#10b981', 'rgba(16, 185, 129, 0.11)', 'rgba(16, 185, 129, 0.30)', '#047857'),
        'tier2': ToneSpec('#2563eb', 'rgba(37, 99, 235, 0.10)', 'rgba(37, 99, 235, 0.28)', '#1d4ed8'),
        'tier3': ToneSpec('#7c3aed', 'rgba(124, 58, 237, 0.10)', 'rgba(124, 58, 237, 0.30)', '#6d28d9'),
        'tier0': ToneSpec('#d97706', 'rgba(217, 119, 6, 0.10)', 'rgba(217, 119, 6, 0.28)', '#92400e'),
    },
)

DARK_PALETTE = ThemePalette(
    is_dark=True,
    card_bg='#272b33',
    card_border='rgba(255, 255, 255, 0.09)',
    subtle_bg='#1f232a',
    subtle_border='rgba(255, 255, 255, 0.09)',
    kpi_bg='#2b303a',
    kpi_border='rgba(255, 255, 255, 0.10)',
    divider='rgba(255, 255, 255, 0.10)',
    text_primary='#f3f4f6',
    text_secondary='#cbd5e1',
    text_muted='#94a3b8',
    text_disabled='#94a3b8',
    notice_bg='rgba(245, 158, 11, 0.13)',
    notice_border='rgba(245, 158, 11, 0.36)',
    notice_stripe='#f59e0b',
    notice_title='#fcd34d',
    notice_text='#fde68a',
    tones={
        'blue': ToneSpec('#60a5fa', 'rgba(96, 165, 250, 0.16)', 'rgba(96, 165, 250, 0.36)', '#93c5fd'),
        'cyan': ToneSpec('#38bdf8', 'rgba(56, 189, 248, 0.16)', 'rgba(56, 189, 248, 0.36)', '#7dd3fc'),
        'amber': ToneSpec('#fbbf24', 'rgba(251, 191, 36, 0.15)', 'rgba(251, 191, 36, 0.36)', '#fcd34d'),
        'green': ToneSpec('#34d399', 'rgba(52, 211, 153, 0.15)', 'rgba(52, 211, 153, 0.36)', '#6ee7b7'),
        'red': ToneSpec('#f87171', 'rgba(248, 113, 113, 0.17)', 'rgba(248, 113, 113, 0.38)', '#fca5a5'),
        'gold': ToneSpec('#f5c147', 'rgba(245, 193, 71, 0.17)', 'rgba(245, 193, 71, 0.40)', '#fde08d'),
        'purple': ToneSpec('#c084fc', 'rgba(192, 132, 252, 0.17)', 'rgba(192, 132, 252, 0.38)', '#e9d5ff'),
        'muted': ToneSpec('#94a3b8', 'rgba(148, 163, 184, 0.15)', 'rgba(148, 163, 184, 0.28)', '#cbd5e1'),
        'disabled': ToneSpec('#94a3b8', 'rgba(148, 163, 184, 0.14)', 'rgba(148, 163, 184, 0.28)', '#94a3b8'),
        'tier1': ToneSpec('#34d399', 'rgba(52, 211, 153, 0.16)', 'rgba(52, 211, 153, 0.36)', '#6ee7b7'),
        'tier2': ToneSpec('#60a5fa', 'rgba(96, 165, 250, 0.16)', 'rgba(96, 165, 250, 0.36)', '#93c5fd'),
        'tier3': ToneSpec('#c084fc', 'rgba(192, 132, 252, 0.16)', 'rgba(192, 132, 252, 0.38)', '#e9d5ff'),
        'tier0': ToneSpec('#fbbf24', 'rgba(251, 191, 36, 0.15)', 'rgba(251, 191, 36, 0.36)', '#fde68a'),
    },
)


def get_palette(dark: bool | None = None) -> ThemePalette:
    """返回当前 Fluent 主题对应的语义色板。"""
    use_dark = isDarkTheme() if dark is None else dark
    return DARK_PALETTE if use_dark else LIGHT_PALETTE


def qcolor(hex_color: str) -> QColor:
    return QColor(hex_color)


def make_tabular_font(point_size: int = 10, bold: bool = False) -> QFont:
    font = QFont()
    font.setPointSize(point_size)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


def make_vdivider(parent: QWidget, height: int = 18) -> QFrame:
    """细竖向分隔线（挂独立 objectName，支持主题切换刷新）。"""
    line = QFrame(parent)
    line.setObjectName('plannerVDivider')
    line.setFixedSize(1, height)
    apply_divider_style(line)
    return line


def make_hdivider(parent: QWidget) -> QFrame:
    """细横向分隔线（挂独立 objectName，支持主题切换刷新）。"""
    line = QFrame(parent)
    line.setObjectName('plannerHDivider')
    line.setFixedHeight(1)
    apply_divider_style(line)
    return line


def apply_divider_style(line: QFrame) -> None:
    pal = get_palette()
    obj = line.objectName() or 'plannerVDivider'
    line.setStyleSheet(f'QFrame#{obj} {{ background-color: {pal.divider}; border: none; }}')


class BadgeLabel(QLabel):
    """主题感知圆角语义徽章（用于状态、稀有度、计划目标、缺口标签等）。"""

    def __init__(
        self,
        text: str = '',
        tone: str = 'muted',
        *,
        compact: bool = False,
        bold: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName('plannerBadge')
        self._tone = tone
        self._compact = compact
        self._bold = bold
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.refresh_theme()

    def set_tone(self, tone: str) -> None:
        if self._tone != tone:
            self._tone = tone
            self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        spec = pal.tones.get(self._tone, pal.tones['muted'])
        pad = '1px 7px' if self._compact else '3px 10px'
        font_size = '11px' if self._compact else '12px'
        radius = '5px' if self._compact else '10px'
        weight = '600' if self._bold else '500'
        self.setStyleSheet(
            f'QLabel#plannerBadge {{'
            f' background-color: {spec.bg};'
            f' color: {spec.text};'
            f' border: 1px solid {spec.border};'
            f' border-radius: {radius};'
            f' padding: {pad};'
            f' font-size: {font_size};'
            f' font-weight: {weight};'
            f'}}'
        )


class KpiCard(QFrame):
    """顶部 KPI 指标卡：左侧 3px 语义强调色条 + 图标 + 标题 + 大号加粗数字 + 清晰副标。"""

    def __init__(
        self,
        title: str,
        icon: FluentIcon,
        tone: str = 'blue',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName('plannerKpiCard')
        self._tone = tone

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stripe = QFrame(self)
        self._stripe.setObjectName('plannerKpiStripe')
        self._stripe.setFixedWidth(4)
        outer.addWidget(self._stripe)

        body = QVBoxLayout()
        body.setContentsMargins(12, 10, 12, 10)
        body.setSpacing(3)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(6)

        self._icon_widget = IconWidget(icon, self)
        self._icon_widget.setFixedSize(14, 14)
        hdr.addWidget(self._icon_widget)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName('plannerKpiTitle')
        hdr.addWidget(self.title_label)
        hdr.addStretch(1)
        body.addLayout(hdr)

        self.value_label = QLabel('-', self)
        self.value_label.setObjectName('plannerKpiValue')
        body.addWidget(self.value_label)

        self.sub_label = QLabel('', self)
        self.sub_label.setObjectName('plannerKpiSub')
        self.sub_label.setWordWrap(True)
        body.addWidget(self.sub_label)

        outer.addLayout(body, stretch=1)
        self.refresh_theme()

    def set_value(self, value: str, sub: str = '') -> None:
        self.value_label.setText(value)
        self.sub_label.setText(sub)

    def refresh_theme(self) -> None:
        pal = get_palette()
        spec = pal.tones.get(self._tone, pal.tones['blue'])
        self.setStyleSheet(
            f'QFrame#plannerKpiCard {{'
            f' background-color: {pal.kpi_bg};'
            f' border: 1px solid {pal.kpi_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        self._stripe.setStyleSheet(
            f'QFrame#plannerKpiStripe {{'
            f' background-color: {spec.accent};'
            f' border: none;'
            f' border-top-left-radius: 7px;'
            f' border-bottom-left-radius: 7px;'
            f'}}'
        )
        self.title_label.setStyleSheet(
            f'QLabel#plannerKpiTitle {{'
            f' color: {pal.text_secondary};'
            f' font-size: 12px;'
            f' font-weight: 500;'
            f' background: transparent;'
            f' border: none;'
            f'}}'
        )
        self.value_label.setStyleSheet(
            f'QLabel#plannerKpiValue {{'
            f' color: {pal.text_primary};'
            f' font-size: 21px;'
            f' font-weight: 700;'
            f' background: transparent;'
            f' border: none;'
            f'}}'
        )
        self.sub_label.setStyleSheet(
            f'QLabel#plannerKpiSub {{'
            f' color: {pal.text_muted};'
            f' font-size: 11px;'
            f' background: transparent;'
            f' border: none;'
            f'}}'
        )


class InventoryStrip(QFrame):
    """独立关键库存信息条：以柔和圆角容器承载快照摘要与背包核心库存胶囊。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerInventoryStrip')
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 7, 12, 7)
        self._layout.setSpacing(10)
        self._items: list[tuple[str, str, str, str]] = []  # (label, value, tone, tooltip)
        self._empty_text: str = ''
        self._label_widgets: list[QLabel] = []
        self._value_widgets: list[tuple[QLabel, str]] = []
        self._dividers: list[QFrame] = []
        self.refresh_theme()

    def _clear_layout(self) -> None:
        self._label_widgets.clear()
        self._value_widgets.clear()
        self._dividers.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def set_empty_hint(self, text: str) -> None:
        self._items = []
        self._empty_text = text
        self._clear_layout()
        lbl = QLabel(text, self)
        lbl.setObjectName('plannerInvHint')
        lbl.setWordWrap(True)
        self._label_widgets.append(lbl)
        self._layout.addWidget(lbl, stretch=1)
        self.refresh_theme()

    def set_items(self, items: list[tuple[str, str, str, str]]) -> None:
        """设置胶囊列表：每项为 `(label, value, tone, tooltip)`。"""
        self._items = list(items)
        self._empty_text = ''
        self._clear_layout()
        for idx, (label, value, tone, tooltip) in enumerate(self._items):
            if idx > 0:
                div = make_vdivider(self, height=16)
                self._dividers.append(div)
                self._layout.addWidget(div)
            cell = QWidget(self)
            cell.setStyleSheet('background: transparent; border: none;')
            hl = QHBoxLayout(cell)
            hl.setContentsMargins(2, 0, 2, 0)
            hl.setSpacing(6)
            k_lbl = QLabel(label, cell)
            k_lbl.setObjectName('plannerInvKey')
            v_lbl = QLabel(value, cell)
            v_lbl.setObjectName('plannerInvVal')
            if tooltip:
                cell.setToolTip(tooltip)
                k_lbl.setToolTip(tooltip)
                v_lbl.setToolTip(tooltip)
            hl.addWidget(k_lbl)
            hl.addWidget(v_lbl)
            self._label_widgets.append(k_lbl)
            self._value_widgets.append((v_lbl, tone))
            self._layout.addWidget(cell)
        self._layout.addStretch(1)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        self.setStyleSheet(
            f'QFrame#plannerInventoryStrip {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        for div in self._dividers:
            apply_divider_style(div)
        for lbl in self._label_widgets:
            lbl.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 12px; background: transparent; border: none;'
            )
        for v_lbl, tone in self._value_widgets:
            color = pal.tones[tone].text if tone and tone in pal.tones else pal.text_primary
            v_lbl.setStyleSheet(
                f'color: {color}; font-size: 12.5px; font-weight: 700; background: transparent; border: none;'
            )


class NoticeBanner(QFrame):
    """核算提示横幅：左侧琥珀强调色条 + 柔和警示底色 + 清晰分行。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerNoticeBanner')
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stripe = QFrame(self)
        self._stripe.setObjectName('plannerNoticeStripe')
        self._stripe.setFixedWidth(4)
        outer.addWidget(self._stripe)

        body = QVBoxLayout()
        body.setContentsMargins(12, 8, 14, 8)
        body.setSpacing(3)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(6)
        self._icon = IconWidget(FluentIcon.INFO, self)
        self._icon.setFixedSize(14, 14)
        hdr.addWidget(self._icon)
        self.title_label = QLabel('核算提示', self)
        self.title_label.setObjectName('plannerNoticeTitle')
        hdr.addWidget(self.title_label)
        hdr.addStretch(1)
        body.addLayout(hdr)

        self.body_label = QLabel('', self)
        self.body_label.setObjectName('plannerNoticeBody')
        self.body_label.setWordWrap(True)
        body.addWidget(self.body_label)

        outer.addLayout(body, stretch=1)
        self.setVisible(False)
        self.refresh_theme()

    def set_lines(self, lines: list[str]) -> None:
        if not lines:
            self.body_label.setText('')
            self.setVisible(False)
            return
        formatted = '\n'.join(f'• {line}' for line in lines)
        self.body_label.setText(formatted)
        self.setVisible(True)

    def refresh_theme(self) -> None:
        pal = get_palette()
        self.setStyleSheet(
            f'QFrame#plannerNoticeBanner {{'
            f' background-color: {pal.notice_bg};'
            f' border: 1px solid {pal.notice_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        self._stripe.setStyleSheet(
            f'QFrame#plannerNoticeStripe {{'
            f' background-color: {pal.notice_stripe};'
            f' border: none;'
            f' border-top-left-radius: 7px;'
            f' border-bottom-left-radius: 7px;'
            f'}}'
        )
        self.title_label.setStyleSheet(
            f'QLabel#plannerNoticeTitle {{'
            f' color: {pal.notice_title};'
            f' font-size: 12.5px;'
            f' font-weight: 700;'
            f' background: transparent; border: none;'
            f'}}'
        )
        self.body_label.setStyleSheet(
            f'QLabel#plannerNoticeBody {{'
            f' color: {pal.notice_text};'
            f' font-size: 12px;'
            f' line-height: 1.45;'
            f' background: transparent; border: none;'
            f'}}'
        )


def _tier_tag_meta(item: ShortfallBadgeItem, category_name: str = '') -> tuple[str, str]:
    """返回 `(品阶短标签, tone_key)`。"""
    if item.tier == 1:
        return '绿', 'tier1'
    if item.tier == 2:
        return '蓝', 'tier2'
    if item.tier == 3:
        return '紫', 'tier3'
    if item.name == '丁尼':
        return '丁尼', 'gold'
    if category_name == '专业挑战室' or item.name.startswith('高维数据'):
        return '高维', 'cyan'
    if category_name == '恶名狩猎':
        return '周本', 'amber'
    return '材料', 'tier0'


class ShortfallPill(QFrame):
    """单个缺口材料的彩色品阶胶囊（`[绿] 基础引燃芯片 ×49`）。"""

    def __init__(
        self,
        item: ShortfallBadgeItem,
        category_name: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName('plannerShortfallPill')
        self._item = item
        self._tag_text, self._tone = _tier_tag_meta(item, category_name)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 2, 8, 2)
        lay.setSpacing(5)

        self._tag_lbl = QLabel(self._tag_text, self)
        self._tag_lbl.setObjectName('plannerShortfallTag')
        self._tag_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._tag_lbl)

        self._name_lbl = QLabel(item.name, self)
        self._name_lbl.setObjectName('plannerShortfallName')
        lay.addWidget(self._name_lbl)

        if item.lack > 0:
            self._qty_lbl = QLabel(f'×{item.lack:,}', self)
            self._qty_lbl.setObjectName('plannerShortfallQty')
            lay.addWidget(self._qty_lbl)
        else:
            self._qty_lbl = None

        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        spec = pal.tones.get(self._tone, pal.tones['tier0'])
        self.setStyleSheet(
            f'QFrame#plannerShortfallPill {{'
            f' background-color: {spec.bg};'
            f' border: 1px solid {spec.border};'
            f' border-radius: 6px;'
            f'}}'
        )
        tag_fg = '#ffffff' if not pal.is_dark else '#111827'
        self._tag_lbl.setStyleSheet(
            f'QLabel#plannerShortfallTag {{'
            f' background-color: {spec.accent};'
            f' color: {tag_fg};'
            f' border: none;'
            f' border-radius: 4px;'
            f' padding: 1px 4px;'
            f' font-size: 10.5px;'
            f' font-weight: 700;'
            f'}}'
        )
        self._name_lbl.setStyleSheet(
            f'QLabel#plannerShortfallName {{'
            f' color: {pal.text_primary};'
            f' font-size: 12px;'
            f' font-weight: 500;'
            f' background: transparent; border: none;'
            f'}}'
        )
        if self._qty_lbl is not None:
            self._qty_lbl.setStyleSheet(
                f'QLabel#plannerShortfallQty {{'
                f' color: {spec.text};'
                f' font-size: 12px;'
                f' font-weight: 700;'
                f' background: transparent; border: none;'
                f'}}'
            )


class ShortfallCellWidget(QWidget):
    """Tab 2 刷本计划的「缺口材料与数量」结构化彩色徽章容器（自动换行，零截断）。"""

    def __init__(
        self,
        items: list[ShortfallBadgeItem],
        category_name: str = '',
        fallback_text: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._pills: list[ShortfallPill] = []
        self._note_labels: list[QLabel] = []
        self._row_count = 1

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(5)
        outer.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        if not items:
            lbl = QLabel(fallback_text or '-', self)
            lbl.setWordWrap(True)
            self._note_labels.append(lbl)
            outer.addWidget(lbl)
            self.refresh_theme()
            return

        if len(items) == 1:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            pill = ShortfallPill(items[0], category_name=category_name, parent=self)
            self._pills.append(pill)
            row.addWidget(pill)
            if items[0].unit:
                note = QLabel(items[0].unit, self)
                self._note_labels.append(note)
                row.addWidget(note)
            row.addStretch(1)
            outer.addLayout(row)
            self._row_count = 1
        else:
            # 每行最多放置 2 个徽章，确保在窄窗口与标准窗口下均零截断
            per_row = 2
            chunks = [items[i : i + per_row] for i in range(0, len(items), per_row)]
            self._row_count = len(chunks)
            for chunk in chunks:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                for it in chunk:
                    pill = ShortfallPill(it, category_name=category_name, parent=self)
                    self._pills.append(pill)
                    row.addWidget(pill)
                    if it.unit:
                        note = QLabel(it.unit, self)
                        self._note_labels.append(note)
                        row.addWidget(note)
                row.addStretch(1)
                outer.addLayout(row)

        self.refresh_theme()

    def recommended_row_height(self) -> int:
        if self._row_count <= 1:
            return 56
        if self._row_count == 2:
            return 82
        return 28 * self._row_count + 26

    def refresh_theme(self) -> None:
        pal = get_palette()
        for pill in self._pills:
            pill.refresh_theme()
        for lbl in self._note_labels:
            lbl.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )


class DungeonNameCell(QWidget):
    """Tab 2 刷本计划「副本关卡」双行排版单元格。"""

    def __init__(self, primary: str, secondary: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._primary_lbl = QLabel(primary, self)
        self._secondary_lbl = QLabel(secondary, self)
        lay.addWidget(self._primary_lbl)
        lay.addWidget(self._secondary_lbl)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        self._primary_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-size: 13px; font-weight: 600; background: transparent; border: none;'
        )
        self._secondary_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-size: 11px; background: transparent; border: none;'
        )


class SplitScheduleCell(QWidget):
    """Tab 2 刷本计划「刷取排期」单元格（拆卡徽章组合或场次说明）。"""

    def __init__(
        self,
        splits: list[tuple[str, int]],
        subtitle: str,
        *,
        is_combat_sim: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._badges: list[BadgeLabel] = []
        self._primary_lbl: QLabel | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(3)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        if is_combat_sim and splits:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(5)
            for idx, (card_num, times) in enumerate(splits):
                tone = 'blue' if idx == 0 else 'cyan'
                b = BadgeLabel(f'{card_num}卡 × {times}场', tone=tone, compact=True, parent=self)
                self._badges.append(b)
                row.addWidget(b)
            row.addStretch(1)
            lay.addLayout(row)
        else:
            total_runs = sum(t for _, t in splits)
            self._primary_lbl = QLabel(f'{total_runs} 场', self)
            lay.addWidget(self._primary_lbl)

        self._sub_lbl = QLabel(subtitle, self)
        lay.addWidget(self._sub_lbl)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        for b in self._badges:
            b.refresh_theme()
        if self._primary_lbl is not None:
            self._primary_lbl.setStyleSheet(
                f'color: {pal.text_primary}; font-size: 13px; font-weight: 700; background: transparent; border: none;'
            )
        self._sub_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-size: 11px; background: transparent; border: none;'
        )


class CenteredBadgeCell(QWidget):
    """在表格单元格中水平垂直居中放置单个 BadgeLabel。"""

    def __init__(
        self,
        text: str,
        tone: str,
        *,
        compact: bool = True,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setAlignment(align)
        self.badge = BadgeLabel(text, tone=tone, compact=compact, parent=self)
        lay.addWidget(self.badge)

    def refresh_theme(self) -> None:
        self.badge.refresh_theme()


class MaterialNameCell(QWidget):
    """Tab 3 材料缺口「材料名称」单元格：品阶色点 + 材料全名。"""

    def __init__(
        self,
        name: str,
        tier: int,
        category: str,
        has_lack: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._tier = tier
        self._category = category
        self._has_lack = has_lack

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._dot = QFrame(self)
        self._dot.setObjectName('plannerTierDot')
        self._dot.setFixedSize(8, 8)
        lay.addWidget(self._dot)

        self._lbl = QLabel(name, self)
        lay.addWidget(self._lbl)
        lay.addStretch(1)
        self.refresh_theme()

    def _dot_tone(self) -> str:
        if self._tier == 1:
            return 'tier1'
        if self._tier == 2:
            return 'tier2'
        if self._tier == 3:
            return 'tier3'
        if self._category == 'denny':
            return 'gold'
        if self._category == 'expert':
            return 'cyan'
        if self._category == 'notorious':
            return 'amber'
        if self._category == 'special':
            return 'purple'
        return 'muted'

    def refresh_theme(self) -> None:
        pal = get_palette()
        spec = pal.tones.get(self._dot_tone(), pal.tones['muted'])
        self._dot.setStyleSheet(
            f'QFrame#plannerTierDot {{ background-color: {spec.accent}; border-radius: 4px; border: none; }}'
        )
        weight = '600' if self._has_lack else '400'
        color = pal.text_primary if self._has_lack else pal.text_secondary
        self._lbl.setStyleSheet(
            f'color: {color}; font-size: 12.5px; font-weight: {weight}; background: transparent; border: none;'
        )


class AgentNameCell(QWidget):
    """Tab 1 培养目标「代理人」单元格：S/A 徽章 + 名称 + 影画/未拥有 + 已达标徽章（支持原地切换置灰态）。"""

    def __init__(
        self,
        rarity: str,
        name: str,
        sub_tag: str,
        fulfilled: bool,
        muted: bool,
        tooltip: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._rarity = rarity
        self._fulfilled = fulfilled
        self._muted = muted
        if tooltip:
            self.setToolTip(tooltip)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._rarity_badge = BadgeLabel(rarity or '?', tone='gold' if rarity == 'S' else 'purple', compact=True, parent=self)
        lay.addWidget(self._rarity_badge)

        self._name_lbl = QLabel(name, self)
        lay.addWidget(self._name_lbl)

        self._sub_lbl = QLabel(sub_tag, self) if sub_tag else None
        if self._sub_lbl is not None:
            lay.addWidget(self._sub_lbl)

        self._ok_badge = BadgeLabel('已达标', tone='green', compact=True, parent=self) if fulfilled else None
        if self._ok_badge is not None:
            lay.addWidget(self._ok_badge)

        lay.addStretch(1)
        self.refresh_theme()

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        r_tone = 'gold' if self._rarity == 'S' else 'purple'
        self._rarity_badge.set_tone(r_tone)
        self._rarity_badge.refresh_theme()
        name_color = pal.text_secondary if self._muted else pal.text_primary
        weight = '500' if self._muted else '700'
        self._name_lbl.setStyleSheet(
            f'color: {name_color}; font-size: 13px; font-weight: {weight}; background: transparent; border: none;'
        )
        if self._sub_lbl is not None:
            sub_color = pal.text_muted
            self._sub_lbl.setStyleSheet(
                f'color: {sub_color}; font-size: 11.5px; background: transparent; border: none;'
            )
        if self._ok_badge is not None:
            self._ok_badge.set_tone('disabled' if self._muted else 'green')
            self._ok_badge.refresh_theme()


class LevelProgressCell(QWidget):
    """Tab 1「等级 / 突破」单元格：等级文本 + 可选状态徽章（已达标 / 待突破）。"""

    def __init__(
        self,
        text: str,
        badge_text: str,
        badge_tone: str,
        text_tone: str,
        muted: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._badge_tone = badge_tone
        self._text_tone = text_tone
        self._muted = muted

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._lbl = QLabel(text, self)
        lay.addWidget(self._lbl)

        self._badge = BadgeLabel(badge_text, tone=badge_tone, compact=True, parent=self) if badge_text else None
        if self._badge is not None:
            lay.addWidget(self._badge)

        self.refresh_theme()

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        if self._muted:
            color = pal.text_disabled
        elif self._text_tone and self._text_tone in pal.tones:
            color = pal.tones[self._text_tone].text
        else:
            color = pal.text_primary
        self._lbl.setStyleSheet(
            f'color: {color}; font-size: 12.5px; font-weight: 500; background: transparent; border: none;'
        )
        if self._badge is not None:
            self._badge.set_tone('disabled' if self._muted else self._badge_tone)
            self._badge.refresh_theme()


class WeaponStatusCell(QWidget):
    """Tab 1「音擎核算」单元格：彩色专武状态徽章 + 音擎名与等级进度。"""

    def __init__(
        self,
        badge_text: str,
        badge_tone: str,
        detail_text: str,
        detail_tone: str,
        muted: bool,
        tooltip: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._badge_tone = badge_tone
        self._detail_tone = detail_tone
        self._muted = muted
        if tooltip:
            self.setToolTip(tooltip)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._badge = BadgeLabel(badge_text, tone=badge_tone, compact=True, parent=self) if badge_text else None
        if self._badge is not None:
            lay.addWidget(self._badge)

        self._lbl = QLabel(detail_text, self) if detail_text else None
        if self._lbl is not None:
            lay.addWidget(self._lbl)
        lay.addStretch(1)
        self.refresh_theme()

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        if self._badge is not None:
            self._badge.set_tone('disabled' if self._muted else self._badge_tone)
            self._badge.refresh_theme()
        if self._lbl is not None:
            if self._muted:
                color = pal.text_disabled
            elif self._detail_tone and self._detail_tone in pal.tones:
                color = pal.tones[self._detail_tone].text
            else:
                color = pal.text_primary
            self._lbl.setStyleSheet(
                f'color: {color}; font-size: 12px; background: transparent; border: none;'
            )
