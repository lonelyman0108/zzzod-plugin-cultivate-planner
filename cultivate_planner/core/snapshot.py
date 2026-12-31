"""浏览器脚本猫导出快照（`cultivate_snapshot_v1`）解析与离线联合规划入口。

快照结构示例：
{
  "schema": "cultivate_snapshot_v1",
  "exported_at": "2026-12-02T17:50:00+08:00",
  "server": "cn",
  "role": {"uid": "***0001", "region": "prod_gf_cn", "nickname": "绳匠", "level": 60},
  "avatars": [...],
  "weapons": [...],
  "inventory": {"10": 1234567, "300003": 80},
  "inventory_by_name": {"丁尼": 1234567, "资深调查员记录": 80},
  "item_names": {"10": "丁尼", "300003": "资深调查员记录"},
  "avatar_materials": {
    "1091": {"expert_name": "高维数据：...", "weekly_name": "浊纹晶质"}
  }
}
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .calculator import CultivateCalculator
from .game_catalog import GameCatalog
from .material_map import MaterialDungeonRegistry, normalize_material_name
from .models import (
    AvatarDetail,
    CultivateTarget,
    GameRole,
    PlanCalculationSummary,
    PlannerOptions,
    ServerRegion,
    WeaponInfo,
    WeaponPlanPolicy,
)
from .offline_cost import (
    AvatarBossMaterials,
    compute_avatar_consume_offline,
    normalize_recommended_skills,
)

SNAPSHOT_SCHEMA = 'cultivate_snapshot_v1'


class SnapshotParseError(ValueError):
    """快照 JSON 格式无效或缺少必要字段。"""


@dataclass
class CultivateSnapshot:
    """从浏览器官方养成页采集导入的本地完整快照。"""

    exported_at: str = ''
    server: ServerRegion = ServerRegion.CN
    role: GameRole | None = None
    avatars: list[AvatarDetail] = field(default_factory=list)
    weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] = field(default_factory=dict)
    inventory_by_id: dict[int, int] = field(default_factory=dict)
    inventory_by_name: dict[str, int] = field(default_factory=dict)
    item_names: dict[int, str] = field(default_factory=dict)
    avatar_materials: dict[int, AvatarBossMaterials] = field(default_factory=dict)
    # 若快照自带勾选角色列表，便于首次导入时自动预填目标
    selected_avatar_ids: list[int] = field(default_factory=list)
    weapon_policy: str = WeaponPlanPolicy.SIGNATURE_ONLY.value

    @property
    def name_to_id(self) -> dict[str, int]:
        return {normalize_material_name(name): iid for iid, name in self.item_names.items() if name}

    def has_complete_core_mapping(self, avatar_id: int) -> bool:
        """判断指定代理人是否同时具备完整的高维数据与周本核心材料映射。"""
        bm = self.avatar_materials.get(avatar_id)
        return bool(bm and bm.is_complete)

    @property
    def complete_mapped_avatar_ids(self) -> set[int]:
        """返回快照中核心材料映射（高维数据 + 周本）均完整的代理人 ID 集合。"""
        return {aid for aid, bm in self.avatar_materials.items() if bm.is_complete}

    @property
    def recommended_avatar_ids(self) -> set[int]:
        """返回快照中带有官网推荐技能目标的代理人 ID 集合。"""
        return {a.avatar_id for a in self.avatars if a.recommended_skills}

    def to_dict(self) -> dict[str, Any]:
        return {
            'schema': SNAPSHOT_SCHEMA,
            'exported_at': self.exported_at,
            'server': self.server.value,
            'role': (
                {
                    'uid': self.role.uid,
                    'region': self.role.region,
                    'nickname': self.role.nickname,
                    'level': self.role.level,
                }
                if self.role
                else None
            ),
            'avatars': [
                {
                    'avatar_id': a.avatar_id,
                    'name': a.name,
                    'full_name': a.full_name,
                    'rarity': a.rarity,
                    'element_type': a.element_type,
                    'profession': a.profession,
                    'unlocked': a.unlocked,
                    'is_teaser': a.is_teaser,
                    'level': a.level,
                    'promotes': a.promotes,
                    'rank': a.rank,
                    'skills': {str(k): int(v) for k, v in a.skills.items()},
                    **(
                        {'recommended_skills': {str(k): int(v) for k, v in a.recommended_skills.items()}}
                        if a.recommended_skills
                        else {}
                    ),
                    **(
                        {'recommended_plan_name': a.recommended_plan_name}
                        if a.recommended_plan_name
                        else {}
                    ),
                    'signature_weapon_id': a.signature_weapon_id,
                    'equipped_weapon': (
                        {
                            'weapon_id': a.equipped_weapon.weapon_id,
                            'name': a.equipped_weapon.name,
                            'rarity': a.equipped_weapon.rarity,
                            'profession': a.equipped_weapon.profession,
                            'level': a.equipped_weapon.level,
                            'promotes': a.equipped_weapon.promotes,
                            'star': a.equipped_weapon.star,
                        }
                        if a.equipped_weapon
                        else None
                    ),
                }
                for a in self.avatars
            ],
            'weapons': [
                {
                    'weapon_id': winfo.weapon_id,
                    'name': winfo.name,
                    'rarity': winfo.rarity,
                    'profession': winfo.profession,
                    'owned': [{'level': lv, 'promotes': pr} for lv, pr in owned],
                }
                for winfo, owned in self.weapon_catalog.values()
            ],
            'inventory': {str(k): int(v) for k, v in self.inventory_by_id.items()},
            'inventory_by_name': dict(self.inventory_by_name),
            'item_names': {str(k): v for k, v in self.item_names.items()},
            'avatar_materials': {
                str(aid): {
                    'expert_name': m.expert_name,
                    'expert_id': m.expert_id,
                    'weekly_name': m.weekly_name,
                    'weekly_id': m.weekly_id,
                }
                for aid, m in self.avatar_materials.items()
            },
            'selected_avatar_ids': list(self.selected_avatar_ids),
            'weapon_policy': self.weapon_policy,
        }

    @classmethod
    def from_json_text(cls, raw_text: str) -> CultivateSnapshot:
        text = (raw_text or '').strip()
        if not text:
            raise SnapshotParseError('粘贴内容为空，请先在官方养成指南页通过浏览器采集器完成「采集快照数据」并点击「复制快照 JSON」。')
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SnapshotParseError(f'JSON 格式错误：{exc}') from exc
        if not isinstance(data, dict):
            raise SnapshotParseError('JSON 根节点必须是一个对象。')
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CultivateSnapshot:
        schema = str(data.get('schema') or '')
        if schema and schema != SNAPSHOT_SCHEMA:
            raise SnapshotParseError(f'不支持的快照版本：{schema}（当前支持 {SNAPSHOT_SCHEMA}）')

        server_str = str(data.get('server') or 'cn')
        server = ServerRegion.GLOBAL if server_str == 'global' else ServerRegion.CN

        role_raw = data.get('role')
        role: GameRole | None = None
        if isinstance(role_raw, dict) and (role_raw.get('uid') or role_raw.get('nickname')):
            role = GameRole(
                uid=str(role_raw.get('uid') or ''),
                region=str(role_raw.get('region') or ''),
                nickname=str(role_raw.get('nickname') or ''),
                level=int(role_raw.get('level') or 0),
                server=server,
            )

        avatars: list[AvatarDetail] = []
        for raw_av in data.get('avatars') or []:
            if not isinstance(raw_av, dict):
                continue
            aid = int(raw_av.get('avatar_id') or raw_av.get('id') or 0)
            if not aid:
                continue
            raw_skills = raw_av.get('skills') or {}
            skills: dict[int, int] = {}
            if isinstance(raw_skills, dict):
                for k, v in raw_skills.items():
                    try:
                        skills[int(k)] = int(v)
                    except (TypeError, ValueError):
                        continue
            elif isinstance(raw_skills, list):
                for sk in raw_skills:
                    if isinstance(sk, dict) and 'skill_type' in sk and 'level' in sk:
                        try:
                            skills[int(sk['skill_type'])] = int(sk['level'])
                        except (TypeError, ValueError):
                            continue

            wp_raw = raw_av.get('equipped_weapon') or raw_av.get('weapon')
            weapon_info: WeaponInfo | None = None
            if isinstance(wp_raw, dict) and (wp_raw.get('weapon_id') or wp_raw.get('id')):
                weapon_info = WeaponInfo(
                    weapon_id=int(wp_raw.get('weapon_id') or wp_raw.get('id') or 0),
                    name=str(wp_raw.get('name') or ''),
                    rarity=str(wp_raw.get('rarity') or ''),
                    profession=int(wp_raw.get('profession') or 0),
                    level=int(wp_raw.get('level') or 0),
                    promotes=int(wp_raw.get('promotes') or 0),
                    star=int(wp_raw.get('star') or 1),
                )

            rec_skills = normalize_recommended_skills(raw_av.get('recommended_skills'))
            raw_plan_name = raw_av.get('recommended_plan_name')
            rec_plan_name = raw_plan_name.strip() if isinstance(raw_plan_name, str) else ''

            avatars.append(
                AvatarDetail(
                    avatar_id=aid,
                    name=str(raw_av.get('name') or raw_av.get('name_mi18n') or f'代理人#{aid}'),
                    full_name=str(raw_av.get('full_name') or raw_av.get('full_name_mi18n') or ''),
                    rarity=str(raw_av.get('rarity') or ''),
                    element_type=int(raw_av.get('element_type') or 0),
                    profession=int(raw_av.get('profession') or raw_av.get('avatar_profession') or 0),
                    unlocked=bool(raw_av.get('unlocked', raw_av.get('unlock', False))),
                    is_teaser=bool(raw_av.get('is_teaser', False)),
                    level=int(raw_av.get('level') or 0),
                    promotes=int(raw_av.get('promotes') or 1),
                    rank=int(raw_av.get('rank') or 0),
                    skills=skills,
                    recommended_skills=rec_skills,
                    recommended_plan_name=rec_plan_name,
                    equipped_weapon=weapon_info,
                    signature_weapon_id=int(raw_av.get('signature_weapon_id') or 0),
                )
            )

        if not avatars:
            raise SnapshotParseError('快照中未包含任何代理人数据（avatars 为空）。')

        weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] = {}
        for raw_w in data.get('weapons') or []:
            if not isinstance(raw_w, dict):
                continue
            wid = int(raw_w.get('weapon_id') or raw_w.get('id') or 0)
            if not wid:
                continue
            owned_list: list[tuple[int, int]] = []
            for ow in raw_w.get('owned') or raw_w.get('user_weapon_info') or []:
                if isinstance(ow, dict):
                    owned_list.append((int(ow.get('level') or 0), int(ow.get('promotes') or 0)))
            weapon_catalog[wid] = (
                WeaponInfo(
                    weapon_id=wid,
                    name=str(raw_w.get('name') or ''),
                    rarity=str(raw_w.get('rarity') or ''),
                    profession=int(raw_w.get('profession') or 0),
                ),
                owned_list,
            )

        inv_by_id: dict[int, int] = {}
        for k, v in (data.get('inventory') or {}).items():
            try:
                inv_by_id[int(k)] = max(0, int(v))
            except (TypeError, ValueError):
                continue

        item_names: dict[int, str] = {}
        for k, v in (data.get('item_names') or {}).items():
            try:
                item_names[int(k)] = normalize_material_name(str(v))
            except (TypeError, ValueError):
                continue

        inv_by_name: dict[str, int] = {}
        for k, v in (data.get('inventory_by_name') or {}).items():
            norm = normalize_material_name(str(k))
            if norm:
                try:
                    inv_by_name[norm] = max(0, int(v))
                except (TypeError, ValueError):
                    continue
        # 由 inventory + item_names 自动补齐 inventory_by_name
        for iid, cnt in inv_by_id.items():
            name = item_names.get(iid)
            if name and name not in inv_by_name:
                inv_by_name[name] = cnt

        avatar_materials: dict[int, AvatarBossMaterials] = {}
        for k, raw_m in (data.get('avatar_materials') or {}).items():
            if not isinstance(raw_m, dict):
                continue
            try:
                aid = int(k)
            except (TypeError, ValueError):
                continue
            avatar_materials[aid] = AvatarBossMaterials(
                expert_name=normalize_material_name(str(raw_m.get('expert_name') or raw_m.get('expert') or '')),
                expert_id=int(raw_m.get('expert_id') or 0),
                weekly_name=normalize_material_name(str(raw_m.get('weekly_name') or raw_m.get('weekly') or '')),
                weekly_id=int(raw_m.get('weekly_id') or 0),
            )

        selected_ids: list[int] = []
        for x in data.get('selected_avatar_ids') or []:
            try:
                selected_ids.append(int(x))
            except (TypeError, ValueError):
                continue
        raw_policy = str(data.get('weapon_policy') or WeaponPlanPolicy.SIGNATURE_ONLY.value)
        valid_policies = {m.value for m in WeaponPlanPolicy}
        weapon_policy = raw_policy if raw_policy in valid_policies else WeaponPlanPolicy.SIGNATURE_ONLY.value

        return cls(
            exported_at=str(data.get('exported_at') or ''),
            server=server,
            role=role,
            avatars=avatars,
            weapon_catalog=weapon_catalog,
            inventory_by_id=inv_by_id,
            inventory_by_name=inv_by_name,
            item_names=item_names,
            avatar_materials=avatar_materials,
            selected_avatar_ids=selected_ids,
            weapon_policy=weapon_policy,
        )


def plan_from_snapshot(
    snapshot: CultivateSnapshot,
    targets: list[CultivateTarget],
    options: PlannerOptions | None = None,
    strip_mindscape_bonus: bool = True,
    registry: MaterialDungeonRegistry | None = None,
    catalog: GameCatalog | None = None,
) -> PlanCalculationSummary:
    """基于本地导入的快照与培养目标，离线完成多代理人联合核算与副本排期。"""
    if catalog is not None:
        snapshot = catalog.enrich_snapshot(snapshot)
    avatar_map = {a.avatar_id: a for a in snapshot.avatars}
    name_to_id = snapshot.name_to_id
    calc_responses = []
    all_warnings: list[str] = []

    opts = options or PlannerOptions()
    for target in targets:
        if not target.enabled:
            continue
        detail = avatar_map.get(target.avatar_id)
        if detail is None:
            all_warnings.append(f'快照中未找到代理人 {target.avatar_name or target.avatar_id}，已跳过')
            continue
        resp, warns = compute_avatar_consume_offline(
            detail=detail,
            target=target,
            weapon_catalog=snapshot.weapon_catalog,
            boss_materials=snapshot.avatar_materials.get(target.avatar_id),
            known_name_to_id=name_to_id,
            strip_mindscape_bonus=strip_mindscape_bonus,
            weapon_policy=opts.weapon_policy,
        )
        resp.avatar_name = detail.name or target.avatar_name or f'代理人#{target.avatar_id}'
        # 注入共享背包库存（由 calculator 统一只扣一次）
        resp.user_owns_materials = dict(snapshot.inventory_by_id)
        calc_responses.append(resp)
        all_warnings.extend(warns)

    calculator = CultivateCalculator(registry=registry)
    summary = calculator.aggregate_and_plan(
        calc_responses=calc_responses,
        options=opts,
        owned_by_name=snapshot.inventory_by_name,
    )
    summary.warnings = [*all_warnings, *summary.warnings]
    return summary
