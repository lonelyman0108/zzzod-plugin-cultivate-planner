"""养成材料规划插件统一样式系统与主题感知视觉组件（兼容 qfluentwidgets 浅色 / 深色双主题）。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, IconWidget, PushButton, ToolButton, isDarkTheme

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


def clear_layout_widgets(layout) -> None:
    """立即隐藏并卸载布局内所有子控件后再延迟销毁，杜绝 Qt 重绘周期内的新旧控件叠影。"""
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        else:
            sub = item.layout()
            if sub is not None:
                clear_layout_widgets(sub)


class ElidedLabel(QLabel):
    """单行自动右侧省略标签：`text()` 保持完整内容，窄布局下自动收缩省略且不撑爆父容器。"""

    def __init__(self, text: str = '', parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = self.contentsRect()
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, max(0, rect.width()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(rect, int(self.alignment() or (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)), elided)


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


class ElidedBadgeLabel(BadgeLabel):
    """窄窗口下中间省略防挤出同排按钮，完整内容仍可通过 text() 与悬停提示获取。"""

    def __init__(
        self,
        text: str = '',
        tone: str = 'muted',
        *,
        compact: bool = False,
        bold: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, tone=tone, compact=compact, bold=bold, parent=parent)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def paintEvent(self, event) -> None:
        rect = self.contentsRect()
        elided = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, max(0, rect.width()))
        if elided == self.text():
            super().paintEvent(event)
            return
        # 仅绘制徽章边框与背景，避免 QLabel 先绘制一遍未省略的文本
        QFrame.paintEvent(self, event)
        pal = get_palette()
        spec = pal.tones.get(self._tone, pal.tones['muted'])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self.font())
        painter.setPen(QColor(spec.text))
        painter.drawText(rect, int(self.alignment()), elided)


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
        body.setContentsMargins(12, 8, 12, 8)
        body.setSpacing(2)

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
            f' font-size: 11.5px;'
            f' font-weight: 500;'
            f' background: transparent;'
            f' border: none;'
            f'}}'
        )
        self.value_label.setStyleSheet(
            f'QLabel#plannerKpiValue {{'
            f' color: {pal.text_primary};'
            f' font-size: 19px;'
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
    """独立关键库存信息条：以柔和圆角容器承载快照摘要、背包核心库存胶囊与可选右侧动作控件。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerInventoryStrip')
        self._outer = QHBoxLayout(self)
        self._outer.setContentsMargins(12, 5, 8, 5)
        self._outer.setSpacing(10)

        self._content_host = QWidget(self)
        self._content_host.setStyleSheet('background: transparent; border: none;')
        self._layout = QHBoxLayout(self._content_host)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)
        self._outer.addWidget(self._content_host, stretch=1)

        self._trailing_widget: QWidget | None = None
        self._items: list[tuple[str, str, str, str]] = []  # (label, value, tone, tooltip)
        self._empty_text: str = ''
        self._label_widgets: list[QLabel] = []
        self._value_widgets: list[tuple[QLabel, str]] = []
        self._dividers: list[QFrame] = []
        self.refresh_theme()

    def set_trailing_widget(self, widget: QWidget) -> None:
        """在信息条最右侧挂载常驻动作控件（如官方养成页下拉入口），切换空态/数据态时保留。"""
        if self._trailing_widget is not None:
            self._outer.removeWidget(self._trailing_widget)
        self._trailing_widget = widget
        widget.setParent(self)
        self._outer.addWidget(widget)

    def _clear_layout(self) -> None:
        self._label_widgets.clear()
        self._value_widgets.clear()
        self._dividers.clear()
        clear_layout_widgets(self._layout)

    def set_empty_hint(self, text: str) -> None:
        self._items = []
        self._empty_text = text
        self._clear_layout()
        lbl = QLabel(text, self._content_host)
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
                div = make_vdivider(self._content_host, height=16)
                self._dividers.append(div)
                self._layout.addWidget(div)
            cell = QWidget(self._content_host)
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
        body.setContentsMargins(12, 6, 14, 6)
        body.setSpacing(2)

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

        max_row_width = 264
        pal = get_palette()

        def _make_note(unit_text: str) -> QLabel:
            lbl = QLabel(unit_text, self)
            lbl.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )
            self._note_labels.append(lbl)
            return lbl

        if len(items) == 1:
            pill = ShortfallPill(items[0], category_name=category_name, parent=self)
            self._pills.append(pill)
            if items[0].unit:
                note = _make_note(items[0].unit)
                if pill.sizeHint().width() + 8 + note.sizeHint().width() <= max_row_width:
                    row = QHBoxLayout()
                    row.setContentsMargins(0, 0, 0, 0)
                    row.setSpacing(8)
                    row.addWidget(pill)
                    row.addWidget(note)
                    row.addStretch(1)
                    outer.addLayout(row)
                    self._row_count = 1
                else:
                    row1 = QHBoxLayout()
                    row1.setContentsMargins(0, 0, 0, 0)
                    row1.setSpacing(6)
                    row1.addWidget(pill)
                    row1.addStretch(1)
                    outer.addLayout(row1)
                    note.setWordWrap(True)
                    outer.addWidget(note)
                    self._row_count = 2
            else:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(8)
                row.addWidget(pill)
                row.addStretch(1)
                outer.addLayout(row)
                self._row_count = 1
        else:
            # 按实测控件宽度贪心折行（每行最多 2 枚，总宽受控于默认窗口列宽，兼顾 6/7 字芯片与 Windows 滚动条）
            entries: list[tuple[ShortfallPill, QLabel | None, int]] = []
            for it in items:
                pill = ShortfallPill(it, category_name=category_name, parent=self)
                self._pills.append(pill)
                note = _make_note(it.unit) if it.unit else None
                entry_w = pill.sizeHint().width() + (6 + note.sizeHint().width() if note is not None else 0)
                entries.append((pill, note, entry_w))

            packed_rows: list[list[tuple[ShortfallPill, QLabel | None, int]]] = []
            cur_row: list[tuple[ShortfallPill, QLabel | None, int]] = []
            cur_w = 0
            for entry in entries:
                entry_w = entry[2]
                if cur_row and (len(cur_row) >= 2 or cur_w + 6 + entry_w > max_row_width):
                    packed_rows.append(cur_row)
                    cur_row = [entry]
                    cur_w = entry_w
                else:
                    cur_w = entry_w if not cur_row else cur_w + 6 + entry_w
                    cur_row.append(entry)
            if cur_row:
                packed_rows.append(cur_row)

            self._row_count = len(packed_rows)
            for chunk in packed_rows:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                for pill, note, _w in chunk:
                    row.addWidget(pill)
                    if note is not None:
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
    """Tab 1 培养目标「代理人」单元格：可选顺位徽章 + S/A 徽章 + 名称 + 影画/未拥有 + 已达标徽章（支持原地刷新）。"""

    def __init__(
        self,
        rarity: str,
        name: str,
        sub_tag: str,
        fulfilled: bool,
        muted: bool,
        tooltip: str = '',
        rank_order: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._rarity = rarity
        self._fulfilled = fulfilled
        self._muted = muted
        self._rank_order: int | None = rank_order
        if tooltip:
            self.setToolTip(tooltip)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._rank_badge = BadgeLabel(
            f'#{rank_order}' if rank_order and rank_order > 0 else '',
            tone='blue',
            compact=True,
            parent=self,
        )
        self._rank_badge.setVisible(bool(rank_order and rank_order > 0 and not muted))
        lay.addWidget(self._rank_badge)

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

    def set_rank(self, rank_order: int | None) -> None:
        self._rank_order = rank_order
        if rank_order and rank_order > 0:
            self._rank_badge.setText(f'#{rank_order}')
        else:
            self._rank_badge.setText('')
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        show_rank = bool(self._rank_order and self._rank_order > 0 and not self._muted)
        self._rank_badge.setVisible(show_rank)
        if show_rank:
            self._rank_badge.set_tone('muted' if self._fulfilled else 'blue')
            self._rank_badge.refresh_theme()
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


class PrioritySummaryStrip(QFrame):
    """Tab 1 顺位排程模式下的紧凑单行「培养顺位摘要条」（兼容浅色 / 深色双主题）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerPriorityStrip')
        self.setFixedHeight(40)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stripe = QFrame(self)
        self._stripe.setObjectName('plannerPriorityStripe')
        self._stripe.setFixedWidth(4)
        outer.addWidget(self._stripe)

        body = QHBoxLayout()
        body.setContentsMargins(12, 4, 10, 4)
        body.setSpacing(8)

        self.title_label = QLabel('培养顺位（0）', self)
        self.title_label.setObjectName('plannerPriorityTitle')
        body.addWidget(self.title_label)

        self._chips_host = QWidget(self)
        self._chips_host.setStyleSheet('background: transparent; border: none;')
        self._chips_layout = QHBoxLayout(self._chips_host)
        self._chips_layout.setContentsMargins(0, 0, 0, 0)
        self._chips_layout.setSpacing(5)
        body.addWidget(self._chips_host, stretch=1)

        self.adjust_btn = PushButton('调整顺位', self)
        self.adjust_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.adjust_btn.setFixedHeight(28)
        body.addWidget(self.adjust_btn)

        outer.addLayout(body, stretch=1)
        self._chip_badges: list[BadgeLabel] = []
        self._arrow_labels: list[QLabel] = []
        self._empty_label: QLabel | None = None
        self.setVisible(False)
        self.refresh_theme()

    def _clear_chips(self) -> None:
        self._chip_badges.clear()
        self._arrow_labels.clear()
        self._empty_label = None
        clear_layout_widgets(self._chips_layout)

    def set_sequence(
        self,
        items: list[tuple[int, str, bool]],
        *,
        in_workbench: bool = False,
        max_visible: int = 5,
    ) -> None:
        """更新当前已勾选代理人的顺位摘要（项为 `(rank_num, name, fulfilled)`）。"""
        self._clear_chips()
        total = len(items)
        self.title_label.setText(f'培养顺位（{total}）')
        self.adjust_btn.setText('调整顺位')
        self.adjust_btn.setVisible(not in_workbench)

        if total == 0:
            lbl = QLabel('当前未勾选代理人，请在下表勾选培养目标后调整顺位。', self._chips_host)
            self._empty_label = lbl
            self._chips_layout.addWidget(lbl)
            self._chips_layout.addStretch(1)
            self.refresh_theme()
            return

        shown = items[:max_visible]
        for idx, (rank_num, name, fulfilled) in enumerate(shown):
            if idx > 0:
                arrow = QLabel('→', self._chips_host)
                self._arrow_labels.append(arrow)
                self._chips_layout.addWidget(arrow)
            tone = 'muted' if fulfilled else ('blue' if rank_num == 1 else 'cyan')
            badge = BadgeLabel(f'#{rank_num} {name}', tone=tone, compact=True, parent=self._chips_host)
            self._chip_badges.append(badge)
            self._chips_layout.addWidget(badge)

        remaining = total - len(shown)
        if remaining > 0:
            more = BadgeLabel(f'+{remaining} 位', tone='muted', compact=True, parent=self._chips_host)
            self._chip_badges.append(more)
            self._chips_layout.addWidget(more)

        self._chips_layout.addStretch(1)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        blue = pal.tones['blue']
        self.setStyleSheet(
            f'QFrame#plannerPriorityStrip {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        self._stripe.setStyleSheet(
            f'QFrame#plannerPriorityStripe {{'
            f' background-color: {blue.accent};'
            f' border: none;'
            f' border-top-left-radius: 7px;'
            f' border-bottom-left-radius: 7px;'
            f'}}'
        )
        self.title_label.setStyleSheet(
            f'QLabel#plannerPriorityTitle {{'
            f' color: {pal.text_primary};'
            f' font-size: 12.5px;'
            f' font-weight: 700;'
            f' background: transparent; border: none;'
            f'}}'
        )
        for badge in self._chip_badges:
            badge.refresh_theme()
        for arrow in self._arrow_labels:
            arrow.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )
        if self._empty_label is not None:
            self._empty_label.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 12px; background: transparent; border: none;'
            )


class PriorityAgentCard(QFrame):
    """Tab 1 顺位工作台的单行可拖拽代理人卡片（支持置顶 / 上移 / 下移 / 配置目标）。"""

    move_top_requested = Signal(int)
    move_up_requested = Signal(int)
    move_down_requested = Signal(int)
    edit_requested = Signal(int)

    def __init__(
        self,
        avatar_id: int,
        rank: int,
        total_count: int,
        rarity: str,
        name: str,
        sub_tag: str,
        progress_text: str,
        fulfilled: bool,
        tooltip: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName('plannerPriorityCard')
        self.avatar_id = avatar_id
        self._rank = rank
        self._total_count = total_count
        self._rarity = rarity
        self._fulfilled = fulfilled
        self.setFixedHeight(50)
        if tooltip:
            self.setToolTip(tooltip)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 10, 6)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._grip_lbl = QLabel('≡', self)
        self._grip_lbl.setToolTip('拖动卡片可调整培养顺位')
        self._grip_lbl.setFixedWidth(14)
        self._grip_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._grip_lbl)

        self.rank_badge = BadgeLabel(f'#{rank}', tone='muted' if fulfilled else 'blue', compact=True, parent=self)
        self.rank_badge.setMinimumWidth(34)
        lay.addWidget(self.rank_badge)

        self._rarity_badge = BadgeLabel(
            rarity or '?',
            tone='gold' if rarity == 'S' else 'purple',
            compact=True,
            parent=self,
        )
        lay.addWidget(self._rarity_badge)

        self._name_lbl = QLabel(name, self)
        lay.addWidget(self._name_lbl)

        self._sub_lbl = QLabel(sub_tag, self) if sub_tag else None
        if self._sub_lbl is not None:
            lay.addWidget(self._sub_lbl)

        self._ok_badge = BadgeLabel('已达标', tone='green', compact=True, parent=self) if fulfilled else None
        if self._ok_badge is not None:
            lay.addWidget(self._ok_badge)

        self._progress_lbl = QLabel(progress_text, self)
        self._progress_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(self._progress_lbl, stretch=1)

        self.top_btn = ToolButton(FluentIcon.PIN, self)
        self.top_btn.setFixedSize(28, 28)
        self.top_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.top_btn.setToolTip('置顶')
        self.top_btn.clicked.connect(lambda _c=False: self.move_top_requested.emit(self.avatar_id))
        lay.addWidget(self.top_btn)

        self.up_btn = ToolButton(FluentIcon.UP, self)
        self.up_btn.setFixedSize(28, 28)
        self.up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.up_btn.setToolTip('上移一位')
        self.up_btn.clicked.connect(lambda _c=False: self.move_up_requested.emit(self.avatar_id))
        lay.addWidget(self.up_btn)

        self.down_btn = ToolButton(FluentIcon.DOWN, self)
        self.down_btn.setFixedSize(28, 28)
        self.down_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.down_btn.setToolTip('下移一位')
        self.down_btn.clicked.connect(lambda _c=False: self.move_down_requested.emit(self.avatar_id))
        lay.addWidget(self.down_btn)

        self.edit_btn = PushButton('配置目标', self)
        self.edit_btn.setFixedWidth(80)
        self.edit_btn.setFixedHeight(28)
        self.edit_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.edit_btn.clicked.connect(lambda _c=False: self.edit_requested.emit(self.avatar_id))
        lay.addWidget(self.edit_btn)

        self.update_position(rank, total_count)
        self.refresh_theme()

    def update_position(self, rank: int, total_count: int) -> None:
        self._rank = rank
        self._total_count = total_count
        self.rank_badge.setText(f'#{rank}')
        self.rank_badge.set_tone('muted' if self._fulfilled else ('blue' if rank == 1 else 'cyan'))
        self.top_btn.setEnabled(rank > 1)
        self.up_btn.setEnabled(rank > 1)
        self.down_btn.setEnabled(rank < total_count)

    def refresh_theme(self) -> None:
        pal = get_palette()
        bg = pal.subtle_bg if self._fulfilled else pal.kpi_bg
        border = pal.subtle_border if self._fulfilled else pal.kpi_border
        self.setStyleSheet(
            f'QFrame#plannerPriorityCard {{'
            f' background-color: {bg};'
            f' border: 1px solid {border};'
            f' border-radius: 8px;'
            f'}}'
        )
        self._grip_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-size: 14px; font-weight: 600; background: transparent; border: none;'
        )
        self.rank_badge.refresh_theme()
        self._rarity_badge.set_tone('gold' if self._rarity == 'S' else 'purple')
        self._rarity_badge.refresh_theme()
        name_color = pal.text_secondary if self._fulfilled else pal.text_primary
        self._name_lbl.setStyleSheet(
            f'color: {name_color}; font-size: 13px; font-weight: 700; background: transparent; border: none;'
        )
        if self._sub_lbl is not None:
            self._sub_lbl.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )
        if self._ok_badge is not None:
            self._ok_badge.refresh_theme()
        self._progress_lbl.setStyleSheet(
            f'color: {pal.text_secondary}; font-size: 12px; background: transparent; border: none;'
        )


class PlanProgressStrip(QFrame):
    """Tab 2 刷本计划顶部执行进度总览条（对齐 PrioritySummaryStrip 40px 紧凑条幅规范）。"""

    refresh_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerProgressStrip')
        self._state: str = 'empty'
        self._ratio: float = 0.0
        self._percent_text: str = '--'
        self.setFixedHeight(40)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stripe = QFrame(self)
        self._stripe.setObjectName('plannerProgressStripe')
        self._stripe.setFixedWidth(4)
        outer.addWidget(self._stripe)

        body = QHBoxLayout()
        body.setContentsMargins(12, 4, 10, 4)
        body.setSpacing(8)
        body.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.title_label = QLabel('执行进度', self)
        self.title_label.setObjectName('plannerProgressTitle')
        body.addWidget(self.title_label)

        self.percent_label = QLabel('--', self)
        self.percent_label.setObjectName('plannerProgressPercent')
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        body.addWidget(self.percent_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName('plannerPlanProgressBar')
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedSize(128, 6)
        body.addWidget(self.progress_bar)

        self.detail_label = ElidedLabel('', self)
        self.detail_label.setObjectName('plannerProgressDetail')
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        body.addWidget(self.detail_label, stretch=1)

        self.refresh_btn = ToolButton(FluentIcon.SYNC, self)
        self.refresh_btn.setFixedSize(28, 28)
        self.refresh_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh_btn.setToolTip('刷新一条龙执行进度')
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        body.addWidget(self.refresh_btn)

        outer.addLayout(body, stretch=1)
        self.set_progress(state='empty', ratio=0.0, detail='')

    def set_progress(self, *, state: str, ratio: float, detail: str, tooltip: str = '') -> None:
        """更新进度展示：state 取 empty / pending / running / done。"""
        self._state = state if state in ('empty', 'pending', 'running', 'done') else 'empty'
        self._ratio = min(1.0, max(0.0, float(ratio)))
        is_empty = self._state == 'empty'
        if is_empty:
            self._percent_text = '--'
            bar_value = 0
        elif self._state == 'done':
            self._percent_text = '100%'
            bar_value = 1000
        else:
            pct = round(self._ratio * 100)
            if self._state == 'running':
                pct = max(1, min(99, pct))
            self._percent_text = f'{pct}%'
            bar_value = round(self._ratio * 1000)
        self.percent_label.setText(self._percent_text)
        self.percent_label.setVisible(not is_empty)
        self.progress_bar.setValue(bar_value)
        self.progress_bar.setVisible(not is_empty)
        self.detail_label.setText(detail)
        tip = tooltip or detail
        self.detail_label.setToolTip(tip)
        self.setToolTip(tip)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        tone = {'empty': 'muted', 'pending': 'muted', 'running': 'blue', 'done': 'green'}.get(self._state, 'muted')
        spec = pal.tones.get(tone, pal.tones['muted'])
        track_bg = 'rgba(255, 255, 255, 0.12)' if pal.is_dark else 'rgba(15, 23, 42, 0.09)'
        self.setStyleSheet(
            f'QFrame#plannerProgressStrip {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        self._stripe.setStyleSheet(
            f'QFrame#plannerProgressStripe {{'
            f' background-color: {spec.accent};'
            f' border: none;'
            f' border-top-left-radius: 7px;'
            f' border-bottom-left-radius: 7px;'
            f'}}'
        )
        self.title_label.setStyleSheet(
            f'QLabel#plannerProgressTitle {{'
            f' color: {pal.text_primary}; font-size: 12.5px; font-weight: 700;'
            f' background: transparent; border: none;'
            f'}}'
        )
        pct_color = pal.text_muted if self._state in ('empty', 'pending') else spec.text
        self.percent_label.setStyleSheet(
            f'QLabel#plannerProgressPercent {{'
            f' color: {pct_color}; font-size: 13px; font-weight: 700;'
            f' background: transparent; border: none;'
            f'}}'
        )
        self.progress_bar.setStyleSheet(
            f'QProgressBar#plannerPlanProgressBar {{'
            f' background-color: {track_bg};'
            f' border: none;'
            f' border-radius: 3px;'
            f'}}'
            f'QProgressBar#plannerPlanProgressBar::chunk {{'
            f' background-color: {spec.accent};'
            f' border-radius: 3px;'
            f'}}'
        )
        self.detail_label.setStyleSheet(
            f'QLabel#plannerProgressDetail {{'
            f' color: {pal.text_secondary}; font-size: 12px;'
            f' background: transparent; border: none;'
            f'}}'
        )


class PlanProgressCell(QWidget):
    """Tab 2 刷本计划「执行进度」单元格：紧凑场次分数 + 百分比 + 细无边框进度条。"""

    def __init__(
        self,
        executed: int,
        planned: int,
        *,
        tracked: bool,
        skipped: bool = False,
        missing: bool = False,
        tooltip_override: str = '',
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet('background: transparent; border: none;')
        self._executed = max(0, int(executed))
        self._planned = max(0, int(planned))
        self._tracked = bool(tracked)
        self._skipped = bool(skipped)
        self._missing = bool(missing)
        self._badge: BadgeLabel | None = None
        self._main_lbl: QLabel | None = None
        self._pct_lbl: QLabel | None = None
        self._bar: QProgressBar | None = None

        if not self._tracked or self._planned <= 0:
            self._status = 'untracked'
            self._ratio = 0.0
            if self._skipped:
                badge_text, badge_tone = '已跳过', 'amber'
                tooltip = '该关卡暂未在 OneDragon 副本库收录，写入时已自动跳过'
            elif self._missing:
                badge_text, badge_tone = '已移除', 'muted'
                tooltip = '未在一条龙计划列表中找到对应托管条目（可能已被手动删除）'
            else:
                badge_text, badge_tone = '未写入', 'muted'
                tooltip = '当前核算条目尚未写入一条龙计划，写入后显示执行进度'
            self.setToolTip(tooltip)
            lay = QHBoxLayout(self)
            lay.setContentsMargins(6, 2, 6, 2)
            lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._badge = BadgeLabel(badge_text, tone=badge_tone, compact=True, parent=self)
            self._badge.setToolTip(tooltip)
            lay.addWidget(self._badge)
            self.refresh_theme()
            return

        if self._executed >= self._planned:
            self._status = 'done'
            main_text = f'{self._planned}/{self._planned}'
            pct_text = '100%'
            ratio = 1.0
            tooltip = f'已完成全部 {self._planned} 场'
        elif self._executed <= 0:
            self._status = 'pending'
            main_text = f'0/{self._planned}'
            pct_text = '0%'
            ratio = 0.0
            tooltip = f'尚未开始执行，计划 {self._planned} 场'
        else:
            self._status = 'running'
            main_text = f'{self._executed}/{self._planned}'
            ratio = self._executed / self._planned
            pct_text = f'{max(1, min(99, round(ratio * 100)))}%'
            tooltip = f'已执行 {self._executed} 场，计划 {self._planned} 场，剩余 {self._planned - self._executed} 场'

        if tooltip_override:
            tooltip = tooltip_override
        self._ratio = ratio
        self.setToolTip(tooltip)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)
        self._main_lbl = QLabel(main_text, self)
        self._main_lbl.setToolTip(tooltip)
        top.addWidget(self._main_lbl)
        top.addStretch(1)
        self._pct_lbl = QLabel(pct_text, self)
        self._pct_lbl.setToolTip(tooltip)
        top.addWidget(self._pct_lbl)
        lay.addLayout(top)

        self._bar = QProgressBar(self)
        self._bar.setObjectName('plannerRowProgressBar')
        self._bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._bar.setRange(0, 1000)
        self._bar.setValue(round(ratio * 1000))
        self._bar.setTextVisible(False)
        self._bar.setMinimumWidth(0)
        self._bar.setFixedHeight(4)
        self._bar.setToolTip(tooltip)
        lay.addWidget(self._bar)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        if self._badge is not None:
            self._badge.refresh_theme()
            return
        pal = get_palette()
        tone = {'pending': 'muted', 'running': 'blue', 'done': 'green'}.get(self._status, 'muted')
        spec = pal.tones.get(tone, pal.tones['muted'])
        text_color = pal.text_muted if self._status == 'pending' else spec.text
        weight = '500' if self._status == 'pending' else '600'
        track_bg = 'rgba(255, 255, 255, 0.12)' if pal.is_dark else 'rgba(15, 23, 42, 0.09)'
        if self._main_lbl is not None:
            self._main_lbl.setStyleSheet(
                f'color: {text_color}; font-size: 12px; font-weight: {weight}; background: transparent; border: none;'
            )
        if self._pct_lbl is not None:
            self._pct_lbl.setStyleSheet(
                f'color: {text_color}; font-size: 11px; font-weight: {weight}; background: transparent; border: none;'
            )
        if self._bar is not None:
            self._bar.setStyleSheet(
                f'QProgressBar#plannerRowProgressBar {{'
                f' background-color: {track_bg};'
                f' border: none;'
                f' border-radius: 2px;'
                f'}}'
                f'QProgressBar#plannerRowProgressBar::chunk {{'
                f' background-color: {spec.accent};'
                f' border-radius: 2px;'
                f'}}'
            )


class PlanStageHeaderWidget(QFrame):
    """Tab 2 刷本计划的跨列分组头行（标识代理人顺位阶段或全局沉底阶段）。"""

    def __init__(
        self,
        lead_badge: str,
        lead_tone: str,
        title: str,
        subtitle: str = '',
        status_text: str = '',
        status_tone: str = 'muted',
        metrics_text: str = '',
        accent_tone: str = 'blue',
        progress_text: str = '',
        progress_tone: str = 'muted',
        sub_level: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName('plannerStageHeader')
        self._accent_tone = accent_tone
        self._sub_level = sub_level

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stripe = QFrame(self)
        self._stripe.setObjectName('plannerStageStripe')
        self._stripe.setFixedWidth(3 if sub_level else 4)
        outer.addWidget(self._stripe)

        body = QHBoxLayout()
        body.setContentsMargins(18 if sub_level else 10, 4, 16, 4)
        body.setSpacing(8)
        body.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lead_badge = BadgeLabel(lead_badge, tone=lead_tone, compact=True, parent=self)
        body.addWidget(self.lead_badge)

        self.title_label = QLabel(title, self)
        body.addWidget(self.title_label)

        self.subtitle_label = ElidedLabel(subtitle, self) if subtitle else None
        if self.subtitle_label is not None:
            self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.subtitle_label.setToolTip(subtitle)
            body.addWidget(self.subtitle_label, stretch=1)
        else:
            body.addStretch(1)

        self.status_badge = (
            BadgeLabel(status_text, tone=status_tone, compact=True, parent=self)
            if status_text
            else None
        )
        if self.status_badge is not None:
            body.addWidget(self.status_badge)

        self.progress_badge = (
            BadgeLabel(progress_text, tone=progress_tone, compact=True, parent=self)
            if progress_text
            else None
        )
        if self.progress_badge is not None:
            body.addWidget(self.progress_badge)

        self.metrics_label = QLabel(metrics_text, self) if metrics_text else None
        if self.metrics_label is not None:
            body.addWidget(self.metrics_label)

        outer.addLayout(body, stretch=1)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        accent_spec = pal.tones.get(self._accent_tone, pal.tones['blue'])
        header_bg = pal.subtle_bg if self._sub_level else pal.kpi_bg
        title_size = '12.5px' if self._sub_level else '13px'
        title_weight = '600' if self._sub_level else '700'
        self.setStyleSheet(
            f'QFrame#plannerStageHeader {{'
            f' background-color: {header_bg};'
            f' border-top: 1px solid {pal.subtle_border};'
            f' border-bottom: 1px solid {pal.subtle_border};'
            f' border-left: none; border-right: none;'
            f'}}'
        )
        self._stripe.setStyleSheet(
            f'QFrame#plannerStageStripe {{ background-color: {accent_spec.accent}; border: none; }}'
        )
        self.lead_badge.refresh_theme()
        self.title_label.setStyleSheet(
            f'color: {pal.text_primary}; font-size: {title_size}; font-weight: {title_weight}; background: transparent; border: none;'
        )
        if self.subtitle_label is not None:
            self.subtitle_label.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )
        if self.status_badge is not None:
            self.status_badge.refresh_theme()
        if self.progress_badge is not None:
            self.progress_badge.refresh_theme()
        if self.metrics_label is not None:
            self.metrics_label.setStyleSheet(
                f'color: {pal.text_secondary}; font-size: 12px; font-weight: 600; background: transparent; border: none;'
            )


class PlanPhaseStrip(QFrame):
    """刷本计划页「按养成阶段」模式的横向三步阶段总览条（阶段卡片横排 + 底部紧凑合计行）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('plannerPhaseStrip')
        self._row_widgets: list[tuple[QFrame, BadgeLabel, QLabel, QLabel, QLabel, BadgeLabel]] = []
        self._total_text: str = ''

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(10, 8, 10, 7)
        self._root.setSpacing(6)

        self._rows_host = QWidget(self)
        self._rows_host.setStyleSheet('background: transparent; border: none;')
        self._rows_layout = QHBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(8)
        self._root.addWidget(self._rows_host)

        self.total_label = QLabel('', self)
        self._root.addWidget(self.total_label)

        self.setVisible(False)
        self.refresh_theme()

    def _clear_rows(self) -> None:
        self._row_widgets.clear()
        clear_layout_widgets(self._rows_layout)

    def set_phases(
        self,
        rows: list[tuple[str, str, str, str, str, str]],
        total_text: str,
    ) -> None:
        """`rows` 项为 `(序号徽标, 阶段名, 人数文本, 电量文本, 状态文本, 状态色调)`。"""
        self._clear_rows()
        for badge_text, title, agents_text, stamina_text, status_text, status_tone in rows:
            card = QFrame(self._rows_host)
            card.setObjectName('plannerPhaseStepCard')
            v = QVBoxLayout(card)
            v.setContentsMargins(10, 6, 10, 6)
            v.setSpacing(4)

            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 0)
            top.setSpacing(6)
            badge = BadgeLabel(badge_text, tone='blue', compact=True, parent=card)
            top.addWidget(badge)
            title_lbl = ElidedLabel(title, card)
            title_lbl.setToolTip(title)
            top.addWidget(title_lbl, stretch=1)
            tone = status_tone if status_tone in get_palette().tones else 'muted'
            status_badge = BadgeLabel(status_text, tone=tone, compact=True, parent=card)
            top.addWidget(status_badge)
            v.addLayout(top)

            bot = QHBoxLayout()
            bot.setContentsMargins(0, 0, 0, 0)
            bot.setSpacing(8)
            agents_lbl = QLabel(agents_text, card)
            bot.addWidget(agents_lbl)
            stamina_lbl = QLabel(stamina_text, card)
            bot.addWidget(stamina_lbl)
            bot.addStretch(1)
            v.addLayout(bot)

            self._rows_layout.addWidget(card, stretch=1)
            self._row_widgets.append((card, badge, title_lbl, agents_lbl, stamina_lbl, status_badge))

        self._total_text = total_text
        self.total_label.setText(total_text)
        self.total_label.setVisible(bool(total_text))
        self.refresh_theme()

    def refresh_theme(self) -> None:
        pal = get_palette()
        self.setStyleSheet(
            f'QFrame#plannerPhaseStrip {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        card_qss = (
            f'QFrame#plannerPhaseStepCard {{'
            f' background-color: {pal.kpi_bg};'
            f' border: 1px solid {pal.kpi_border};'
            f' border-radius: 7px;'
            f'}}'
        )
        for card, badge, title_lbl, agents_lbl, stamina_lbl, status_badge in self._row_widgets:
            card.setStyleSheet(card_qss)
            badge.refresh_theme()
            title_lbl.setStyleSheet(
                f'color: {pal.text_primary}; font-size: 12.5px; font-weight: 700; background: transparent; border: none;'
            )
            agents_lbl.setStyleSheet(
                f'color: {pal.text_muted}; font-size: 11.5px; background: transparent; border: none;'
            )
            stamina_lbl.setStyleSheet(
                f'color: {pal.text_secondary}; font-size: 12px; font-weight: 600; background: transparent; border: none;'
            )
            status_badge.refresh_theme()
        self.total_label.setStyleSheet(
            f'color: {pal.text_muted}; font-size: 11.5px; font-weight: 500; background: transparent; border: none;'
        )

_PHASE_ORDER_BADGES: tuple[str, ...] = ('①', '②', '③')


class _PhaseOrderChip(QFrame):
    """阶段顺序编辑器中的单张阶段卡片（点击选中，再点另一张卡片交换位置）。"""

    def __init__(
        self,
        phase_key: str,
        label: str,
        editor: PhaseOrderEditor,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.phase_key = phase_key
        self._editor = editor
        self.setObjectName('phaseOrderChip')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击选中，再点击另一张阶段卡片交换两者的先后顺序')

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(5)

        self.order_label = QLabel('', self)
        self.order_label.setFixedWidth(16)
        self.order_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.order_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.order_label)

        self.name_label = QLabel(label, self)
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.name_label)

    def set_order_index(self, index: int, total: int) -> None:
        self.order_label.setText(
            _PHASE_ORDER_BADGES[index] if index < len(_PHASE_ORDER_BADGES) else str(index + 1)
        )

    def set_selected(self, selected: bool) -> None:
        self.setProperty('selected', 'true' if selected else 'false')
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self._editor.click_chip(self.phase_key)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class PhaseOrderEditor(QFrame):
    """阶段顺序编辑器：三张阶段卡片横向排列，点选任意两张卡片即可交换先后顺序（支持任意排列）。"""

    order_changed = Signal(list)

    def __init__(
        self,
        items: list[tuple[str, str]] | tuple[tuple[str, str], ...],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName('phaseOrderEditor')
        self.setStyleSheet('QFrame#phaseOrderEditor { background: transparent; border: none; }')
        self._default_keys = [key for key, _ in items]
        self._keys = list(self._default_keys)
        self._chips: dict[str, _PhaseOrderChip] = {}
        self._selected_key: str | None = None
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(5)
        for key, label in items:
            self._chips[key] = _PhaseOrderChip(key, label, self, self)
        self.hint_label = QLabel('点选两张交换', self)
        self.hint_label.setToolTip('先点击一张阶段卡片选中，再点击另一张卡片，两者位置立即互换')
        self.refresh_theme()
        self._relayout()
        self.setToolTip('点击两张阶段卡片交换先后顺序，支持三阶段任意排列')

    def order(self) -> list[str]:
        return list(self._keys)

    def selected_key(self) -> str | None:
        return self._selected_key

    def set_order(self, keys: list[str] | tuple[str, ...], *, emit: bool = False) -> None:
        cleaned: list[str] = []
        for key in keys:
            key_text = str(key)
            if key_text in self._chips and key_text not in cleaned:
                cleaned.append(key_text)
        for key in self._default_keys:
            if key not in cleaned:
                cleaned.append(key)
        changed = cleaned != self._keys
        self._keys = cleaned
        self._selected_key = None
        self._relayout()
        if changed and emit:
            self.order_changed.emit(list(self._keys))

    def click_chip(self, key: str) -> None:
        """点击阶段卡片：首次选中并高亮；再点另一张交换位置；再点自身取消选中。"""
        if not self.isEnabled() or key not in self._keys:
            return
        if self._selected_key is None:
            self._selected_key = key
            self._refresh_selection()
            return
        if self._selected_key == key:
            self._selected_key = None
            self._refresh_selection()
            return
        first = self._keys.index(self._selected_key)
        second = self._keys.index(key)
        self._keys[first], self._keys[second] = self._keys[second], self._keys[first]
        self._selected_key = None
        self._relayout()
        self.order_changed.emit(list(self._keys))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            if not self.isEnabled() and self._selected_key is not None:
                self._selected_key = None
                self._refresh_selection()
            self.refresh_theme()

    def _refresh_selection(self) -> None:
        for key, chip in self._chips.items():
            chip.set_selected(key == self._selected_key)

    def _relayout(self) -> None:
        for chip in self._chips.values():
            self._layout.removeWidget(chip)
        self._layout.removeWidget(self.hint_label)
        total = len(self._keys)
        for idx, key in enumerate(self._keys):
            chip = self._chips[key]
            chip.set_order_index(idx, total)
            self._layout.addWidget(chip)
        self._layout.addWidget(self.hint_label)
        self._refresh_selection()

    def refresh_theme(self) -> None:
        pal = get_palette()
        blue = pal.tones['blue']
        enabled = self.isEnabled()
        chip_cursor = Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
        chip_bg = pal.kpi_bg if enabled else pal.subtle_bg
        chip_border = pal.card_border if enabled else pal.subtle_border
        order_color = blue.text if enabled else pal.text_disabled
        name_color = pal.text_primary if enabled else pal.text_disabled
        hint_color = pal.text_muted if enabled else pal.text_disabled
        for key in self._keys:
            chip = self._chips[key]
            chip.setCursor(chip_cursor)
            chip.setStyleSheet(
                f'QFrame#phaseOrderChip {{ background-color: {chip_bg};'
                f' border: 1px solid {chip_border}; border-radius: 10px; }}'
                f'QFrame#phaseOrderChip[selected="true"] {{ background-color: {blue.bg};'
                f' border: 1px solid {blue.accent}; }}'
            )
            chip.order_label.setStyleSheet(
                f'color: {order_color}; font-size: 12px; font-weight: 700; background: transparent; border: none;'
            )
            chip.name_label.setStyleSheet(
                f'color: {name_color}; font-size: 12.5px; font-weight: 600;'
                ' background: transparent; border: none;'
            )
        self.hint_label.setStyleSheet(
            f'color: {hint_color}; font-size: 11.5px; background: transparent; border: none;'
        )
