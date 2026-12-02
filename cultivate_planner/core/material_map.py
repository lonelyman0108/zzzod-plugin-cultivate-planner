"""绝区零养成材料 → OneDragon 副本路由解析器。

支持内置映射表 `data/material_dungeon_map.json` + 可选用户自定义覆盖文件（`plugin_data/cultivate_planner/custom_material_map.json`），
按规范化中文名称与物品 ID 双通道解析，确保版本更新时可零改代码扩展新材料。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MaterialRoute:
    """单项材料的规范分类与对应 OneDragon 副本坐标。"""

    category: str  # denny / agent_exp / weapon_exp / agent_cert / skill_chip / weapon_mod / expert / notorious / special
    family_key: str
    family_label: str
    tier: int = 0            # 0=不分阶, 1=绿, 2=蓝, 3=紫
    exp_value: int = 0       # 仅经验书有效：100 / 600 / 3000
    dungeon_category: str = ''
    mission_type_name: str = ''
    mission_name: str | None = None


def normalize_material_name(name: str) -> str:
    """统一标点与空白（例如半角冒号转全角、去首尾空白），提高跨源名称容错。"""
    s = (name or '').strip()
    s = s.replace(':', '：')
    return s


class MaterialDungeonRegistry:
    """材料 ID / 名称 → OneDragon 副本映射注册表。"""

    def __init__(
        self,
        data_file: Path | None = None,
        custom_override_file: Path | None = None,
    ) -> None:
        self._data_file = data_file or (
            Path(__file__).resolve().parent.parent / 'data' / 'material_dungeon_map.json'
        )
        self._by_name: dict[str, MaterialRoute] = {}
        self._by_id: dict[int, MaterialRoute] = {}
        self._exp_families: dict[str, list[tuple[int, int, str]]] = {}  # family -> [(item_id, exp, name)]
        self._tiered_family_routes: dict[str, MaterialRoute] = {}
        self._tiered_family_names: dict[str, tuple[str, ...]] = {}
        self._load(self._data_file)
        if custom_override_file and custom_override_file.exists():
            self._load(custom_override_file)

    def _load(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding='utf-8'))

        # 1. 特殊非副本材料（仓鼠笼访问器等）
        for name in raw.get('special_materials') or []:
            route = MaterialRoute(
                category='special',
                family_key='special_' + normalize_material_name(name),
                family_label=name,
            )
            self._by_name[normalize_material_name(name)] = route

        # 2. 丁尼
        denny_route = MaterialRoute(
            category='denny',
            family_key='denny',
            family_label='丁尼',
            dungeon_category='实战模拟室',
            mission_type_name='基础材料',
            mission_name='赏金专项',
        )
        for name in raw.get('denny_names') or []:
            self._by_name[normalize_material_name(name)] = denny_route
        for item_id in raw.get('denny_ids') or []:
            self._by_id[int(item_id)] = denny_route

        # 3. 经验材料家族（角色经验 / 音擎经验）
        for fam_key, fam in (raw.get('exp_families') or {}).items():
            entries = self._exp_families.setdefault(fam_key, [])
            for item in fam.get('items') or []:
                route = MaterialRoute(
                    category=fam['category'],
                    family_key=fam_key,
                    family_label=fam['label'],
                    tier=int(item['tier']),
                    exp_value=int(item['exp']),
                    dungeon_category=fam['dungeon_category'],
                    mission_type_name=fam['mission_type_name'],
                    mission_name=fam['mission_name'],
                )
                self._by_name[normalize_material_name(item['name'])] = route
                for iid in item.get('item_ids') or []:
                    self._by_id[int(iid)] = route
                    entries.append((int(iid), int(item['exp']), str(item['name'])))

        # 4. 三阶养成材料（认证章 / 技能芯片 / 音擎组件）
        for fam in raw.get('tiered_families') or []:
            fam_key = str(fam['family_key'])
            base_route = MaterialRoute(
                category=str(fam['category']),
                family_key=fam_key,
                family_label=str(fam['label']),
                tier=3,
                dungeon_category=str(fam['dungeon_category']),
                mission_type_name=str(fam['mission_type_name']),
                mission_name=str(fam['mission_name']),
            )
            self._tiered_family_routes[fam_key] = base_route
            tier_list = tuple(normalize_material_name(t) for t in (fam.get('tiers') or []))
            if tier_list:
                self._tiered_family_names[fam_key] = tier_list
            for idx, tier_name in enumerate(fam.get('tiers') or [], start=1):
                route = MaterialRoute(
                    category=base_route.category,
                    family_key=fam_key,
                    family_label=base_route.family_label,
                    tier=idx,
                    dungeon_category=base_route.dungeon_category,
                    mission_type_name=base_route.mission_type_name,
                    mission_name=base_route.mission_name,
                )
                self._by_name[normalize_material_name(tier_name)] = route

        # 5. 专业挑战室（高维数据）
        for mat_name, boss_name in (raw.get('expert_challenge_materials') or {}).items():
            norm = normalize_material_name(mat_name)
            route = MaterialRoute(
                category='expert',
                family_key=f'expert_{boss_name}',
                family_label=mat_name,
                dungeon_category='专业挑战室',
                mission_type_name=str(boss_name),
                mission_name=None,
            )
            self._by_name[norm] = route
            # 同时兼容去掉「高维数据：」前缀的简称
            if norm.startswith('高维数据：'):
                self._by_name[norm.removeprefix('高维数据：')] = route

        # 6. 恶名狩猎（周本核心材料）
        for mat_name, boss_name in (raw.get('notorious_hunt_materials') or {}).items():
            norm = normalize_material_name(mat_name)
            route = MaterialRoute(
                category='notorious',
                family_key=f'notorious_{boss_name}',
                family_label=mat_name,
                dungeon_category='恶名狩猎',
                mission_type_name=str(boss_name),
                mission_name=None,
            )
            self._by_name[norm] = route

        # 7. 可选按 ID 显式覆盖映射（供自定义表或国际服多语言扩展）
        for raw_id, item_cfg in (raw.get('by_item_id') or {}).items():
            iid = int(raw_id)
            self._by_id[iid] = MaterialRoute(
                category=str(item_cfg['category']),
                family_key=str(item_cfg['family_key']),
                family_label=str(item_cfg.get('family_label') or item_cfg['family_key']),
                tier=int(item_cfg.get('tier', 0)),
                exp_value=int(item_cfg.get('exp_value', 0)),
                dungeon_category=str(item_cfg.get('dungeon_category') or ''),
                mission_type_name=str(item_cfg.get('mission_type_name') or ''),
                mission_name=item_cfg.get('mission_name'),
            )

    def resolve(self, item_id: int, name: str = '') -> MaterialRoute | None:
        """按物品 ID 优先、中文名其次解析材料路由。"""
        if item_id in self._by_id:
            return self._by_id[item_id]
        norm = normalize_material_name(name)
        if norm in self._by_name:
            return self._by_name[norm]
        return None

    def get_exp_family_items(self, family_key: str) -> list[tuple[int, int, str]]:
        """返回某经验家族的 [(item_id, exp_value, name), ...] 列表。"""
        return list(self._exp_families.get(family_key, []))

    def get_tiered_family_names(self, family_key: str) -> tuple[str, ...]:
        """返回某三阶家族从绿→蓝→紫的规范化名称元组。"""
        return self._tiered_family_names.get(family_key, ())

    def all_dungeon_targets(self) -> list[tuple[str, str, str | None]]:
        """返回映射表中引用的所有去重副本坐标 `(category_name, mission_type_name, mission_name)`。"""
        seen: set[tuple[str, str, str | None]] = set()
        result: list[tuple[str, str, str | None]] = []
        for route in (*self._by_name.values(), *self._by_id.values()):
            if not route.dungeon_category:
                continue
            coord = (route.dungeon_category, route.mission_type_name, route.mission_name)
            if coord not in seen:
                seen.add(coord)
                result.append(coord)
        return result
