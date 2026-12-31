"""粘贴或从文件导入浏览器采集快照 JSON（cultivate_snapshot_v1）的对话框。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    MessageBoxBase,
    PlainTextEdit,
    PushButton,
    SubtitleLabel,
    qconfig,
)

from ..core.snapshot import CultivateSnapshot, SnapshotParseError
from .styles import get_palette


class SnapshotImportDialog(MessageBoxBase):
    """手动粘贴 JSON 或选择本地 JSON 文件导入养成快照。"""

    def __init__(
        self,
        parent=None,
        *,
        last_json: str = '',
        last_summary: str = '',
        on_open_guide: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.parsed_snapshot: CultivateSnapshot | None = None
        self._last_json: str = (last_json or '').strip()
        self._on_open_guide = on_open_guide
        self._status_tone: str = 'idle'
        self._theme_connected: bool = False

        self.viewLayout.setSpacing(10)
        self.viewLayout.addWidget(SubtitleLabel('导入官方养成快照 JSON', self))

        tip = CaptionLabel(
            '在浏览器官方养成指南页完成「采集快照数据」与「复制快照 JSON」后，点击「读取剪贴板」或选择本地文件导入。'
            '纯本地离线解析，不监听端口、不含任何账号 Cookie。',
            self,
        )
        tip.setWordWrap(True)
        self.viewLayout.addWidget(tip)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.paste_btn = PushButton(FluentIcon.PASTE, '读取剪贴板', self)
        self.paste_btn.clicked.connect(self._on_paste_clipboard)
        btn_row.addWidget(self.paste_btn)

        self.file_btn = PushButton(FluentIcon.FOLDER, '从 JSON 文件加载', self)
        self.file_btn.clicked.connect(self._on_open_file)
        btn_row.addWidget(self.file_btn)

        self.load_last_btn = PushButton(FluentIcon.HISTORY, '载入上次快照', self)
        self.load_last_btn.setVisible(bool(self._last_json))
        self.load_last_btn.clicked.connect(self._on_load_last_snapshot)
        btn_row.addWidget(self.load_last_btn)
        btn_row.addStretch(1)

        self.guide_btn = PushButton(FluentIcon.DOWNLOAD, '安装采集脚本', self)
        self.guide_btn.setToolTip('打开浏览器脚本管理器与配套采集脚本三步配置引导')
        self.guide_btn.clicked.connect(self._on_guide_clicked)
        btn_row.addWidget(self.guide_btn)
        self.viewLayout.addLayout(btn_row)

        self.json_edit = PlainTextEdit(self)
        self.json_edit.setPlaceholderText('粘贴 {"schema": "cultivate_snapshot_v1", ...} JSON 内容...')
        self.json_edit.setFixedHeight(200)
        self.json_edit.textChanged.connect(self._on_text_changed)
        self.viewLayout.addWidget(self.json_edit)

        default_status = (
            f'当前已保存快照：{last_summary}（直接取消将保留现有快照，点击「载入上次快照」可查看原 JSON）'
            if last_summary
            else '等待粘贴快照 JSON...'
        )
        self._default_status = default_status
        self._status_box = QFrame(self)
        self._status_box.setObjectName('snapshotImportStatusBox')
        sb_lay = QVBoxLayout(self._status_box)
        sb_lay.setContentsMargins(10, 7, 10, 7)
        self.status_label = CaptionLabel(default_status, self._status_box)
        self.status_label.setWordWrap(True)
        sb_lay.addWidget(self.status_label)
        self.viewLayout.addWidget(self._status_box)
        self._apply_status_tone('idle')
        try:
            qconfig.themeChanged.connect(self.refresh_theme)
            self._theme_connected = True
        except (AttributeError, RuntimeError):
            self._theme_connected = False

        self.yesButton.setText('确认导入')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(580)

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

    def refresh_theme(self) -> None:
        self._apply_status_tone(self._status_tone)

    def _apply_status_tone(self, tone: str) -> None:
        self._status_tone = tone
        pal = get_palette()
        if tone in ('green', 'red'):
            spec = pal.tones[tone]
            self._status_box.setStyleSheet(
                f'QFrame#snapshotImportStatusBox {{'
                f' background-color: {spec.bg};'
                f' border: 1px solid {spec.border};'
                f' border-radius: 7px;'
                f'}}'
            )
            self.status_label.setStyleSheet(
                f'color: {spec.text}; font-weight: 600; background: transparent; border: none;'
            )
        else:
            self._status_box.setStyleSheet(
                f'QFrame#snapshotImportStatusBox {{'
                f' background-color: {pal.subtle_bg};'
                f' border: 1px solid {pal.subtle_border};'
                f' border-radius: 7px;'
                f'}}'
            )
            self.status_label.setStyleSheet(
                f'color: {pal.text_muted}; background: transparent; border: none;'
            )

    def _on_load_last_snapshot(self) -> None:
        if self._last_json:
            self.json_edit.setPlainText(self._last_json)

    def _on_guide_clicked(self) -> None:
        if self._on_open_guide is not None:
            self._on_open_guide()
            return
        from .userscript_guide_dialog import UserscriptGuideDialog

        dlg = UserscriptGuideDialog(parent=self.window())
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()

    def _on_paste_clipboard(self) -> None:
        cb = QApplication.clipboard()
        text = cb.text() if cb is not None else ''
        if not text.strip():
            self._set_error('剪贴板当前为空，请先在浏览器采集器中完成「采集快照数据」并点击「复制快照 JSON」。')
            return
        self.json_edit.setPlainText(text)

    def _on_open_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            '选择养成快照 JSON 文件',
            '',
            'JSON 文件 (*.json);;所有文件 (*)',
        )
        if not file_path:
            return
        try:
            content = Path(file_path).read_text(encoding='utf-8')
            self.json_edit.setPlainText(content)
        except OSError as exc:
            self._set_error(f'读取文件失败：{exc}')

    def _on_text_changed(self) -> None:
        raw = self.json_edit.toPlainText().strip()
        if not raw:
            self.parsed_snapshot = None
            self._apply_status_tone('idle')
            self.status_label.setText(self._default_status)
            return
        try:
            snap = CultivateSnapshot.from_json_text(raw)
        except SnapshotParseError as exc:
            self.parsed_snapshot = None
            self._set_error(str(exc))
            return
        self.parsed_snapshot = snap
        role_txt = (
            f'{snap.role.nickname} ({snap.role.region}, Lv.{snap.role.level})'
            if snap.role
            else '未含绳匠昵称'
        )
        unlocked_cnt = sum(1 for a in snap.avatars if a.unlocked)
        self._apply_status_tone('green')
        self.status_label.setText(
            f'快照校验通过：{role_txt} · 已拥有代理人 {unlocked_cnt} 位（总计 {len(snap.avatars)} 位）'
            f' · 背包库存 {len(snap.inventory_by_name)} 项 · 核心映射 {len(snap.avatar_materials)} 位'
        )

    def _set_error(self, msg: str) -> None:
        self._apply_status_tone('red')
        self.status_label.setText(f'校验失败：{msg}')

    def validate(self) -> bool:
        if self.parsed_snapshot is not None:
            return True
        self._on_text_changed()
        return self.parsed_snapshot is not None
