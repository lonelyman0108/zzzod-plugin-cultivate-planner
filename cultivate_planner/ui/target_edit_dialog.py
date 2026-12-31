"""配置单个代理人培养目标的对话框。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIcon,
    MessageBoxBase,
    PushButton,
    SpinBox,
    StrongBodyLabel,
    SubtitleLabel,
    qconfig,
)

from ..core.models import (
    CORE_SKILL_LABELS,
    NORMAL_SKILL_TYPES,
    SKILL_TYPE_LABELS,
    AvatarDetail,
    CultivateTarget,
    SkillType,
    WeaponInfo,
    WeaponPlanPolicy,
)
from ..core.offline_cost import (
    avatar_level_cap,
    format_recommended_skills_summary,
    get_agent_base_skills,
    resolve_effective_weapon,
    resolve_recommended_target_skills,
    weapon_level_cap,
)
from .styles import BadgeLabel, apply_divider_style, get_palette, make_hdivider

WEAPON_POLICY_SHORT_LABELS: dict[WeaponPlanPolicy, str] = {
    WeaponPlanPolicy.SIGNATURE_ONLY: '仅已持有专属音擎（含仓库未装备）',
    WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED: '优先已持有专属音擎，未持有则采用当前装备',
    WeaponPlanPolicy.EQUIPPED_ONLY: '始终采用当前装备音擎',
}


class TargetEditDialog(MessageBoxBase):
    """配置单个代理人的目标等级、5 项普通技、核心技与目标音擎。"""

    def __init__(
        self,
        avatars: list[AvatarDetail],
        weapons: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]],
        existing: CultivateTarget | None = None,
        mapped_avatar_ids: set[int] | None = None,
        weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY,
        strip_mindscape_bonus: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._avatars = avatars
        self._avatar_by_id = {a.avatar_id: a for a in avatars}
        self._weapons = weapons
        self._existing = existing
        self._mapped_avatar_ids = mapped_avatar_ids or set()
        self._weapon_policy = weapon_policy
        self._strip_mindscape_bonus = strip_mindscape_bonus
        self._fixed_avatar_id: int | None = existing.avatar_id if existing is not None else None
        self.avatar_combo: ComboBox | None = None
        self._summary_card: QFrame | None = None
        self._section_cards: list[QFrame] = []
        self._summary_divider: QFrame | None = None
        self._header_badges: list[BadgeLabel] = []
        self._header_name_lbl: QLabel | None = None
        self._current_info_tone: str = 'secondary'
        self._theme_connected: bool = False

        self.viewLayout.setSpacing(10)
        self.viewLayout.addWidget(SubtitleLabel('配置培养目标', self))

        # 1. 顶部统一信息卡（角色身份 + 生效音擎 + 官网方案 + 缺失映射告警）
        summary_card = QFrame(self)
        summary_card.setObjectName('targetDialogAgentCard')
        self._summary_card = summary_card
        sc_lay = QVBoxLayout(summary_card)
        sc_lay.setContentsMargins(12, 10, 12, 10)
        sc_lay.setSpacing(6)

        if existing is not None:
            sc_lay.addLayout(self._build_agent_header_row(existing.avatar_id, summary_card))
        else:
            av_row = QHBoxLayout()
            av_row.setSpacing(8)
            av_row.addWidget(BodyLabel('代理人：', summary_card))
            self.avatar_combo = ComboBox(summary_card)
            sorted_avatars = sorted(
                avatars,
                key=lambda a: (
                    0 if a.unlocked else 1,
                    0 if a.rarity == 'S' else 1,
                    -a.level,
                    a.avatar_id,
                ),
            )
            for av in sorted_avatars:
                if av.unlocked:
                    cap = avatar_level_cap(av.promotes)
                    lv_tag = 'Lv.60' if av.level >= 60 else f'Lv.{av.level}/{cap}'
                    tag = f'{lv_tag} · {av.rank}影'
                else:
                    tag = '预告' if av.is_teaser else '未拥有'
                self.avatar_combo.addItem(f'[{av.rarity}] {av.name} ({tag})', userData=av.avatar_id)
            av_row.addWidget(self.avatar_combo, stretch=1)
            sc_lay.addLayout(av_row)

        self._summary_divider = make_hdivider(summary_card)
        sc_lay.addWidget(self._summary_divider)

        self.current_info_label = CaptionLabel('', summary_card)
        self.current_info_label.setWordWrap(True)
        sc_lay.addWidget(self.current_info_label)

        self.weapon_status_label = CaptionLabel('', summary_card)
        self.weapon_status_label.setWordWrap(True)
        sc_lay.addWidget(self.weapon_status_label)

        self.recommended_info_label = CaptionLabel('', summary_card)
        self.recommended_info_label.setWordWrap(True)
        self.recommended_info_label.setVisible(False)
        sc_lay.addWidget(self.recommended_info_label)
        self.viewLayout.addWidget(summary_card)

        # 2. 快捷预设栏
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_row.addWidget(CaptionLabel('目标预设：', self))
        self.official_preset_btn = PushButton(FluentIcon.BOOK_SHELF, '官网推荐', self)
        self.official_preset_btn.setFixedHeight(30)
        self.official_preset_btn.clicked.connect(self._apply_official_recommended)
        preset_row.addWidget(self.official_preset_btn)
        for label, lv, sk, core, wlv in (
            ('60/F/技能11', 60, 11, 7, 60),
            ('60/F/技能12', 60, 12, 7, 60),
            ('60/F/技能9', 60, 9, 7, 60),
            ('60/F（不升技）', 60, 1, 7, 60),
        ):
            btn = PushButton(label, self)
            btn.setFixedHeight(30)
            btn.clicked.connect(
                lambda _checked=False, lv=lv, sk=sk, core=core, wlv=wlv: self._apply_preset(lv, sk, core, wlv)
            )
            preset_row.addWidget(btn)
        preset_row.addStretch(1)
        self.viewLayout.addLayout(preset_row)

        # 3. 等级与技能目标分区卡片
        skill_card = QFrame(self)
        skill_card.setObjectName('targetDialogSection')
        self._section_cards.append(skill_card)
        skill_outer = QVBoxLayout(skill_card)
        skill_outer.setContentsMargins(12, 10, 12, 10)
        skill_outer.setSpacing(8)
        skill_outer.addWidget(StrongBodyLabel('等级与技能目标', skill_card))

        grid_wrap = QWidget(skill_card)
        grid_wrap.setStyleSheet('background: transparent; border: none;')
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        grid.addWidget(BodyLabel('目标等级', grid_wrap), 0, 0)
        self.level_spin = SpinBox(grid_wrap)
        self.level_spin.setRange(1, 60)
        self.level_spin.setValue(existing.target_level if existing else 60)
        grid.addWidget(self.level_spin, 0, 1)

        grid.addWidget(BodyLabel('目标核心技', grid_wrap), 0, 2)
        self.core_combo = ComboBox(grid_wrap)
        for core_lv in range(1, 8):
            self.core_combo.addItem(f'核心技 {CORE_SKILL_LABELS[core_lv]}', userData=core_lv)
        init_core = existing.target_skills.get(SkillType.CORE.value, 7) if existing else 7
        self.core_combo.setCurrentIndex(max(0, min(6, init_core - 1)))
        grid.addWidget(self.core_combo, 0, 3)

        self.skill_labels: dict[int, BodyLabel] = {}
        self.skill_spins: dict[int, SpinBox] = {}
        for idx, st in enumerate(NORMAL_SKILL_TYPES):
            row = 1 + idx // 2
            col = (idx % 2) * 2
            lbl = BodyLabel(SKILL_TYPE_LABELS[st], grid_wrap)
            grid.addWidget(lbl, row, col)
            self.skill_labels[st] = lbl
            sp = SpinBox(grid_wrap)
            sp.setRange(1, 12)
            sp.setValue(existing.target_skills.get(st, 11) if existing else 11)
            grid.addWidget(sp, row, col + 1)
            self.skill_spins[st] = sp

        skill_outer.addWidget(grid_wrap)
        self.viewLayout.addWidget(skill_card)

        # 4. 音擎配置分区卡片
        wp_card = QFrame(self)
        wp_card.setObjectName('targetDialogSection')
        self._section_cards.append(wp_card)
        wp_outer = QVBoxLayout(wp_card)
        wp_outer.setContentsMargins(12, 10, 12, 10)
        wp_outer.setSpacing(8)

        self.include_weapon_cb = CheckBox('同时核算音擎养成材料', wp_card)
        self.include_weapon_cb.setChecked(existing.include_weapon if existing else True)
        wp_outer.addWidget(self.include_weapon_cb)

        wp_row = QHBoxLayout()
        wp_row.setSpacing(8)
        wp_row.addWidget(BodyLabel('目标音擎：', wp_card))
        self.weapon_combo = ComboBox(wp_card)
        wp_row.addWidget(self.weapon_combo, stretch=1)

        wp_row.addWidget(BodyLabel('目标等级', wp_card))
        self.weapon_level_spin = SpinBox(wp_card)
        self.weapon_level_spin.setRange(1, 60)
        self.weapon_level_spin.setValue(existing.target_weapon_level if existing else 60)
        wp_row.addWidget(self.weapon_level_spin)
        wp_outer.addLayout(wp_row)
        self.viewLayout.addWidget(wp_card)

        self._rebuild_weapon_combo(
            selected_wid=existing.target_weapon_id if existing else None,
        )

        self.include_weapon_cb.stateChanged.connect(self._on_weapon_toggle)
        if self.avatar_combo is not None:
            self.avatar_combo.currentIndexChanged.connect(self._on_avatar_changed)
        self.weapon_combo.currentIndexChanged.connect(self._refresh_weapon_preview)
        self.weapon_level_spin.valueChanged.connect(self._refresh_weapon_preview)
        self._on_weapon_toggle()
        self._refresh_current_info()
        self.refresh_theme()
        try:
            qconfig.themeChanged.connect(self.refresh_theme)
            self._theme_connected = True
        except (AttributeError, RuntimeError):
            self._theme_connected = False

        self.yesButton.setText('保存目标')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(660)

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
        pal = get_palette()
        card_qss = (
            f'background-color: {pal.subtle_bg};'
            f' border: 1px solid {pal.subtle_border};'
            f' border-radius: 8px;'
        )
        if self._summary_card is not None:
            self._summary_card.setStyleSheet(f'QFrame#targetDialogAgentCard {{ {card_qss} }}')
        for section in self._section_cards:
            section.setStyleSheet(f'QFrame#targetDialogSection {{ {card_qss} }}')
        if self._summary_divider is not None:
            apply_divider_style(self._summary_divider)
        for badge in self._header_badges:
            badge.refresh_theme()
        if self._header_name_lbl is not None:
            self._header_name_lbl.setStyleSheet(
                f'color: {pal.text_primary}; font-size: 15px; font-weight: 700; background: transparent; border: none;'
            )
        cur_color = (
            pal.tones[self._current_info_tone].text
            if self._current_info_tone in pal.tones
            else pal.text_secondary
        )
        self.current_info_label.setStyleSheet(f'color: {cur_color}; background: transparent; border: none;')
        self.weapon_status_label.setStyleSheet(f'color: {pal.text_secondary}; background: transparent; border: none;')
        self.recommended_info_label.setStyleSheet(
            f'color: {pal.tones["cyan"].text}; background: transparent; border: none;'
        )

    def _build_agent_header_row(self, avatar_id: int, card: QFrame) -> QHBoxLayout:
        av = self._avatar_by_id.get(avatar_id)
        top = QHBoxLayout()
        top.setSpacing(8)
        rarity = av.rarity if av and av.rarity else '?'
        name = (av.name if av else '') or (self._existing.avatar_name if self._existing else f'代理人#{avatar_id}')
        rarity_badge = BadgeLabel(rarity, tone='gold' if rarity == 'S' else 'purple', compact=True, parent=card)
        self._header_badges.append(rarity_badge)
        top.addWidget(rarity_badge)

        name_lbl = QLabel(name, card)
        self._header_name_lbl = name_lbl
        top.addWidget(name_lbl)

        if av and av.unlocked:
            rank_badge = BadgeLabel(f'{av.rank}影', tone='muted', compact=True, parent=card)
            self._header_badges.append(rank_badge)
            top.addWidget(rank_badge)
            cap = avatar_level_cap(av.promotes)
            lv_txt = 'Lv.60 满级' if av.level >= 60 else (
                f'Lv.{av.level}/{cap} 待突破' if av.level == cap else f'Lv.{av.level}/{cap}'
            )
            lv_tone = 'green' if av.level >= 60 else ('amber' if av.level == cap else 'blue')
            lv_badge = BadgeLabel(lv_txt, tone=lv_tone, compact=True, parent=card)
            self._header_badges.append(lv_badge)
            top.addWidget(lv_badge)
            core_lv = CORE_SKILL_LABELS.get(av.skills.get(SkillType.CORE.value, 1), '0')
            core_badge = BadgeLabel(f'核心技 {core_lv}', tone='cyan', compact=True, parent=card)
            self._header_badges.append(core_badge)
            top.addWidget(core_badge)
        else:
            locked_badge = BadgeLabel(
                '预告' if (av and av.is_teaser) else '未拥有', tone='muted', compact=True, parent=card
            )
            self._header_badges.append(locked_badge)
            top.addWidget(locked_badge)

        top.addStretch(1)
        mapped = avatar_id in self._mapped_avatar_ids
        map_badge = BadgeLabel(
            '核心映射就绪' if mapped else '缺少核心映射',
            tone='green' if mapped else 'amber',
            compact=True,
            parent=card,
        )
        self._header_badges.append(map_badge)
        top.addWidget(map_badge)
        return top

    def _current_avatar_id(self) -> int:
        if self._fixed_avatar_id is not None:
            return self._fixed_avatar_id
        if self.avatar_combo is not None and self.avatar_combo.currentData() is not None:
            return int(self.avatar_combo.currentData())
        return self._avatars[0].avatar_id if self._avatars else 0

    def _rebuild_weapon_combo(self, selected_wid: int | None) -> None:
        aid = self._current_avatar_id()
        av = self._avatar_by_id.get(aid)
        sig_id = av.signature_weapon_id if av else 0
        policy_txt = WEAPON_POLICY_SHORT_LABELS.get(self._weapon_policy, '仅已持有专属音擎')

        self.weapon_combo.blockSignals(True)
        self.weapon_combo.clear()
        self.weapon_combo.addItem(f'自动跟随全局策略（{policy_txt}）', userData=None)

        sorted_weapons = sorted(
            self._weapons.items(),
            key=lambda kv: (
                0 if (sig_id and kv[0] == sig_id) else 1,
                0 if kv[1][1] else 1,
                0 if kv[1][0].rarity == 'S' else 1,
                kv[0],
            ),
        )
        for wid, (winfo, owned_list) in sorted_weapons:
            sig_tag = '[专属音擎] ' if (sig_id and wid == sig_id) else ''
            if owned_list:
                best_lv, best_prom = max(owned_list, key=lambda x: (x[0], x[1]))
                cap = weapon_level_cap(best_prom)
                lv_str = 'Lv.60' if best_lv >= 60 else f'Lv.{best_lv}/{cap}'
                owned_tag = f' (已持有 {lv_str})'
            else:
                owned_tag = ' (未持有)'
            self.weapon_combo.addItem(f'{sig_tag}{winfo.name} [{winfo.rarity}]{owned_tag}', userData=wid)

        target_idx = 0
        if selected_wid is not None:
            for idx in range(self.weapon_combo.count()):
                if self.weapon_combo.itemData(idx) == selected_wid:
                    target_idx = idx
                    break
        self.weapon_combo.setCurrentIndex(target_idx)
        self.weapon_combo.blockSignals(False)

    def _on_avatar_changed(self) -> None:
        self._rebuild_weapon_combo(selected_wid=None)
        self._refresh_current_info()

    def _on_weapon_toggle(self) -> None:
        enabled = self.include_weapon_cb.isChecked()
        self.weapon_combo.setEnabled(enabled)
        self.weapon_level_spin.setEnabled(enabled)
        self._refresh_weapon_preview()

    def _refresh_current_info(self) -> None:
        aid = self._current_avatar_id()
        av = self._avatar_by_id.get(aid)
        if av is None:
            self.current_info_label.setText('')
            self.weapon_status_label.setText('')
            self.recommended_info_label.setVisible(False)
            self.official_preset_btn.setEnabled(False)
            return

        base_skills = get_agent_base_skills(av, strip_mindscape_bonus=self._strip_mindscape_bonus)
        for st, lbl in self.skill_labels.items():
            cur_sk = base_skills.get(st, 1)
            lbl.setText(f'{SKILL_TYPE_LABELS[st]} (现 Lv.{cur_sk})')

        is_mapped = av.avatar_id in self._mapped_avatar_ids
        if not av.unlocked:
            mapped_note = (
                ' · 核心材料映射已就绪'
                if is_mapped
                else ' · 缺少完整核心映射（请在采集器「未拥有」中加选采集）'
            )
            self.current_info_label.setText(f'当前未拥有：按 Lv.1 初始练度估算全套材料{mapped_note}')
            self._current_info_tone = 'secondary' if is_mapped else 'amber'
            self.current_info_label.setVisible(True)
        elif not is_mapped:
            self.current_info_label.setText(
                '核心材料映射未完整采集（请在浏览器采集器中重新采集后导入）'
            )
            self._current_info_tone = 'amber'
            self.current_info_label.setVisible(True)
        else:
            self.current_info_label.setText('')
            self._current_info_tone = 'secondary'
            self.current_info_label.setVisible(False)

        rec_summary = format_recommended_skills_summary(av)
        if rec_summary:
            plan_name = av.recommended_plan_name or '官网养成方案'
            self.recommended_info_label.setText(f'官网方案（{plan_name}）：{rec_summary}')
            self.recommended_info_label.setVisible(True)
            self.official_preset_btn.setEnabled(True)
            self.official_preset_btn.setToolTip(
                f'套用官网方案「{plan_name}」（{rec_summary}）；高于推荐的技能将保留当前基础等级'
            )
        else:
            self.recommended_info_label.setText('')
            self.recommended_info_label.setVisible(False)
            self.official_preset_btn.setEnabled(False)
            self.official_preset_btn.setToolTip('当前快照未包含该代理人的官网推荐技能数据')

        self.refresh_theme()

        self._refresh_weapon_preview()

    def _refresh_weapon_preview(self) -> None:
        aid = self._current_avatar_id()
        av = self._avatar_by_id.get(aid)
        if av is None:
            self.weapon_status_label.setText('')
            return
        wid = self.weapon_combo.currentData()
        probe = CultivateTarget(
            avatar_id=av.avatar_id,
            include_weapon=self.include_weapon_cb.isChecked(),
            target_weapon_id=int(wid) if wid is not None else None,
            target_weapon_level=int(self.weapon_level_spin.value()),
        )
        resolved = resolve_effective_weapon(
            detail=av,
            target=probe,
            weapon_catalog=self._weapons,
            weapon_policy=self._weapon_policy,
        )
        if resolved.weapon_id is None:
            sig_tip = f'（专属音擎「{resolved.signature_name}」未持有）' if resolved.signature_name else ''
            self.weapon_status_label.setText(f'当前生效音擎：{resolved.status_label}{sig_tip}')
        else:
            cap = weapon_level_cap(resolved.current_promotes)
            cur_txt = 'Lv.60' if resolved.current_level >= 60 else f'Lv.{resolved.current_level}/{cap}'
            self.weapon_status_label.setText(
                f'当前生效音擎：{resolved.name} [{resolved.status_label}] · 当前 {cur_txt} → 目标 Lv.{self.weapon_level_spin.value()}'
            )

    def _apply_preset(self, lv: int, sk: int, core: int, wlv: int) -> None:
        self.level_spin.setValue(lv)
        self.core_combo.setCurrentIndex(max(0, min(6, core - 1)))
        for sp in self.skill_spins.values():
            sp.setValue(sk)
        self.weapon_level_spin.setValue(wlv)
        self._refresh_weapon_preview()

    def _apply_official_recommended(self) -> None:
        aid = self._current_avatar_id()
        av = self._avatar_by_id.get(aid)
        if av is None:
            return
        rec_skills = resolve_recommended_target_skills(
            av, strip_mindscape_bonus=self._strip_mindscape_bonus
        )
        if rec_skills is None:
            return
        self.level_spin.setValue(60)
        self.core_combo.setCurrentIndex(max(0, min(6, rec_skills.get(SkillType.CORE.value, 7) - 1)))
        for st, sp in self.skill_spins.items():
            sp.setValue(max(1, min(12, rec_skills.get(st, 1))))
        self.weapon_level_spin.setValue(60)
        self._refresh_weapon_preview()

    def build_target(self) -> CultivateTarget:
        aid = self._current_avatar_id()
        av = self._avatar_by_id.get(aid)
        skills: dict[int, int] = {
            st: int(sp.value()) for st, sp in self.skill_spins.items()
        }
        skills[SkillType.CORE.value] = int(self.core_combo.currentData() or 7)
        wid = self.weapon_combo.currentData()
        wname = ''
        if wid is not None and int(wid) in self._weapons:
            wname = self._weapons[int(wid)][0].name
        return CultivateTarget(
            avatar_id=aid,
            avatar_name=av.name if av else str(aid),
            enabled=self._existing.enabled if self._existing else True,
            target_level=int(self.level_spin.value()),
            target_skills=skills,
            include_weapon=self.include_weapon_cb.isChecked(),
            target_weapon_id=int(wid) if wid is not None else None,
            target_weapon_name=wname,
            target_weapon_level=int(self.weapon_level_spin.value()),
        )
