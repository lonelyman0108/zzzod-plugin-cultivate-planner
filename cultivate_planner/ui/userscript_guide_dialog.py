"""浏览器配套采集脚本配置引导对话框（纯离线跳转 + 剪贴板复制，无网络请求与端口监听）。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    MessageBoxBase,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    SubtitleLabel,
    qconfig,
)

from .. import const
from .styles import BadgeLabel, get_palette


class UserscriptGuideDialog(MessageBoxBase):
    """三步式采集器安装与打开引导弹窗：装管理器 → 直装脚本 → 打开官方养成页。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._step_cards: list[QFrame] = []
        self._step_badges: list[BadgeLabel] = []
        self._step_titles: list[QLabel] = []
        self._step_descs: list[QLabel] = []
        self._status_tone: str = 'muted'
        self._theme_connected: bool = False

        self.viewLayout.setSpacing(8)
        self.viewLayout.addWidget(SubtitleLabel('配置浏览器采集脚本', self))

        intro = CaptionLabel(
            '插件本体纯离线运行，不包含账号登录或网络请求；需在常用浏览器配置配套采集脚本，'
            '在官方养成指南页采集并复制快照 JSON 后回到插件导入。',
            self,
        )
        intro.setWordWrap(True)
        self.viewLayout.addWidget(intro)

        # 步骤卡片放入 Fluent 透明滚动容器：正常窗口高度下完整展示无滚动条，小屏/高 DPI 自动平滑滚动
        self._scroll = ScrollArea(self)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.enableTransparentBackground()
        steps_host = QWidget(self._scroll)
        steps_host.setStyleSheet('background: transparent; border: none;')
        steps_layout = QVBoxLayout(steps_host)
        steps_layout.setContentsMargins(0, 0, 0, 0)
        steps_layout.setSpacing(8)

        # 步骤 1：安装脚本管理器
        self.scriptcat_btn = PushButton(FluentIcon.GLOBE, '打开 ScriptCat（推荐）', steps_host)
        self.scriptcat_btn.setToolTip(f'打开 ScriptCat（脚本猫）官网：{const.SCRIPTCAT_HOME_URL}')
        self.scriptcat_btn.clicked.connect(
            lambda _c=False: self._open_url(const.SCRIPTCAT_HOME_URL, '已通过默认浏览器打开 ScriptCat 官网。')
        )

        self.tampermonkey_btn = PushButton(FluentIcon.LINK, '打开 Tampermonkey', steps_host)
        self.tampermonkey_btn.setToolTip(f'打开 Tampermonkey 官网：{const.TAMPERMONKEY_HOME_URL}')
        self.tampermonkey_btn.clicked.connect(
            lambda _c=False: self._open_url(const.TAMPERMONKEY_HOME_URL, '已通过默认浏览器打开 Tampermonkey 官网。')
        )

        steps_layout.addWidget(
            self._build_step_card(
                parent_widget=steps_host,
                step_tag='步骤 1',
                tag_tone='blue',
                title='安装浏览器脚本管理器（首次仅需一次）',
                desc='在常用浏览器安装 ScriptCat（脚本猫）或 Tampermonkey 扩展；Chrome / Edge 请在扩展管理页开启「开发者模式 / 允许用户脚本」。',
                buttons=[self.scriptcat_btn, self.tampermonkey_btn],
            )
        )

        # 步骤 2：安装采集脚本（jsDelivr 国内优先 + GitHub Raw 备用 + 复制链接）
        self.install_jsdelivr_btn = PrimaryPushButton(FluentIcon.DOWNLOAD, '浏览器安装脚本（jsDelivr）', steps_host)
        self.install_jsdelivr_btn.setToolTip(f'通过 jsDelivr 镜像打开脚本安装页：{const.USERSCRIPT_JSDELIVR_URL}')
        self.install_jsdelivr_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.USERSCRIPT_JSDELIVR_URL,
                '已通过默认浏览器打开脚本链接（jsDelivr）；脚本管理器将自动弹出安装确认页。',
            )
        )

        self.install_github_btn = PushButton(FluentIcon.LINK, 'GitHub 备用链', steps_host)
        self.install_github_btn.setToolTip(f'通过 GitHub Raw 打开脚本安装页：{const.USERSCRIPT_GITHUB_RAW_URL}')
        self.install_github_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.USERSCRIPT_GITHUB_RAW_URL,
                '已通过默认浏览器打开脚本备用链接（GitHub Raw）。',
            )
        )

        self.copy_link_btn = PushButton(FluentIcon.COPY, '复制安装链接', steps_host)
        self.copy_link_btn.setToolTip('复制 jsDelivr 脚本安装链接，可在脚本管理器「链接导入」中粘贴')
        self.copy_link_btn.clicked.connect(self._on_copy_install_url)

        steps_layout.addWidget(
            self._build_step_card(
                parent_widget=steps_host,
                step_tag='步骤 2',
                tag_tone='cyan',
                title='安装配套采集脚本（支持自动更新）',
                desc='点击安装将在已启用脚本管理器的浏览器中弹出安装确认页；若直接显示代码文本，可复制链接在脚本管理器中选择「链接导入」。',
                buttons=[self.install_jsdelivr_btn, self.install_github_btn, self.copy_link_btn],
            )
        )

        # 步骤 3：打开官方养成页采集并导入
        self.open_cn_btn = PushButton(FluentIcon.GLOBE, '打开国服养成页（米游社）', steps_host)
        self.open_cn_btn.setToolTip(f'打开国服官方养成指南页：{const.OFFICIAL_GUIDE_CN_URL}')
        self.open_cn_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.OFFICIAL_GUIDE_CN_URL,
                '已打开国服官方养成指南页，采集复制后返回插件点击「从剪贴板导入」。',
            )
        )

        self.open_global_btn = PushButton(FluentIcon.GLOBE, '打开国际服养成页（HoYoLAB）', steps_host)
        self.open_global_btn.setToolTip(f'打开国际服官方养成指南页：{const.OFFICIAL_GUIDE_GLOBAL_URL}')
        self.open_global_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.OFFICIAL_GUIDE_GLOBAL_URL,
                '已打开国际服官方养成指南页，采集复制后返回插件点击「从剪贴板导入」。',
            )
        )

        steps_layout.addWidget(
            self._build_step_card(
                parent_widget=steps_host,
                step_tag='步骤 3',
                tag_tone='green',
                title='打开官方养成指南页采集并导入',
                desc='登录对应区服官方养成指南页，点击右下角「采集至 OneDragon」完成采集与复制，回到本页点击「从剪贴板导入」。',
                buttons=[self.open_cn_btn, self.open_global_btn],
            )
        )

        self._scroll.setWidget(steps_host)
        self.widget.setMinimumWidth(616)
        steps_host.setMinimumWidth(556)
        steps_layout.activate()
        steps_host.adjustSize()
        ideal_steps_h = max(steps_host.sizeHint().height(), steps_host.height()) + 16
        parent_h = parent.height() if parent is not None and parent.height() > 0 else 760
        max_steps_h = max(260, min(480, parent_h - 170))
        self._scroll.setMinimumHeight(min(ideal_steps_h, max_steps_h))
        self._scroll.setMaximumHeight(max_steps_h)
        self.viewLayout.addWidget(self._scroll)

        self.status_label = CaptionLabel('完成上述步骤后关闭本窗口即可开始导入快照。', self)
        self.status_label.setWordWrap(True)
        self.viewLayout.addWidget(self.status_label)

        self.yesButton.setText('完成')
        self.hideCancelButton()
        self.setClosableOnMaskClicked(True)

        self.refresh_theme()
        try:
            qconfig.themeChanged.connect(self.refresh_theme)
            self._theme_connected = True
        except (AttributeError, RuntimeError):
            self._theme_connected = False

    def done(self, result: int) -> None:
        self._disconnect_theme()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._disconnect_theme()
        super().closeEvent(event)

    def _disconnect_theme(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        try:
            qconfig.themeChanged.disconnect(self.refresh_theme)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _build_step_card(
        self,
        *,
        parent_widget: QWidget,
        step_tag: str,
        tag_tone: str,
        title: str,
        desc: str,
        buttons: list[QWidget],
    ) -> QFrame:
        card = QFrame(parent_widget)
        card.setObjectName('userscriptGuideStepCard')
        outer = QVBoxLayout(card)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(5)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        hdr.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        badge = BadgeLabel(step_tag, tone=tag_tone, compact=True, parent=card)
        hdr.addWidget(badge)
        title_lbl = QLabel(title, card)
        hdr.addWidget(title_lbl)
        hdr.addStretch(1)
        outer.addLayout(hdr)

        desc_lbl = QLabel(desc, card)
        desc_lbl.setWordWrap(True)
        outer.addWidget(desc_lbl)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.setSpacing(8)
        for btn in buttons:
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        outer.addLayout(btn_row)

        self._step_cards.append(card)
        self._step_badges.append(badge)
        self._step_titles.append(title_lbl)
        self._step_descs.append(desc_lbl)
        return card

    def refresh_theme(self) -> None:
        pal = get_palette()
        card_qss = (
            f'QFrame#userscriptGuideStepCard {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        title_qss = (
            f'color: {pal.text_primary}; font-size: 13px; font-weight: 700; background: transparent; border: none;'
        )
        desc_qss = f'color: {pal.text_secondary}; font-size: 12px; background: transparent; border: none;'
        for card in self._step_cards:
            card.setStyleSheet(card_qss)
        for badge in self._step_badges:
            badge.refresh_theme()
        for lbl in self._step_titles:
            lbl.setStyleSheet(title_qss)
        for lbl in self._step_descs:
            lbl.setStyleSheet(desc_qss)
        self._apply_status_style()

    def _apply_status_style(self) -> None:
        pal = get_palette()
        if self._status_tone == 'muted':
            color = pal.text_muted
        else:
            color = pal.tones.get(self._status_tone, pal.tones['muted']).text
        self.status_label.setStyleSheet(f'color: {color}; background: transparent; border: none;')

    def _set_status(self, text: str, tone: str = 'green') -> None:
        self._status_tone = tone
        self._apply_status_style()
        self.status_label.setText(text)

    def _open_url(self, url: str, message: str) -> None:
        if QDesktopServices.openUrl(QUrl(url)):
            self._set_status(message, tone='blue')
        else:
            self._set_status(f'未能自动拉起默认浏览器，请手动访问或复制链接：{url}', tone='amber')

    def _on_copy_install_url(self) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            self._set_status('未能访问系统剪贴板，请直接点击上方安装链接打开浏览器。', tone='amber')
            return
        cb.setText(const.USERSCRIPT_JSDELIVR_URL)
        self._set_status(
            '已复制脚本安装链接（jsDelivr），可在脚本管理器中选择「链接导入」并粘贴安装。',
            tone='green',
        )
