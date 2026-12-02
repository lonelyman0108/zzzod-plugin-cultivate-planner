"""新增 / 编辑代理人养成目标对话框。"""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    MessageBoxBase,
    PushButton,
    SpinBox,
    SubtitleLabel,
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
    get_agent_base_skills,
    resolve_effective_weapon,
    weapon_level_cap,
)

WEAPON_POLICY_SHORT_LABELS: dict[WeaponPlanPolicy, str] = {
    WeaponPlanPolicy.SIGNATURE_ONLY: '仅已持有专武（含仓库未装）',
    WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED: '优先专武，无则跟当前装备',
    WeaponPlanPolicy.EQUIPPED_ONLY: '始终跟随当前装备',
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

        title = '编辑培养目标' if existing else '添加代理人培养目标'
        self.viewLayout.addWidget(SubtitleLabel(title, self))

        # 1. 选择代理人
        av_row = QHBoxLayout()
        av_row.addWidget(BodyLabel('代理人：', self))
        self.avatar_combo = ComboBox(self)
        sorted_avatars = sorted(
            avatars,
            key=lambda a: (
                0 if a.unlocked else 1,
                0 if a.rarity == 'S' else 1,
                0 if a.avatar_id in self._mapped_avatar_ids else 1,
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
            boss_tag = ' · 已采核心映射' if av.avatar_id in self._mapped_avatar_ids else ''
            self.avatar_combo.addItem(f'[{av.rarity}] {av.name} ({tag}{boss_tag})', userData=av.avatar_id)
        if existing is not None:
            for idx in range(self.avatar_combo.count()):
                if self.avatar_combo.itemData(idx) == existing.avatar_id:
                    self.avatar_combo.setCurrentIndex(idx)
                    break
            self.avatar_combo.setEnabled(False)
        av_row.addWidget(self.avatar_combo, stretch=1)
        self.viewLayout.addLayout(av_row)

        self.current_info_label = CaptionLabel('', self)
        self.current_info_label.setWordWrap(True)
        self.viewLayout.addWidget(self.current_info_label)

        self.weapon_status_label = CaptionLabel('', self)
        self.weapon_status_label.setWordWrap(True)
        self.viewLayout.addWidget(self.weapon_status_label)

        # 2. 快捷预设
        preset_row = QHBoxLayout()
        preset_row.addWidget(CaptionLabel('目标预设：', self))
        for label, lv, sk, core, wlv in (
            ('60+核心F+技11', 60, 11, 7, 60),
            ('满配 60+F+12', 60, 12, 7, 60),
            ('过渡 60+F+9', 60, 9, 7, 60),
            ('仅拉 60+核心F', 60, 1, 7, 60),
        ):
            btn = PushButton(label, self)
            btn.clicked.connect(
                lambda _checked=False, lv=lv, sk=sk, core=core, wlv=wlv: self._apply_preset(lv, sk, core, wlv)
            )
            preset_row.addWidget(btn)
        self.viewLayout.addLayout(preset_row)

        # 3. 目标等级 + 核心技 + 5 项普通技
        grid_wrap = QWidget(self)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(12)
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

        self.viewLayout.addWidget(grid_wrap)

        # 4. 音擎配置
        self.include_weapon_cb = CheckBox('同时核算音擎养成材料', self)
        self.include_weapon_cb.setChecked(existing.include_weapon if existing else True)
        self.viewLayout.addWidget(self.include_weapon_cb)

        wp_row = QHBoxLayout()
        wp_row.addWidget(BodyLabel('目标音擎：', self))
        self.weapon_combo = ComboBox(self)
        wp_row.addWidget(self.weapon_combo, stretch=1)

        wp_row.addWidget(BodyLabel('目标等级', self))
        self.weapon_level_spin = SpinBox(self)
        self.weapon_level_spin.setRange(1, 60)
        self.weapon_level_spin.setValue(existing.target_weapon_level if existing else 60)
        wp_row.addWidget(self.weapon_level_spin)
        self.viewLayout.addLayout(wp_row)

        self._rebuild_weapon_combo(
            selected_wid=existing.target_weapon_id if existing else None,
        )

        self.include_weapon_cb.stateChanged.connect(self._on_weapon_toggle)
        self.avatar_combo.currentIndexChanged.connect(self._on_avatar_changed)
        self.weapon_combo.currentIndexChanged.connect(self._refresh_weapon_preview)
        self._on_weapon_toggle()
        self._refresh_current_info()

        self.yesButton.setText('保存目标')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(560)

    def _rebuild_weapon_combo(self, selected_wid: int | None) -> None:
        aid = self.avatar_combo.currentData()
        av = self._avatar_by_id.get(aid)
        sig_id = av.signature_weapon_id if av else 0
        policy_txt = WEAPON_POLICY_SHORT_LABELS.get(self._weapon_policy, '仅已持有专武')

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
            sig_tag = '[专武] ' if (sig_id and wid == sig_id) else ''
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
        aid = self.avatar_combo.currentData()
        av = self._avatar_by_id.get(aid)
        if av is None:
            self.current_info_label.setText('')
            self.weapon_status_label.setText('')
            return

        base_skills = get_agent_base_skills(av, strip_mindscape_bonus=self._strip_mindscape_bonus)
        for st, lbl in self.skill_labels.items():
            cur_sk = base_skills.get(st, 1)
            lbl.setText(f'{SKILL_TYPE_LABELS[st]} (现Lv.{cur_sk})')

        mapped_str = '核心材料映射：已采集' if av.avatar_id in self._mapped_avatar_ids else '核心材料映射：未采集（如需升核心请于脚本中勾选采集）'
        if not av.unlocked:
            self.current_info_label.setText(f'当前未拥有：按 Lv.1 初始练度预估全套材料 | {mapped_str}')
        else:
            cap = avatar_level_cap(av.promotes)
            lv_desc = 'Lv.60（满级）' if av.level >= 60 else (
                f'Lv.{av.level}/{cap}（待突破）' if av.level == cap else f'Lv.{av.level}/{cap}'
            )
            core_lv = CORE_SKILL_LABELS.get(av.skills.get(SkillType.CORE.value, 1), '0')
            self.current_info_label.setText(
                f'当前练度：{lv_desc} | 影画 {av.rank} | 核心技 {core_lv} | {mapped_str}'
            )
        self._refresh_weapon_preview()

    def _refresh_weapon_preview(self) -> None:
        aid = self.avatar_combo.currentData()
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
            sig_tip = f'（专武「{resolved.signature_name}」未持有）' if resolved.signature_name else ''
            self.weapon_status_label.setText(f'生效音擎：{resolved.status_label}{sig_tip}')
        else:
            cap = weapon_level_cap(resolved.current_promotes)
            cur_txt = 'Lv.60' if resolved.current_level >= 60 else f'Lv.{resolved.current_level}/{cap}'
            self.weapon_status_label.setText(
                f'生效音擎：{resolved.name} [{resolved.status_label}] 当前 {cur_txt} → 目标 Lv.{self.weapon_level_spin.value()}'
            )

    def _apply_preset(self, lv: int, sk: int, core: int, wlv: int) -> None:
        self.level_spin.setValue(lv)
        self.core_combo.setCurrentIndex(max(0, min(6, core - 1)))
        for sp in self.skill_spins.values():
            sp.setValue(sk)
        self.weapon_level_spin.setValue(wlv)
        self._refresh_weapon_preview()

    def build_target(self) -> CultivateTarget:
        aid = int(self.avatar_combo.currentData())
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
