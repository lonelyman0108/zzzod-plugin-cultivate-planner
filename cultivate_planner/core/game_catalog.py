"""插件内置静态游戏库（全服固定代理人档案、专武 ID、核心材料映射、官方推荐技能与最小探针集）。

设计边界：
- 仅保存公开静态游戏常量（不含任何玩家 UID、练度、背包库存或 Cookie），随绝区零大版本更新由
  `scripts/sync_game_catalog.py` 自动扫描更新。
- 运行时严格遵循「快照实采 > 插件内置静态库」的合并优先级：
  - 若实采快照已包含某字段（如用户在官网自选了攻略方案，或版本更新后脚本实采了新角色映射），
    绝不覆盖实采值；
  - 若实采快照缺失（如未拥有角色缺少专武 ID、核心映射或推荐技能，或采用最小探针集采集时未逐人查映射），
    自动由内置静态库无感补齐。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from .material_map import normalize_material_name
from .models import AvatarDetail
from .offline_cost import (
    AvatarBossMaterials,
    _parse_strict_int,
    normalize_recommended_skills,
)

if TYPE_CHECKING:
    from .snapshot import CultivateSnapshot

_logger = logging.getLogger(__name__)

CATALOG_SCHEMA = 'game_catalog_v1'
BUILTIN_CATALOG_PATH = Path(__file__).resolve().parent.parent / 'data' / 'game_catalog.json'


@dataclass(frozen=True)
class CatalogAvatarEntry:
    """单个代理人的全服固定静态元数据（完全不可变）。"""

    avatar_id: int
    name: str = ''
    rarity: str = ''
    element_type: int = 0
    profession: int = 0
    signature_weapon_id: int = 0
    is_teaser: bool = False
    expert_name: str = ''
    expert_id: int = 0
    weekly_name: str = ''
    weekly_id: int = 0
    recommended_skills: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))
    recommended_plan_name: str = ''

    def __post_init__(self) -> None:
        normalized_rec = {int(k): int(v) for k, v in dict(self.recommended_skills).items()}
        object.__setattr__(self, 'recommended_skills', MappingProxyType(normalized_rec))
        object.__setattr__(self, 'is_teaser', bool(self.is_teaser))

    def to_boss_materials(self) -> AvatarBossMaterials | None:
        if not self.expert_name and not self.weekly_name:
            return None
        return AvatarBossMaterials(
            expert_name=self.expert_name,
            expert_id=self.expert_id,
            weekly_name=self.weekly_name,
            weekly_id=self.weekly_id,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            'name': self.name,
            'rarity': self.rarity,
            'element_type': self.element_type,
            'profession': self.profession,
        }
        if self.signature_weapon_id > 0:
            out['signature_weapon_id'] = self.signature_weapon_id
        if self.is_teaser:
            out['is_teaser'] = True
        if self.expert_name:
            out['expert_name'] = self.expert_name
            if self.expert_id > 0:
                out['expert_id'] = self.expert_id
        if self.weekly_name:
            out['weekly_name'] = self.weekly_name
            if self.weekly_id > 0:
                out['weekly_id'] = self.weekly_id
        if self.recommended_skills:
            out['recommended_skills'] = {
                str(k): int(v) for k, v in sorted(self.recommended_skills.items())
            }
        if self.recommended_plan_name:
            out['recommended_plan_name'] = self.recommended_plan_name
        return out

    @classmethod
    def from_dict(cls, avatar_id: int, raw: dict[str, Any]) -> CatalogAvatarEntry:
        rec_skills = normalize_recommended_skills(raw.get('recommended_skills'))
        raw_plan = raw.get('recommended_plan_name')
        rec_plan = raw_plan.strip() if isinstance(raw_plan, str) else ''
        raw_teaser = raw.get('is_teaser', False)
        is_teaser = raw_teaser if isinstance(raw_teaser, bool) else False
        return cls(
            avatar_id=avatar_id,
            name=str(raw.get('name') or '').strip(),
            rarity=str(raw.get('rarity') or '').strip().upper(),
            element_type=_parse_strict_int(raw.get('element_type')) or 0,
            profession=_parse_strict_int(raw.get('profession')) or 0,
            signature_weapon_id=max(0, _parse_strict_int(raw.get('signature_weapon_id')) or 0),
            is_teaser=is_teaser,
            expert_name=normalize_material_name(str(raw.get('expert_name') or '')),
            expert_id=max(0, _parse_strict_int(raw.get('expert_id')) or 0),
            weekly_name=normalize_material_name(str(raw.get('weekly_name') or '')),
            weekly_id=max(0, _parse_strict_int(raw.get('weekly_id')) or 0),
            recommended_skills=rec_skills,
            recommended_plan_name=rec_plan,
        )


def compute_probe_avatar_ids(avatars: Mapping[int, CatalogAvatarEntry]) -> list[int]:
    """用确定性贪心近似集合覆盖计算覆盖全图鉴全部材料家族的紧凑 `avatar_calc` 探针 ID 列表。

    每个探针同时覆盖所属代理人的：
    - 属性技能芯片（element_type）
    - 特性晋升认证章 + 音擎改装组件（profession）
    - 专业挑战室高维数据（expert_name）
    - 恶名狩猎周本材料（weekly_name）

    优先使用已实装（`is_teaser=False`）代理人完成覆盖；并列时优先带专武 ID 且编号更小的常驻/老角色，
    仅当某全新材料家族唯独存在于预告角色上时才回退至全量候选集补齐。
    """
    coverage: dict[int, set[tuple[str, str]]] = {}
    universe: set[tuple[str, str]] = set()
    for aid, entry in avatars.items():
        cov: set[tuple[str, str]] = set()
        if entry.element_type > 0:
            cov.add(('element', str(entry.element_type)))
        if entry.profession > 0:
            cov.add(('profession', str(entry.profession)))
        if entry.expert_name:
            cov.add(('expert', entry.expert_name))
        if entry.weekly_name:
            cov.add(('weekly', entry.weekly_name))
        if cov:
            coverage[aid] = cov
            universe |= cov

    uncovered = set(universe)
    selected: list[int] = []
    released_ids = [aid for aid in coverage if not avatars[aid].is_teaser]
    for pool in (released_ids, list(coverage.keys())):
        while uncovered:
            candidates = [aid for aid in pool if coverage[aid] & uncovered]
            if not candidates:
                break
            best_aid = max(
                candidates,
                key=lambda aid: (
                    len(coverage[aid] & uncovered),
                    1 if avatars[aid].signature_weapon_id > 0 else 0,
                    -aid,
                ),
            )
            gained = coverage[best_aid] & uncovered
            selected.append(best_aid)
            uncovered -= gained
    return selected


@dataclass(frozen=True)
class GameCatalog:
    """内置静态游戏库只读视图（深层不可变，避免污染全局缓存）。"""

    updated_at: str = ''
    avatars: Mapping[int, CatalogAvatarEntry] = field(default_factory=lambda: MappingProxyType({}))
    probe_avatar_ids: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, 'avatars', MappingProxyType(dict(self.avatars)))
        object.__setattr__(self, 'probe_avatar_ids', tuple(self.probe_avatar_ids))

    @property
    def known_avatar_ids(self) -> frozenset[int]:
        return frozenset(self.avatars.keys())

    def to_dict(self) -> dict[str, Any]:
        probes = list(self.probe_avatar_ids) if self.probe_avatar_ids else compute_probe_avatar_ids(self.avatars)
        return {
            'schema': CATALOG_SCHEMA,
            'updated_at': self.updated_at,
            'avatar_count': len(self.avatars),
            'probe_avatar_ids': probes,
            'avatars': {
                str(aid): self.avatars[aid].to_dict()
                for aid in sorted(self.avatars.keys())
            },
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> GameCatalog:
        if not isinstance(raw, dict):
            raise TypeError('静态游戏库根节点必须是对象')
        raw_schema = raw.get('schema')
        if raw_schema is not None and not isinstance(raw_schema, str):
            raise ValueError(f'静态游戏库 schema 字段类型无效：{type(raw_schema).__name__}')
        schema = raw_schema or ''
        if schema and schema != CATALOG_SCHEMA:
            raise ValueError(f'不支持的静态游戏库版本：{schema}')
        avatars: dict[int, CatalogAvatarEntry] = {}
        raw_avatars = raw.get('avatars')
        if raw_avatars is not None and not isinstance(raw_avatars, dict):
            raise ValueError(f'静态游戏库 avatars 字段必须是对象：{type(raw_avatars).__name__}')
        if isinstance(raw_avatars, dict):
            for raw_aid, raw_entry in raw_avatars.items():
                aid = _parse_strict_int(raw_aid)
                if aid is None or aid <= 0 or not isinstance(raw_entry, dict):
                    continue
                avatars[aid] = CatalogAvatarEntry.from_dict(aid, raw_entry)
        raw_probes = raw.get('probe_avatar_ids')
        if raw_probes is not None and not isinstance(raw_probes, (list, tuple)):
            raise ValueError(f'静态游戏库 probe_avatar_ids 字段必须是列表：{type(raw_probes).__name__}')
        probes: list[int] = []
        seen_probes: set[int] = set()
        for raw_pid in raw_probes or []:
            pid = _parse_strict_int(raw_pid)
            if pid is not None and pid > 0 and pid in avatars and pid not in seen_probes:
                seen_probes.add(pid)
                probes.append(pid)
        if not probes and avatars:
            probes = compute_probe_avatar_ids(avatars)
        raw_updated = raw.get('updated_at')
        updated_at = raw_updated if isinstance(raw_updated, str) else ''
        return cls(
            updated_at=updated_at,
            avatars=avatars,
            probe_avatar_ids=tuple(probes),
        )

    @classmethod
    def load_file(cls, path: Path) -> GameCatalog:
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            _logger.warning('读取静态游戏库 %s 失败：%s', path, exc)
            return cls()
        if not isinstance(raw, dict):
            return cls()
        try:
            return cls.from_dict(raw)
        except (ValueError, TypeError) as exc:
            _logger.warning('解析静态游戏库 %s 失败：%s', path, exc)
            return cls()

    @classmethod
    def load_builtin(cls) -> GameCatalog:
        return _load_builtin_catalog_cached()

    def enrich_snapshot(self, snapshot: CultivateSnapshot) -> CultivateSnapshot:
        """按「快照实采 > 内置静态库」逐字段补齐快照缺失的静态字段，不修改原快照对象。"""
        if not self.avatars:
            return snapshot

        enriched_avatars: list[AvatarDetail] = []
        enriched_materials: dict[int, AvatarBossMaterials] = dict(snapshot.avatar_materials)

        for av in snapshot.avatars:
            entry = self.avatars.get(av.avatar_id)
            if entry is None:
                enriched_avatars.append(av)
                continue

            rec_skills = (
                dict(av.recommended_skills)
                if av.recommended_skills
                else dict(entry.recommended_skills)
            )
            rec_plan_name = av.recommended_plan_name or entry.recommended_plan_name

            enriched_avatars.append(
                replace(
                    av,
                    rarity=av.rarity or entry.rarity,
                    element_type=av.element_type or entry.element_type,
                    profession=av.profession or entry.profession,
                    signature_weapon_id=av.signature_weapon_id or entry.signature_weapon_id,
                    recommended_skills=rec_skills,
                    recommended_plan_name=rec_plan_name,
                )
            )

            live_bm = enriched_materials.get(av.avatar_id)
            cat_bm = entry.to_boss_materials()
            if cat_bm is not None:
                if live_bm is None:
                    enriched_materials[av.avatar_id] = cat_bm
                else:
                    expert_name = live_bm.expert_name or cat_bm.expert_name
                    expert_id = live_bm.expert_id or (
                        cat_bm.expert_id if expert_name == cat_bm.expert_name else 0
                    )
                    weekly_name = live_bm.weekly_name or cat_bm.weekly_name
                    weekly_id = live_bm.weekly_id or (
                        cat_bm.weekly_id if weekly_name == cat_bm.weekly_name else 0
                    )
                    if (
                        expert_name != live_bm.expert_name
                        or expert_id != live_bm.expert_id
                        or weekly_name != live_bm.weekly_name
                        or weekly_id != live_bm.weekly_id
                    ):
                        enriched_materials[av.avatar_id] = AvatarBossMaterials(
                            expert_name=expert_name,
                            expert_id=expert_id,
                            weekly_name=weekly_name,
                            weekly_id=weekly_id,
                            cert_names=live_bm.cert_names,
                            chip_names=live_bm.chip_names,
                        )

        return replace(
            snapshot,
            avatars=enriched_avatars,
            avatar_materials=enriched_materials,
        )


@lru_cache(maxsize=1)
def _load_builtin_catalog_cached() -> GameCatalog:
    return GameCatalog.load_file(BUILTIN_CATALOG_PATH)
