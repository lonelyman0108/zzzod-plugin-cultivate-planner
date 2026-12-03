"""多角色养成材料联合规划、净缺口核算与副本刷取次数换算引擎（纯 Python，零 Qt/Win32 依赖）。"""

from __future__ import annotations

import math
from collections import defaultdict

from .material_map import (
    MaterialDungeonRegistry,
    MaterialRoute,
    normalize_material_name,
)
from .models import (
    AvatarCalcResponse,
    DropRateMode,
    DungeonFarmEntry,
    MaterialItem,
    MaterialShortfall,
    PlanCalculationSummary,
    PlannerOptions,
    ShortfallBadgeItem,
    SynthesisMode,
)

# 最高难度（绳网 50 级「传奇绳匠」解锁）副本单次 / 单卡产出表
# 实战模拟室单卡消耗 20 电量；专业挑战室 40 电量/场；恶名狩猎免费 0 电量 / 深度追猎 60 电量/场
COMBAT_SIM_STAMINA_PER_CARD = 20
EXPERT_STAMINA_PER_RUN = 40
EXPERT_DROP_PER_RUN = 5
NOTORIOUS_DEEP_STAMINA_PER_RUN = 60
NOTORIOUS_DROP_PER_RUN = 1

DENNY_PER_CARD = 25_000

# (expected_midpoint, conservative_lower_bound)
DROP_PER_CARD: dict[str, tuple[float, float]] = {
    'agent_exp': (12_600.0, 10_800.0),   # 紫(3000)×3~4 + 蓝(600)×3~4
    'weapon_exp': (16_200.0, 14_400.0),  # 紫(3000)×4~5 + 蓝(600)×4~5
    'agent_cert': (1.50, 4.0 / 3.0),     # 紫×1 + 蓝×1~2（以紫等效计）
    'skill_chip': (11.0 / 6.0, 5.0 / 3.0),  # 紫×1 + 蓝×2~3（以紫等效计）
    'weapon_mod': (13.0 / 6.0, 2.0),     # 紫×1 + 蓝×3~4（以紫等效计）
}

SYNTHESIS_RATIO = 3

# 副本写入优先级（越靠前越优先刷：核心周本/专业挑战 → 角色晋升/技能 → 音擎 → 经验/丁尼）
CATEGORY_PRIORITY: dict[str, int] = {
    'notorious': 10,
    'expert': 20,
    'agent_cert': 30,
    'skill_chip': 40,
    'weapon_mod': 50,
    'agent_exp': 60,
    'weapon_exp': 70,
    'denny': 80,
}


def split_combat_sim_cards(total_cards: int) -> list[tuple[int, str]]:
    """将实战模拟室总需卡数 `C` 拆分为 `[(plan_times, card_num_str), ...]`。

    示例：
      - C = 12 -> [(2, '5'), (1, '2')]（总 240 体力，精确零浪费）
      - C = 10 -> [(2, '5')]
      - C = 3  -> [(1, '3')]
    """
    if total_cards <= 0:
        return []
    full_runs, remainder = divmod(total_cards, 5)
    result: list[tuple[int, str]] = []
    if full_runs > 0:
        result.append((full_runs, '5'))
    if remainder > 0:
        result.append((1, str(remainder)))
    return result


def _pick_drop_rate(category: str, mode: DropRateMode) -> float:
    expected, conservative = DROP_PER_CARD[category]
    return expected if mode == DropRateMode.EXPECTED else conservative


def _infer_tier_from_item_id(item_id: int) -> tuple[str | None, int]:
    """兜底从官方物品 ID 推算三阶材料的家族与阶位（对齐 Moonward ZZZCultivateMaterialPlanner）。"""
    prefix = item_id // 100
    tier = (item_id // 10) % 10
    if prefix in (1001, 1002, 1010) and 1 <= tier <= 3:
        family_id = item_id - tier * 10
        cat_map = {1001: 'skill_chip', 1002: 'agent_cert', 1010: 'weapon_mod'}
        return f'{cat_map[prefix]}_{family_id}', tier
    return None, 0


class CultivateCalculator:
    """多角色联合养成缺口核算与 OneDragon 副本刷取计划生成器。"""

    def __init__(self, registry: MaterialDungeonRegistry | None = None) -> None:
        self.registry = registry or MaterialDungeonRegistry()

    def aggregate_and_plan(
        self,
        calc_responses: list[AvatarCalcResponse],
        options: PlannerOptions | None = None,
        extra_owned_overrides: dict[int, int] | None = None,
        owned_by_name: dict[str, int] | None = None,
    ) -> PlanCalculationSummary:
        """将多个代理人的 `avatar_calc` 或离线计算结果合并汇总，统一扣减一次库存并换算刷取计划。

        注意：不可直接把各次 `need_get` 相加，否则会重复抵扣同一份背包库存；
        本方法只累加 `avatar_consume + skill_consume + weapon_consume`，再统一扣除一次
        合并后的库存（同时支持按 `item_id` 与规范化中文名匹配）。
        """
        opts = options or PlannerOptions()
        summary = PlanCalculationSummary()
        if not calc_responses:
            return summary

        # 1. 聚合全部消耗 & 合并唯一库存快照
        total_need: dict[int, int] = defaultdict(int)
        item_meta: dict[int, MaterialItem] = {}
        owned_map: dict[int, int] = {}
        owned_name_map: dict[str, int] = {
            normalize_material_name(k): max(0, int(v))
            for k, v in (owned_by_name or {}).items()
            if k
        }

        for resp in calc_responses:
            for item_id, cnt in resp.user_owns_materials.items():
                owned_map[int(item_id)] = max(0, int(cnt))
            for mat in (*resp.avatar_consume, *resp.skill_consume, *resp.weapon_consume):
                if mat.count <= 0:
                    continue
                total_need[mat.item_id] += mat.count
                if mat.item_id not in item_meta:
                    item_meta[mat.item_id] = mat
                elif mat.not_opened:
                    item_meta[mat.item_id].not_opened = True

        if extra_owned_overrides:
            for item_id, cnt in extra_owned_overrides.items():
                owned_map[int(item_id)] = max(0, int(cnt))

        # 若某材料只存在于 owned_name_map（如离线合成 ID），按规范化名称补齐到 owned_map
        for item_id, meta in item_meta.items():
            if item_id not in owned_map and meta.name:
                norm = normalize_material_name(meta.name)
                if norm in owned_name_map:
                    owned_map[item_id] = owned_name_map[norm]

        # 同时把经验家族三阶经验书从 owned_name_map 补齐到 owned_map，确保绿/蓝记录也被扣除
        for fam_key in ('agent_exp', 'weapon_exp'):
            for fam_iid, _exp_val, fam_name in self.registry.get_exp_family_items(fam_key):
                if fam_iid not in owned_map:
                    norm = normalize_material_name(fam_name)
                    if norm in owned_name_map:
                        owned_map[fam_iid] = owned_name_map[norm]

        # 2. 按材料路由分类归组
        exp_groups: dict[str, list[tuple[MaterialItem, MaterialRoute]]] = defaultdict(list)
        tiered_groups: dict[str, list[tuple[MaterialItem, MaterialRoute]]] = defaultdict(list)
        single_items: list[tuple[MaterialItem, MaterialRoute | None]] = []

        for item_id, need_cnt in total_need.items():
            meta = item_meta[item_id]
            merged_item = MaterialItem(
                item_id=item_id,
                name=meta.name,
                count=need_cnt,
                icon=meta.icon,
                rarity=meta.rarity,
                not_opened=meta.not_opened,
            )
            route = self.registry.resolve(item_id, meta.name)
            if route is None:
                single_items.append((merged_item, None))
                continue

            if route.category in ('agent_exp', 'weapon_exp'):
                exp_groups[route.family_key].append((merged_item, route))
            elif route.category in ('agent_cert', 'skill_chip', 'weapon_mod'):
                tiered_groups[route.family_key].append((merged_item, route))
            else:
                single_items.append((merged_item, route))

        # 3. 核算各类材料并生成副本条目
        # 3a. 经验材料家族（统一折算 EXP 后统一扣减绿/蓝/紫库存）
        for fam_key, items_and_routes in exp_groups.items():
            self._process_exp_family(fam_key, items_and_routes, owned_map, opts, summary)

        # 3b. 三阶养成材料家族（认证章 / 技能芯片 / 音擎组件）
        for fam_key, items_and_routes in tiered_groups.items():
            self._process_tiered_family(fam_key, items_and_routes, owned_map, owned_name_map, opts, summary)

        # 3c. 单阶/特殊/未映射材料（丁尼 / 专业挑战室 / 恶名狩猎 / 仓鼠笼 / 未知）
        for item, route in single_items:
            self._process_single_item(item, route, owned_map, opts, summary)

        # 4. 排序与总计体力/天数
        summary.charge_plan_entries.sort(
            key=lambda e: (e.priority, e.category_name, e.mission_type_name, e.mission_name or '', -int(e.card_num) if e.card_num.isdigit() else 0)
        )
        summary.notorious_hunt_entries.sort(
            key=lambda e: (e.priority, e.mission_type_name)
        )
        summary.material_lines.sort(
            key=lambda m: (
                0 if m.lack > 0 and not m.not_opened else 1,
                CATEGORY_PRIORITY.get(m.category, 99),
                m.family_key,
                m.tier,
            )
        )
        summary.total_stamina = sum(e.total_stamina for e in summary.charge_plan_entries)
        daily = max(1, opts.daily_stamina)
        summary.estimated_days = round(summary.total_stamina / daily, 1)
        return summary

    def _process_exp_family(
        self,
        fam_key: str,
        items_and_routes: list[tuple[MaterialItem, MaterialRoute]],
        owned_map: dict[int, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
    ) -> None:
        sample_route = items_and_routes[0][1]
        need_exp = sum(item.count * route.exp_value for item, route in items_and_routes)

        # 尽可能合并绿/蓝/紫三阶经验书库存（同时涵盖家族已知 ID 和本次响应出现 ID）
        counted_ids: set[int] = set()
        owned_exp = 0
        for item, route in items_and_routes:
            counted_ids.add(item.item_id)
            owned_exp += owned_map.get(item.item_id, 0) * route.exp_value
        for fam_iid, exp_val, _ in self.registry.get_exp_family_items(fam_key):
            if fam_iid not in counted_ids:
                owned_exp += owned_map.get(fam_iid, 0) * exp_val

        lack_exp = max(0, need_exp - owned_exp)
        # 展示行折算为高阶记录（3000 EXP）等效，同时标注真实 EXP
        purple_need = math.ceil(need_exp / 3000)
        purple_owned = owned_exp // 3000
        purple_lack = math.ceil(lack_exp / 3000) if lack_exp > 0 else 0

        top_item = max(items_and_routes, key=lambda pair: pair[1].tier)[0]
        fam_items = self.registry.get_exp_family_items(fam_key)
        top_exp_name = (
            max(fam_items, key=lambda it: it[1])[2]
            if fam_items
            else (top_item.name or sample_route.family_label)
        )
        summary.material_lines.append(
            MaterialShortfall(
                item_id=top_item.item_id,
                name=f'{top_exp_name}（高阶等效）',
                category=sample_route.category,
                need=purple_need,
                owned=purple_owned,
                lack=purple_lack,
                tier=3,
                family_key=fam_key,
                rarity=top_item.rarity,
                icon=top_item.icon,
            )
        )

        if lack_exp <= 0:
            return
        if sample_route.category == 'agent_exp' and not opts.include_agent_exp:
            return
        if sample_route.category == 'weapon_exp' and not opts.include_weapon_exp:
            return

        exp_per_card = _pick_drop_rate(sample_route.category, opts.drop_rate_mode)
        total_cards = math.ceil(lack_exp / exp_per_card)
        badges = [
            ShortfallBadgeItem(
                name=top_exp_name,
                lack=purple_lack,
                tier=3,
                unit=f'约 {lack_exp:,} EXP',
            )
        ]
        for plan_times, card_num in split_combat_sim_cards(total_cards):
            stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
            summary.charge_plan_entries.append(
                DungeonFarmEntry(
                    target_plan='charge_plan',
                    category_name=sample_route.dungeon_category,
                    mission_type_name=sample_route.mission_type_name,
                    mission_name=sample_route.mission_name,
                    plan_times=plan_times,
                    card_num=card_num,
                    stamina_per_run=stamina_per_run,
                    total_stamina=plan_times * stamina_per_run,
                    material_label=top_exp_name,
                    lack_summary=f'缺 {lack_exp:,} EXP（约 {purple_lack} 个{top_exp_name}，需 {total_cards} 卡）',
                    priority=CATEGORY_PRIORITY[sample_route.category],
                    shortfall_items=list(badges),
                    total_cards=total_cards,
                )
            )

    def _process_tiered_family(
        self,
        fam_key: str,
        items_and_routes: list[tuple[MaterialItem, MaterialRoute]],
        owned_map: dict[int, int],
        owned_name_map: dict[str, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
    ) -> None:
        # 按 tier 1 -> 2 -> 3 排序；若同家族中存在未消耗但背包有库存的阶位，自动补入参与 3 合 1 抵扣
        sorted_pairs = sorted(items_and_routes, key=lambda pair: pair[1].tier)
        sample_route = sorted_pairs[0][1]

        lines_by_tier: dict[int, MaterialShortfall] = {}
        for item, route in sorted_pairs:
            owned_cnt = owned_map.get(item.item_id)
            if owned_cnt is None:
                owned_cnt = owned_name_map.get(normalize_material_name(item.name), 0)
            lines_by_tier[route.tier] = MaterialShortfall(
                item_id=item.item_id,
                name=item.name,
                category=route.category,
                need=item.count,
                owned=owned_cnt,
                tier=route.tier,
                family_key=fam_key,
                not_opened=item.not_opened,
                rarity=item.rarity,
                icon=item.icon,
            )

        # 补齐同家族其他阶位背包余量（例如只缺紫材料但背包里有蓝/绿材料可 3 合 1）
        fam_names = self.registry.get_tiered_family_names(fam_key)
        for tier_idx, tier_name in enumerate(fam_names, start=1):
            if tier_idx in lines_by_tier:
                continue
            extra_owned = owned_name_map.get(tier_name, 0)
            if extra_owned > 0:
                lines_by_tier[tier_idx] = MaterialShortfall(
                    item_id=0,
                    name=tier_name,
                    category=sample_route.category,
                    need=0,
                    owned=extra_owned,
                    tier=tier_idx,
                    family_key=fam_key,
                )

        lines = [lines_by_tier[t] for t in sorted(lines_by_tier)]

        # 始终先按保守单向 3 合 1 逐阶计算各阶缺口（方便 UI 展示每阶明细）
        carry = 0
        prev_tier = 0
        for line in lines:
            if prev_tier != 0:
                for _ in range(line.tier - prev_tier - 1):
                    carry //= SYNTHESIS_RATIO
            available = line.owned + carry
            line.synthesized = min(carry, max(0, line.need - line.owned))
            line.lack = max(0, line.need - available)
            carry = max(0, available - line.need) // SYNTHESIS_RATIO
            prev_tier = line.tier

        # 换算刷取等效紫数
        if opts.synthesis_mode == SynthesisMode.BIDIRECTIONAL:
            # 与官方 need_get 一致：按 1 紫 = 3 蓝 = 9 绿双向等价折算净缺口
            folded_purple = sum(
                (line.need - line.owned) / (SYNTHESIS_RATIO ** (3 - line.tier))
                for line in lines
            )
            lack_purple_equiv = max(0.0, folded_purple)
            if lack_purple_equiv <= 1e-9:
                # 双向抵扣后整体不缺时，把各阶展示缺口清零避免误导
                for line in lines:
                    line.lack = 0
        else:
            # 保守单向：将各阶实际缺口折合为紫等效（绿/9 + 蓝/3 + 紫）
            lack_purple_equiv = sum(
                line.lack / (SYNTHESIS_RATIO ** (3 - line.tier))
                for line in lines
            )

        summary.material_lines.extend(lines)

        if any(line.not_opened for line in lines) or lack_purple_equiv <= 1e-9:
            return

        purple_per_card = _pick_drop_rate(sample_route.category, opts.drop_rate_mode)
        total_cards = math.ceil((lack_purple_equiv - 1e-9) / purple_per_card)
        if total_cards <= 0:
            return

        lack_desc_parts = [f'{line.name}缺{line.lack}' for line in lines if line.lack > 0]
        if not lack_desc_parts:
            lack_desc_parts = [f'折合高阶等效缺 {lack_purple_equiv:.2f}']
        lack_desc = '、'.join(lack_desc_parts) + f'（需 {total_cards} 卡）'

        shortfall_items = [
            ShortfallBadgeItem(name=line.name, lack=line.lack, tier=line.tier)
            for line in lines
            if line.lack > 0
        ]
        if not shortfall_items:
            purple_name = fam_names[2] if len(fam_names) >= 3 else sample_route.family_label
            shortfall_items = [
                ShortfallBadgeItem(
                    name=purple_name,
                    lack=max(1, math.ceil(lack_purple_equiv - 1e-9)),
                    tier=3,
                    unit='高阶等效',
                )
            ]

        for plan_times, card_num in split_combat_sim_cards(total_cards):
            stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
            summary.charge_plan_entries.append(
                DungeonFarmEntry(
                    target_plan='charge_plan',
                    category_name=sample_route.dungeon_category,
                    mission_type_name=sample_route.mission_type_name,
                    mission_name=sample_route.mission_name,
                    plan_times=plan_times,
                    card_num=card_num,
                    stamina_per_run=stamina_per_run,
                    total_stamina=plan_times * stamina_per_run,
                    material_label=sample_route.family_label,
                    lack_summary=lack_desc,
                    priority=CATEGORY_PRIORITY[sample_route.category],
                    shortfall_items=list(shortfall_items),
                    total_cards=total_cards,
                )
            )

    def _process_single_item(
        self,
        item: MaterialItem,
        route: MaterialRoute | None,
        owned_map: dict[int, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
    ) -> None:
        owned = owned_map.get(item.item_id, 0)
        lack = max(0, item.count - owned)

        if route is None:
            fallback_fam, fallback_tier = _infer_tier_from_item_id(item.item_id)
            line = MaterialShortfall(
                item_id=item.item_id,
                name=item.name or f'未知材料#{item.item_id}',
                category='unknown',
                need=item.count,
                owned=owned,
                lack=lack,
                tier=fallback_tier,
                family_key=fallback_fam or f'unknown_{item.item_id}',
                not_opened=item.not_opened,
                rarity=item.rarity,
                icon=item.icon,
            )
            summary.material_lines.append(line)
            if lack > 0:
                summary.unmapped_materials.append(line)
                summary.warnings.append(
                    f'未映射材料：{line.name}（id={line.item_id}，缺 {lack}），请在 custom_material_map.json 补充副本映射'
                )
            return

        line = MaterialShortfall(
            item_id=item.item_id,
            name=item.name or route.family_label,
            category=route.category,
            need=item.count,
            owned=owned,
            lack=lack,
            tier=route.tier,
            family_key=route.family_key,
            not_opened=item.not_opened,
            rarity=item.rarity,
            icon=item.icon,
        )
        summary.material_lines.append(line)

        if route.category == 'special':
            if lack > 0:
                summary.special_materials.append(line)
            return

        if lack <= 0 or item.not_opened:
            return

        if route.category == 'denny':
            if not opts.include_denny:
                return
            total_cards = math.ceil(lack / DENNY_PER_CARD)
            denny_badges = [ShortfallBadgeItem(name='丁尼', lack=lack, tier=0)]
            for plan_times, card_num in split_combat_sim_cards(total_cards):
                stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
                summary.charge_plan_entries.append(
                    DungeonFarmEntry(
                        target_plan='charge_plan',
                        category_name=route.dungeon_category,
                        mission_type_name=route.mission_type_name,
                        mission_name=route.mission_name,
                        plan_times=plan_times,
                        card_num=card_num,
                        stamina_per_run=stamina_per_run,
                        total_stamina=plan_times * stamina_per_run,
                        material_label='丁尼',
                        lack_summary=f'缺 {lack:,} 丁尼（需 {total_cards} 卡）',
                        priority=CATEGORY_PRIORITY['denny'],
                        shortfall_items=list(denny_badges),
                        total_cards=total_cards,
                    )
                )
            return

        if route.category == 'expert':
            runs = math.ceil(lack / EXPERT_DROP_PER_RUN)
            summary.charge_plan_entries.append(
                DungeonFarmEntry(
                    target_plan='charge_plan',
                    category_name=route.dungeon_category,
                    mission_type_name=route.mission_type_name,
                    mission_name=None,
                    plan_times=runs,
                    card_num='默认数量',
                    stamina_per_run=EXPERT_STAMINA_PER_RUN,
                    total_stamina=runs * EXPERT_STAMINA_PER_RUN,
                    material_label=line.name,
                    lack_summary=f'{line.name}缺 {lack} 个（{EXPERT_DROP_PER_RUN} 个/场，需 {runs} 场）',
                    priority=CATEGORY_PRIORITY['expert'],
                    shortfall_items=[
                        ShortfallBadgeItem(
                            name=line.name,
                            lack=lack,
                            tier=0,
                            unit=f'{EXPERT_DROP_PER_RUN}个/场',
                        )
                    ],
                    total_cards=0,
                )
            )
            return

        if route.category == 'notorious':
            runs = math.ceil(lack / NOTORIOUS_DROP_PER_RUN)
            # 1) 始终写入恶名狩猎计划（优先使用每周 3 次免费额度）
            summary.notorious_hunt_entries.append(
                DungeonFarmEntry(
                    target_plan='notorious_hunt',
                    category_name='恶名狩猎',
                    mission_type_name=route.mission_type_name,
                    mission_name=None,
                    plan_times=runs,
                    card_num='默认数量',
                    stamina_per_run=0,
                    total_stamina=0,
                    material_label=line.name,
                    lack_summary=f'{line.name}缺 {lack} 个（优先使用每周免费额度，共需 {runs} 场）',
                    priority=CATEGORY_PRIORITY['notorious'],
                    shortfall_items=[
                        ShortfallBadgeItem(
                            name=line.name,
                            lack=lack,
                            tier=0,
                            unit=f'{NOTORIOUS_DROP_PER_RUN}个/场',
                        )
                    ],
                    total_cards=0,
                )
            )
            # 2) 仅开启允许深度追猎时，将超出每周免费额度的缺口追加至体力计划（60 电量/场）
            if opts.allow_deep_pursuit:
                deep_runs = max(0, runs - max(0, opts.weekly_free_hunt_quota))
                if deep_runs > 0:
                    summary.charge_plan_entries.append(
                        DungeonFarmEntry(
                            target_plan='charge_plan',
                            category_name='恶名狩猎',
                            mission_type_name=route.mission_type_name,
                            mission_name=None,
                            plan_times=deep_runs,
                            card_num='默认数量',
                            stamina_per_run=NOTORIOUS_DEEP_STAMINA_PER_RUN,
                            total_stamina=deep_runs * NOTORIOUS_DEEP_STAMINA_PER_RUN,
                            material_label=f'{line.name}（深度追猎）',
                            lack_summary=f'总缺 {lack} 个，扣除每周免费额度 {opts.weekly_free_hunt_quota} 次后深度追猎 {deep_runs} 场',
                            priority=CATEGORY_PRIORITY['notorious'],
                            shortfall_items=[
                                ShortfallBadgeItem(
                                    name=line.name,
                                    lack=deep_runs,
                                    tier=0,
                                    unit=f'总缺 {lack} · 扣每周免费 {opts.weekly_free_hunt_quota} 次',
                                )
                            ],
                            total_cards=0,
                        )
                    )
