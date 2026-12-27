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
    SubtitleLabel,
)

from .. import const
from .styles import BadgeLabel, get_palette


class UserscriptGuideDialog(MessageBoxBase):
    """三步式采集器安装与打开引导弹窗：装管理器 → 直装脚本 → 打开官方养成页。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        pal = get_palette()

        self.viewLayout.setSpacing(10)
        self.viewLayout.addWidget(SubtitleLabel('配置浏览器采集脚本', self))

        intro = CaptionLabel(
            '插件本体纯离线运行，不包含账号登录或网络请求；需在常用浏览器配置配套采集脚本，'
            '在官方养成指南页采集并复制快照 JSON 后回到插件导入。',
            self,
        )
        intro.setWordWrap(True)
        self.viewLayout.addWidget(intro)

        # 步骤 1：安装脚本管理器
        self.scriptcat_btn = PushButton(FluentIcon.GLOBE, '打开 ScriptCat（推荐）', self)
        self.scriptcat_btn.setToolTip(f'打开 ScriptCat（脚本猫）官网：{const.SCRIPTCAT_HOME_URL}')
        self.scriptcat_btn.clicked.connect(
            lambda _c=False: self._open_url(const.SCRIPTCAT_HOME_URL, '已通过默认浏览器打开 ScriptCat 官网。')
        )

        self.tampermonkey_btn = PushButton(FluentIcon.LINK, '打开 Tampermonkey', self)
        self.tampermonkey_btn.setToolTip(f'打开 Tampermonkey 官网：{const.TAMPERMONKEY_HOME_URL}')
        self.tampermonkey_btn.clicked.connect(
            lambda _c=False: self._open_url(const.TAMPERMONKEY_HOME_URL, '已通过默认浏览器打开 Tampermonkey 官网。')
        )

        self.viewLayout.addWidget(
            self._build_step_card(
                step_tag='步骤 1',
                tag_tone='blue',
                title='安装浏览器脚本管理器（首次仅需一次）',
                desc='在常用浏览器安装 ScriptCat（脚本猫）或 Tampermonkey 扩展；Chrome / Edge 请在扩展管理页开启「开发者模式 / 允许用户脚本」。',
                buttons=[self.scriptcat_btn, self.tampermonkey_btn],
            )
        )

        # 步骤 2：安装采集脚本（jsDelivr 国内优先 + GitHub Raw 备用 + 复制链接）
        self.install_jsdelivr_btn = PrimaryPushButton(FluentIcon.DOWNLOAD, '浏览器安装脚本（jsDelivr）', self)
        self.install_jsdelivr_btn.setToolTip(f'通过 jsDelivr 镜像打开脚本安装页：{const.USERSCRIPT_JSDELIVR_URL}')
        self.install_jsdelivr_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.USERSCRIPT_JSDELIVR_URL,
                '已通过默认浏览器打开脚本链接（jsDelivr）；脚本管理器将自动弹出安装确认页。',
            )
        )

        self.install_github_btn = PushButton(FluentIcon.LINK, 'GitHub 备用链', self)
        self.install_github_btn.setToolTip(f'通过 GitHub Raw 打开脚本安装页：{const.USERSCRIPT_GITHUB_RAW_URL}')
        self.install_github_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.USERSCRIPT_GITHUB_RAW_URL,
                '已通过默认浏览器打开脚本备用链接（GitHub Raw）。',
            )
        )

        self.copy_link_btn = PushButton(FluentIcon.COPY, '复制安装链接', self)
        self.copy_link_btn.setToolTip('复制 jsDelivr 脚本安装链接，可在脚本管理器「链接导入」中粘贴')
        self.copy_link_btn.clicked.connect(self._on_copy_install_url)

        self.viewLayout.addWidget(
            self._build_step_card(
                step_tag='步骤 2',
                tag_tone='cyan',
                title='安装配套采集脚本（支持自动更新）',
                desc='点击安装将在已启用脚本管理器的浏览器中弹出安装确认页；若直接显示代码文本，可复制链接在脚本管理器中选择「链接导入」。',
                buttons=[self.install_jsdelivr_btn, self.install_github_btn, self.copy_link_btn],
            )
        )

        # 步骤 3：打开官方养成页采集并导入
        self.open_cn_btn = PushButton(FluentIcon.GLOBE, '打开国服养成页（米游社）', self)
        self.open_cn_btn.setToolTip(f'打开国服官方养成指南页：{const.OFFICIAL_GUIDE_CN_URL}')
        self.open_cn_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.OFFICIAL_GUIDE_CN_URL,
                '已打开国服官方养成指南页，采集复制后返回插件点击「从剪贴板导入」。',
            )
        )

        self.open_global_btn = PushButton(FluentIcon.GLOBE, '打开国际服养成页（HoYoLAB）', self)
        self.open_global_btn.setToolTip(f'打开国际服官方养成指南页：{const.OFFICIAL_GUIDE_GLOBAL_URL}')
        self.open_global_btn.clicked.connect(
            lambda _c=False: self._open_url(
                const.OFFICIAL_GUIDE_GLOBAL_URL,
                '已打开国际服官方养成指南页，采集复制后返回插件点击「从剪贴板导入」。',
            )
        )

        self.viewLayout.addWidget(
            self._build_step_card(
                step_tag='步骤 3',
                tag_tone='green',
                title='打开官方养成指南页采集并导入',
                desc='登录对应区服官方养成指南页，点击右下角「采集至 OneDragon」完成采集与复制，回到本页点击「从剪贴板导入」。',
                buttons=[self.open_cn_btn, self.open_global_btn],
            )
        )

        self.status_label = CaptionLabel('完成上述步骤后关闭本窗口即可开始导入快照。', self)
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(f'color: {pal.text_muted}; background: transparent; border: none;')
        self.viewLayout.addWidget(self.status_label)

        self.yesButton.setText('完成')
        self.cancelButton.hide()
        self.widget.setMinimumWidth(600)

    def _build_step_card(
        self,
        *,
        step_tag: str,
        tag_tone: str,
        title: str,
        desc: str,
        buttons: list[QWidget],
    ) -> QFrame:
        pal = get_palette()
        card = QFrame(self)
        card.setObjectName('userscriptGuideStepCard')
        card.setStyleSheet(
            f'QFrame#userscriptGuideStepCard {{'
            f' background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
            f'}}'
        )
        outer = QVBoxLayout(card)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        hdr.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        hdr.addWidget(BadgeLabel(step_tag, tone=tag_tone, compact=True, parent=card))
        title_lbl = QLabel(title, card)
        title_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-size: 13px; font-weight: 700; background: transparent; border: none;'
        )
        hdr.addWidget(title_lbl)
        hdr.addStretch(1)
        outer.addLayout(hdr)

        desc_lbl = QLabel(desc, card)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(
            f'color: {pal.text_secondary}; font-size: 12px; background: transparent; border: none;'
        )
        outer.addWidget(desc_lbl)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.setSpacing(8)
        for btn in buttons:
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        outer.addLayout(btn_row)
        return card

    def _set_status(self, text: str, tone: str = 'green') -> None:
        pal = get_palette()
        spec = pal.tones.get(tone, pal.tones['muted'])
        self.status_label.setStyleSheet(f'color: {spec.text}; background: transparent; border: none;')
        self.status_label.setText(text)

    def _open_url(self, url: str, message: str) -> None:
        QDesktopServices.openUrl(QUrl(url))
        self._set_status(message, tone='blue')

    def _on_copy_install_url(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(const.USERSCRIPT_JSDELIVR_URL)
        self._set_status(
            '已复制脚本安装链接（jsDelivr），可在脚本管理器中选择「链接导入」并粘贴安装。',
            tone='green',
        )
