"""多角色养成材料联合规划、净缺口核算与副本刷取次数换算引擎（纯 Python，零 Qt/Win32 依赖）。"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

from .material_map import (
    MaterialDungeonRegistry,
    MaterialRoute,
    normalize_material_name,
)
from .models import (
    COMBAT_SIM_STAMINA_PER_CARD,
    AgentPlanStage,
    AvatarCalcResponse,
    CommonResourcePriority,
    DeepPursuitScope,
    DropRateMode,
    DungeonFarmEntry,
    MaterialItem,
    MaterialShortfall,
    PlanCalculationSummary,
    PlannerOptions,
    PlanScheduleMode,
    ShortfallBadgeItem,
    SynthesisMode,
)

# 最高难度（绳网 50 级「传奇绳匠」解锁）副本单次 / 单卡产出表
# 实战模拟室单卡消耗 20 电量；专业挑战室 40 电量/场；恶名狩猎免费 0 电量 / 深度追猎 60 电量/场
EXPERT_STAMINA_PER_RUN = 40
EXPERT_DROP_PER_RUN = 5
NOTORIOUS_DEEP_STAMINA_PER_RUN = 60
NOTORIOUS_DROP_PER_RUN = 1

DENNY_PER_CARD = 25_000

# (expected_midpoint, conservative_lower_bound)
DROP_PER_CARD: dict[str, tuple[float, float]] = {
    'agent_exp': (12_600.0, 10_800.0),      # 紫(3000)×3~4 + 蓝(600)×3~4
    'weapon_exp': (16_200.0, 14_400.0),     # 紫(3000)×4~5 + 蓝(600)×4~5
    'agent_cert': (1.50, 4.0 / 3.0),        # 紫×1 + 蓝×1~2（以紫等效计）
    'skill_chip': (11.0 / 6.0, 5.0 / 3.0),  # 紫×1 + 蓝×2~3（以紫等效计）
    'weapon_mod': (13.0 / 6.0, 2.0),        # 紫×1 + 蓝×3~4（以紫等效计）
}

# 精确有理数单卡产出（避免跨多角色刷本余料结转时产生浮点累积误差）
DROP_PER_CARD_EXACT: dict[str, tuple[Fraction, Fraction]] = {
    'agent_exp': (Fraction(12_600), Fraction(10_800)),
    'weapon_exp': (Fraction(16_200), Fraction(14_400)),
    'agent_cert': (Fraction(3, 2), Fraction(4, 3)),
    'skill_chip': (Fraction(11, 6), Fraction(5, 3)),
    'weapon_mod': (Fraction(13, 6), Fraction(2, 1)),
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

DEFERRED_STAGE_ORDER = 9999
DEFERRED_STAGE_KEY = 'deferred_common'
HARD_MATERIAL_CATEGORIES: frozenset[str] = frozenset(
    {'notorious', 'expert', 'agent_cert', 'skill_chip', 'weapon_mod'}
)


@dataclass(frozen=True)
class _StageContext:
    """内部排程阶段上下文（合并总算为 stage_order=0；顺位角色为 1..N；全局沉底段为 9999）。"""

    stage_order: int = 0
    stage_key: str = ''
    stage_label: str = ''
    avatar_id: int | None = None
    avatar_name: str = ''


def split_combat_sim_cards(
    total_cards: int,
    max_cards_per_run: int = 5,
) -> list[tuple[int, str]]:
    """将实战模拟室总需卡数 `C` 按单场最大卡数 `M`（1~5）拆分为 `[(plan_times, card_num_str), ...]`。

    示例：
      - C = 12, M = 4 -> [(3, '4')]（每日 240 电量 3 场正好耗尽，无余留）
      - C = 10, M = 4 -> [(2, '4'), (1, '2')]
      - C = 12, M = 5 -> [(2, '5'), (1, '2')]
      - C = 10, M = 1 -> [(10, '1')]
    """
    if total_cards <= 0:
        return []
    cap = max(1, min(5, int(max_cards_per_run)))
    full_runs, remainder = divmod(total_cards, cap)
    result: list[tuple[int, str]] = []
    if full_runs > 0:
        result.append((full_runs, str(cap)))
    if remainder > 0:
        result.append((1, str(remainder)))
    return result


def _pick_drop_rate(category: str, mode: DropRateMode) -> float:
    expected, conservative = DROP_PER_CARD[category]
    return expected if mode == DropRateMode.EXPECTED else conservative


def _pick_drop_rate_exact(category: str, mode: DropRateMode) -> Fraction:
    expected, conservative = DROP_PER_CARD_EXACT[category]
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


def _deduct_tiered_conservative(
    pool: list[int],
    needs: tuple[int, int, int],
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """三阶材料保守单向（3 合 1）按需最小合成扣减。

    原地更新 `pool`（`[绿, 蓝, 紫]`），返回 `(lacks, synthesized)`：
    1. 先按同阶直接抵扣；
    2. 蓝阶仍有缺口时，按需从绿阶 3:1 向上合成；
    3. 紫阶仍有缺口时，优先消耗现有蓝阶 3:1，仍不足时再用最少绿阶将蓝余数凑至 3 的倍数。
    此策略避免贪心全合成破坏后位代理人所需的低阶材料，同时完整保留 `mod 3` 余数。
    """
    g, b, p = pool[0], pool[1], pool[2]
    n_g, n_b, n_p = needs

    use_g = min(g, n_g)
    g -= use_g
    rem_g = n_g - use_g

    use_b = min(b, n_b)
    b -= use_b
    rem_b = n_b - use_b

    use_p = min(p, n_p)
    p -= use_p
    rem_p = n_p - use_p

    synth_b = 0
    synth_p = 0

    if rem_b > 0 and g >= SYNTHESIS_RATIO:
        s_g2b = min(g // SYNTHESIS_RATIO, rem_b)
        g -= s_g2b * SYNTHESIS_RATIO
        rem_b -= s_g2b
        synth_b += s_g2b

    if rem_p > 0:
        if b >= SYNTHESIS_RATIO:
            s_b2p = min(b // SYNTHESIS_RATIO, rem_p)
            b -= s_b2p * SYNTHESIS_RATIO
            rem_p -= s_b2p
            synth_p += s_b2p

        if rem_p > 0 and g >= SYNTHESIS_RATIO:
            max_b_from_g = g // SYNTHESIS_RATIO
            extra_p = min(rem_p, (b + max_b_from_g) // SYNTHESIS_RATIO)
            if extra_p > 0:
                need_b_total = extra_p * SYNTHESIS_RATIO
                use_b_mix = min(b, need_b_total)
                need_b_from_g = need_b_total - use_b_mix
                b -= use_b_mix
                g -= need_b_from_g * SYNTHESIS_RATIO
                rem_p -= extra_p
                synth_p += extra_p

    pool[0], pool[1], pool[2] = g, b, p
    return (rem_g, rem_b, rem_p), (0, synth_b, synth_p)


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
        """将多个代理人的 `avatar_calc` 或离线计算结果核算为材料缺口与副本刷取计划。

        支持两种排程策略：
        - `AGGREGATE`（合并总算）：汇总全部需求后统一扣减一次库存并按副本优先级排程；
        - `SEQUENTIAL_AGENT`（按代理人顺位逐个完成）：按输入顺序串行扣减共享库存池与刷本余料，
          逐代理人分段排程，并支持丁尼（及可选经验书）全局沉底。
        """
        opts = options or PlannerOptions()
        summary = PlanCalculationSummary(schedule_mode=opts.schedule_mode)
        if not calc_responses:
            return summary

        total_need, item_meta, owned_map, owned_name_map = self._collect_global_inputs(
            calc_responses=calc_responses,
            extra_owned_overrides=extra_owned_overrides,
            owned_by_name=owned_by_name,
        )

        if opts.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT:
            # 1) 始终生成全局汇总视角的 material_lines / unmapped / special / warnings
            self._run_global_aggregation(
                total_need=total_need,
                item_meta=item_meta,
                owned_map=owned_map,
                owned_name_map=owned_name_map,
                opts=opts,
                summary=summary,
                emit_entries=False,
            )
            # 2) 按代理人顺位串行扣减库存并分段生成副本刷取条目
            self._run_sequential_planning(
                calc_responses=calc_responses,
                item_meta=item_meta,
                owned_map=owned_map,
                owned_name_map=owned_name_map,
                opts=opts,
                summary=summary,
            )
        else:
            self._run_global_aggregation(
                total_need=total_need,
                item_meta=item_meta,
                owned_map=owned_map,
                owned_name_map=owned_name_map,
                opts=opts,
                summary=summary,
                emit_entries=True,
            )

        self._finalize_summary(summary, opts)
        return summary

    def _collect_global_inputs(
        self,
        calc_responses: list[AvatarCalcResponse],
        extra_owned_overrides: dict[int, int] | None,
        owned_by_name: dict[str, int] | None,
    ) -> tuple[dict[int, int], dict[int, MaterialItem], dict[int, int], dict[str, int]]:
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
                    item_meta[mat.item_id] = MaterialItem(
                        item_id=mat.item_id,
                        name=mat.name,
                        count=mat.count,
                        icon=mat.icon,
                        rarity=mat.rarity,
                        not_opened=mat.not_opened,
                    )
                elif mat.not_opened:
                    item_meta[mat.item_id].not_opened = True

        if extra_owned_overrides:
            for item_id, cnt in extra_owned_overrides.items():
                iid = int(item_id)
                val = max(0, int(cnt))
                owned_map[iid] = val
                if iid in item_meta and item_meta[iid].name:
                    owned_name_map[normalize_material_name(item_meta[iid].name)] = val

        # 若某材料只存在于 owned_name_map（如离线合成 ID），按规范化名称补齐到 owned_map；
        # 反之亦补齐至 owned_name_map（仅在缺失时），避免跨角色 ID/名称通道不一致
        for item_id, meta in item_meta.items():
            if not meta.name:
                continue
            norm = normalize_material_name(meta.name)
            if item_id not in owned_map and norm in owned_name_map:
                owned_map[item_id] = owned_name_map[norm]
            elif item_id in owned_map and norm not in owned_name_map:
                owned_name_map[norm] = owned_map[item_id]

        # 同时把经验家族三阶经验书从 owned_name_map 补齐到 owned_map，确保绿/蓝记录也被扣除
        for fam_key in ('agent_exp', 'weapon_exp'):
            for fam_iid, _exp_val, fam_name in self.registry.get_exp_family_items(fam_key):
                norm = normalize_material_name(fam_name)
                if fam_iid not in owned_map and norm in owned_name_map:
                    owned_map[fam_iid] = owned_name_map[norm]
                elif fam_iid in owned_map and norm not in owned_name_map:
                    owned_name_map[norm] = owned_map[fam_iid]

        # 对官方三阶材料 ID（1001xx/1002xx/1010xx），自动把同家族未出现在消耗清单但存在于
        # owned_map 的低阶/同族阶位库存同步到 owned_name_map，确保仅传 user_owns_materials 时亦可参与 3 合 1
        for item_id, meta in item_meta.items():
            route = self.registry.resolve(item_id, meta.name)
            if route is None or route.category not in ('agent_cert', 'skill_chip', 'weapon_mod'):
                continue
            inferred_fam, inferred_tier = _infer_tier_from_item_id(item_id)
            if inferred_fam is None or inferred_tier != route.tier:
                continue
            fam_names = self.registry.get_tiered_family_names(route.family_key)
            if len(fam_names) < 3:
                continue
            base_id = item_id - inferred_tier * 10
            for sibling_tier in (1, 2, 3):
                sibling_iid = base_id + sibling_tier * 10
                sibling_name = fam_names[sibling_tier - 1]
                if sibling_iid in owned_map and sibling_name not in owned_name_map:
                    owned_name_map[sibling_name] = owned_map[sibling_iid]

        return total_need, item_meta, owned_map, owned_name_map

    def _group_materials(
        self,
        need_by_id: dict[int, int],
        meta_by_id: dict[int, MaterialItem],
    ) -> tuple[
        dict[str, list[tuple[MaterialItem, MaterialRoute]]],
        dict[str, list[tuple[MaterialItem, MaterialRoute]]],
        list[tuple[MaterialItem, MaterialRoute | None]],
    ]:
        exp_groups: dict[str, list[tuple[MaterialItem, MaterialRoute]]] = defaultdict(list)
        tiered_groups: dict[str, list[tuple[MaterialItem, MaterialRoute]]] = defaultdict(list)
        single_items: list[tuple[MaterialItem, MaterialRoute | None]] = []

        for item_id, need_cnt in need_by_id.items():
            if need_cnt <= 0:
                continue
            meta = meta_by_id[item_id]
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

        return exp_groups, tiered_groups, single_items

    def _run_global_aggregation(
        self,
        total_need: dict[int, int],
        item_meta: dict[int, MaterialItem],
        owned_map: dict[int, int],
        owned_name_map: dict[str, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
        emit_entries: bool,
    ) -> None:
        exp_groups, tiered_groups, single_items = self._group_materials(total_need, item_meta)
        stage = _StageContext()
        free_quota_state = [max(0, opts.weekly_free_hunt_quota)]
        resolved_deep_scope = opts.resolved_deep_pursuit_scope()

        for fam_key, items_and_routes in exp_groups.items():
            self._process_exp_family(
                fam_key,
                items_and_routes,
                owned_map,
                opts,
                summary,
                stage=stage,
                emit_entries=emit_entries,
            )

        for fam_key, items_and_routes in tiered_groups.items():
            self._process_tiered_family(
                fam_key,
                items_and_routes,
                owned_map,
                owned_name_map,
                opts,
                summary,
                stage=stage,
                emit_entries=emit_entries,
            )

        # 周本条目按首领名稳定排序，确保共享免费额度扣减顺序与恶名狩猎计划排序完全一致
        non_notorious: list[tuple[MaterialItem, MaterialRoute | None]] = []
        notorious_items: list[tuple[MaterialItem, MaterialRoute]] = []
        for item, route in single_items:
            if route is not None and route.category == 'notorious':
                notorious_items.append((item, route))
            else:
                non_notorious.append((item, route))

        notorious_items.sort(key=lambda pair: (pair[1].mission_type_name, pair[0].item_id))

        for item, route in non_notorious:
            self._process_single_item(
                item,
                route,
                owned_map,
                opts,
                summary,
                stage=stage,
                free_quota_state=free_quota_state,
                allow_deep_for_stage=False,
                emit_entries=emit_entries,
            )

        for item, route in notorious_items:
            self._process_single_item(
                item,
                route,
                owned_map,
                opts,
                summary,
                stage=stage,
                free_quota_state=free_quota_state,
                allow_deep_for_stage=(resolved_deep_scope == DeepPursuitScope.ALL_AGENTS),
                emit_entries=emit_entries,
            )

    def _resolve_deferred_categories(self, opts: PlannerOptions) -> set[str]:
        deferred: set[str] = set()
        if opts.common_resource_priority == CommonResourcePriority.DENNY_GLOBAL_LAST:
            if opts.include_denny:
                deferred.add('denny')
        elif opts.common_resource_priority == CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST:
            if opts.include_denny:
                deferred.add('denny')
            if opts.include_agent_exp:
                deferred.add('agent_exp')
            if opts.include_weapon_exp:
                deferred.add('weapon_exp')
        return deferred

    def _resolve_deferred_stage_label(self, deferred_categories: set[str]) -> str:
        has_denny = 'denny' in deferred_categories
        has_exp = bool(deferred_categories & {'agent_exp', 'weapon_exp'})
        if has_denny and has_exp:
            return '全局沉底 · 丁尼与经验'
        if has_denny:
            return '全局沉底 · 丁尼'
        return '全局沉底 · 经验'

    def _run_sequential_planning(
        self,
        calc_responses: list[AvatarCalcResponse],
        item_meta: dict[int, MaterialItem],
        owned_map: dict[int, int],
        owned_name_map: dict[str, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
    ) -> None:
        deferred_categories = self._resolve_deferred_categories(opts)
        resolved_deep_scope = opts.resolved_deep_pursuit_scope()
        max_cards = opts.resolved_max_cards_per_run()
        daily = max(1, opts.daily_stamina)

        # ── 初始化物理库存池与独立虚拟刷本余料池 ──────────────────────────
        exp_pool: dict[str, int] = {}
        tiered_cons_pool: dict[str, list[int]] = {}
        tiered_bidir_pool: dict[str, int] = {}
        single_pool: dict[str, int] = {}

        # 预先按路由归集全局出现的 item_id，用于准确初始化各家族物理库存
        exp_meta_ids: dict[str, list[tuple[int, int]]] = defaultdict(list)
        tiered_meta_ids: dict[tuple[str, int], list[int]] = defaultdict(list)
        single_meta_ids: dict[str, list[tuple[int, str]]] = defaultdict(list)

        for iid, meta in item_meta.items():
            route = self.registry.resolve(iid, meta.name)
            if route is None:
                continue
            if route.category in ('agent_exp', 'weapon_exp'):
                exp_meta_ids[route.family_key].append((iid, route.exp_value))
            elif route.category in ('agent_cert', 'skill_chip', 'weapon_mod'):
                tiered_meta_ids[(route.family_key, route.tier)].append(iid)
            else:
                single_meta_ids[route.family_key].append((iid, meta.name))

        def get_exp_pool(fam_key: str) -> int:
            if fam_key not in exp_pool:
                counted: set[int] = set()
                total_exp = 0
                for iid, exp_val in exp_meta_ids.get(fam_key, ()):
                    if iid not in counted:
                        counted.add(iid)
                        total_exp += owned_map.get(iid, 0) * exp_val
                for fam_iid, exp_val, _ in self.registry.get_exp_family_items(fam_key):
                    if fam_iid not in counted:
                        counted.add(fam_iid)
                        total_exp += owned_map.get(fam_iid, 0) * exp_val
                exp_pool[fam_key] = total_exp
            return exp_pool[fam_key]

        def get_tiered_pools(fam_key: str) -> tuple[list[int], int]:
            if fam_key not in tiered_cons_pool:
                fam_names = self.registry.get_tiered_family_names(fam_key)
                tiers = [0, 0, 0]
                for tier_idx in (1, 2, 3):
                    found: int | None = None
                    for iid in tiered_meta_ids.get((fam_key, tier_idx), ()):
                        if iid in owned_map:
                            found = owned_map[iid]
                            break
                    if found is None and tier_idx <= len(fam_names):
                        found = owned_name_map.get(fam_names[tier_idx - 1], 0)
                    tiers[tier_idx - 1] = max(0, found or 0)
                tiered_cons_pool[fam_key] = tiers
                tiered_bidir_pool[fam_key] = (
                    tiers[0]
                    + tiers[1] * SYNTHESIS_RATIO
                    + tiers[2] * (SYNTHESIS_RATIO ** 2)
                )
            return tiered_cons_pool[fam_key], tiered_bidir_pool[fam_key]

        def get_single_pool(pool_key: str, fallback_iid: int, fallback_name: str) -> int:
            if pool_key not in single_pool:
                found: int | None = None
                for iid, _ in single_meta_ids.get(pool_key, ()):
                    if iid in owned_map:
                        found = owned_map[iid]
                        break
                if found is None and fallback_iid in owned_map:
                    found = owned_map[fallback_iid]
                if found is None and fallback_name:
                    found = owned_name_map.get(normalize_material_name(fallback_name), 0)
                single_pool[pool_key] = max(0, found or 0)
            return single_pool[pool_key]

        # 独立刷本余料池（绝不回写到真实物理库存展示）
        exp_surplus: dict[str, Fraction] = defaultdict(Fraction)
        tiered_surplus: dict[str, Fraction] = defaultdict(Fraction)
        single_surplus: dict[str, int] = defaultdict(int)

        # 全局沉底资源累计需求 & 只读顺位预扣追踪器（用于填充 AgentPlanStage.deferred_*_lack）
        deferred_denny_need = 0
        deferred_denny_route: MaterialRoute | None = None
        deferred_exp_needs: dict[str, int] = defaultdict(int)
        deferred_exp_routes: dict[str, MaterialRoute] = {}
        deferred_exp_top_items: dict[str, MaterialItem] = {}

        initial_denny_owned = get_single_pool('denny', 10, '丁尼')
        ro_denny_pool = initial_denny_owned
        ro_exp_pool: dict[str, int] = {
            'agent_exp': get_exp_pool('agent_exp'),
            'weapon_exp': get_exp_pool('weapon_exp'),
        }

        remaining_free_quota = max(0, opts.weekly_free_hunt_quota)
        first_active_agent_claimed = False
        cumulative_stamina = 0
        used_stage_keys: set[str] = set()

        for idx, resp in enumerate(calc_responses, start=1):
            avatar_id = resp.avatar_id
            avatar_name = (resp.avatar_name or '').strip() or f'代理人#{avatar_id}'
            stage_key = f'agent:{avatar_id}'
            if stage_key in used_stage_keys:
                stage_key = f'agent:{avatar_id}:{idx}'
            used_stage_keys.add(stage_key)
            stage_label = f'#{idx} {avatar_name}'
            stage_ctx = _StageContext(
                stage_order=idx,
                stage_key=stage_key,
                stage_label=stage_label,
                avatar_id=avatar_id,
                avatar_name=avatar_name,
            )

            agent_need: dict[int, int] = defaultdict(int)
            agent_meta: dict[int, MaterialItem] = {}
            for mat in (*resp.avatar_consume, *resp.skill_consume, *resp.weapon_consume):
                if mat.count <= 0:
                    continue
                agent_need[mat.item_id] += mat.count
                if mat.item_id not in agent_meta:
                    agent_meta[mat.item_id] = MaterialItem(
                        item_id=mat.item_id,
                        name=mat.name,
                        count=mat.count,
                        icon=mat.icon,
                        rarity=mat.rarity,
                        not_opened=mat.not_opened,
                    )
                elif mat.not_opened:
                    agent_meta[mat.item_id].not_opened = True

            exp_groups, tiered_groups, single_items = self._group_materials(agent_need, agent_meta)

            stage_charge_entries: list[DungeonFarmEntry] = []
            stage_notorious_entries: list[DungeonFarmEntry] = []

            has_hard_need = False
            has_inline_exp_need = False
            has_inline_denny_need = False
            stage_deferred_denny_lack = 0
            stage_deferred_agent_exp_lack = 0
            stage_deferred_weapon_exp_lack = 0

            # 暂存本角色的周本缺口，待本角色全部材料扣减完毕并确定是否命中首位后再决定深度追猎
            pending_notorious: list[tuple[MaterialItem, MaterialRoute, int]] = []

            # ── (a) 经验家族 ───────────────────────────────────────────
            for fam_key, items_and_routes in exp_groups.items():
                sample_route = items_and_routes[0][1]
                if any(item.not_opened for item, _ in items_and_routes):
                    continue
                if sample_route.category == 'agent_exp' and not opts.include_agent_exp:
                    continue
                if sample_route.category == 'weapon_exp' and not opts.include_weapon_exp:
                    continue

                need_exp = sum(item.count * route.exp_value for item, route in items_and_routes)
                if need_exp <= 0:
                    continue

                top_item = max(items_and_routes, key=lambda pair: pair[1].tier)[0]

                if sample_route.category in deferred_categories:
                    deferred_exp_needs[fam_key] += need_exp
                    deferred_exp_routes[fam_key] = sample_route
                    deferred_exp_top_items[fam_key] = top_item
                    ro_avail = ro_exp_pool.get(fam_key, 0)
                    ro_used = min(ro_avail, need_exp)
                    ro_exp_pool[fam_key] = ro_avail - ro_used
                    exp_lack_ro = need_exp - ro_used
                    if sample_route.category == 'agent_exp':
                        stage_deferred_agent_exp_lack += exp_lack_ro
                    else:
                        stage_deferred_weapon_exp_lack += exp_lack_ro
                    continue

                avail_exp = get_exp_pool(fam_key)
                used_exp = min(avail_exp, need_exp)
                exp_pool[fam_key] = avail_exp - used_exp
                lack_exp = need_exp - used_exp
                if lack_exp <= 0:
                    continue

                surplus = exp_surplus[fam_key]
                lack_frac = Fraction(lack_exp)
                used_surplus = min(surplus, lack_frac)
                exp_surplus[fam_key] = surplus - used_surplus
                net_lack_frac = lack_frac - used_surplus
                if net_lack_frac <= 0:
                    continue

                rate = _pick_drop_rate_exact(sample_route.category, opts.drop_rate_mode)
                total_cards = math.ceil(net_lack_frac / rate)
                exp_surplus[fam_key] += total_cards * rate - net_lack_frac
                has_inline_exp_need = True

                self._append_exp_entries(
                    target_list=stage_charge_entries,
                    fam_key=fam_key,
                    sample_route=sample_route,
                    top_item=top_item,
                    lack_exp=lack_exp,
                    total_cards=total_cards,
                    used_carryover=(used_surplus > 0),
                    stage=stage_ctx,
                    max_cards_per_run=max_cards,
                )

            # ── (b) 三阶材料家族（认证章 / 技能芯片 / 音擎组件）───────────
            for fam_key, items_and_routes in tiered_groups.items():
                sorted_pairs = sorted(items_and_routes, key=lambda pair: pair[1].tier)
                sample_route = sorted_pairs[0][1]
                if any(item.not_opened for item, _ in sorted_pairs):
                    continue

                need_by_tier = [0, 0, 0]
                names_by_tier: dict[int, str] = {}
                for item, route in sorted_pairs:
                    if 1 <= route.tier <= 3:
                        need_by_tier[route.tier - 1] += item.count
                        names_by_tier[route.tier] = item.name
                fam_names = self.registry.get_tiered_family_names(fam_key)
                for t_idx, t_name in enumerate(fam_names, start=1):
                    names_by_tier.setdefault(t_idx, t_name)

                cons_pool, bidir_avail = get_tiered_pools(fam_key)
                needs_tuple = (need_by_tier[0], need_by_tier[1], need_by_tier[2])

                if opts.synthesis_mode == SynthesisMode.BIDIRECTIONAL:
                    # 精确整数绿等效串行扣减；同时推算展示用各阶参考缺口（基于只读副本）
                    cons_preview = list(cons_pool)
                    preview_lacks, _ = _deduct_tiered_conservative(cons_preview, needs_tuple)
                    need_green_equiv = (
                        need_by_tier[0]
                        + need_by_tier[1] * SYNTHESIS_RATIO
                        + need_by_tier[2] * (SYNTHESIS_RATIO ** 2)
                    )
                    used_green = min(bidir_avail, need_green_equiv)
                    tiered_bidir_pool[fam_key] = bidir_avail - used_green
                    lack_green = need_green_equiv - used_green
                    # 同步更新保守池副本，确保后续双向展示参考不漂移
                    cons_pool[:] = cons_preview
                    if lack_green <= 0:
                        continue
                    lack_purple_equiv = Fraction(lack_green, SYNTHESIS_RATIO ** 2)
                    preview_green = (
                        preview_lacks[0]
                        + preview_lacks[1] * SYNTHESIS_RATIO
                        + preview_lacks[2] * (SYNTHESIS_RATIO ** 2)
                    )
                    # 若发生高阶向低阶反向折抵导致单向明细与双向净缺口不一致，则展示高阶等效徽章
                    display_lacks = preview_lacks if preview_green == lack_green else (0, 0, 0)
                else:
                    lacks_tuple, _ = _deduct_tiered_conservative(cons_pool, needs_tuple)
                    lack_green = (
                        lacks_tuple[0]
                        + lacks_tuple[1] * SYNTHESIS_RATIO
                        + lacks_tuple[2] * (SYNTHESIS_RATIO ** 2)
                    )
                    if lack_green <= 0:
                        continue
                    lack_purple_equiv = Fraction(lack_green, SYNTHESIS_RATIO ** 2)
                    display_lacks = lacks_tuple

                surplus = tiered_surplus[fam_key]
                used_surplus = min(surplus, lack_purple_equiv)
                tiered_surplus[fam_key] = surplus - used_surplus
                net_lack_purple = lack_purple_equiv - used_surplus
                if net_lack_purple <= 0:
                    continue

                rate = _pick_drop_rate_exact(sample_route.category, opts.drop_rate_mode)
                total_cards = math.ceil(net_lack_purple / rate)
                if total_cards <= 0:
                    continue
                tiered_surplus[fam_key] += total_cards * rate - net_lack_purple
                has_hard_need = True

                self._append_tiered_entries(
                    target_list=stage_charge_entries,
                    fam_key=fam_key,
                    sample_route=sample_route,
                    display_lacks=display_lacks,
                    names_by_tier=names_by_tier,
                    lack_purple_equiv=float(lack_purple_equiv),
                    total_cards=total_cards,
                    used_carryover=(used_surplus > 0),
                    stage=stage_ctx,
                    max_cards_per_run=max_cards,
                )

            # ── (c) 单阶材料（丁尼 / 专业挑战 / 周本）────────────────────
            # 本角色内周本亦按首领名稳定排序
            sorted_single = sorted(
                single_items,
                key=lambda pair: (
                    0 if (pair[1] is not None and pair[1].category == 'notorious') else 1,
                    pair[1].mission_type_name if pair[1] is not None else '',
                    pair[0].item_id,
                ),
            )
            for item, route in sorted_single:
                if route is None or route.category == 'special' or item.not_opened:
                    continue

                if route.category == 'denny':
                    if not opts.include_denny:
                        continue
                    if 'denny' in deferred_categories:
                        deferred_denny_need += item.count
                        deferred_denny_route = route
                        ro_used = min(ro_denny_pool, item.count)
                        ro_denny_pool -= ro_used
                        stage_deferred_denny_lack += item.count - ro_used
                        continue

                    avail_denny = get_single_pool('denny', item.item_id, item.name or '丁尼')
                    used_denny = min(avail_denny, item.count)
                    single_pool['denny'] = avail_denny - used_denny
                    lack_denny = item.count - used_denny
                    if lack_denny <= 0:
                        continue

                    surplus_d = single_surplus['denny']
                    used_surplus_d = min(surplus_d, lack_denny)
                    single_surplus['denny'] = surplus_d - used_surplus_d
                    net_lack_denny = lack_denny - used_surplus_d
                    if net_lack_denny <= 0:
                        continue

                    total_cards = math.ceil(net_lack_denny / DENNY_PER_CARD)
                    single_surplus['denny'] += total_cards * DENNY_PER_CARD - net_lack_denny
                    has_inline_denny_need = True
                    self._append_denny_entries(
                        target_list=stage_charge_entries,
                        route=route,
                        lack_denny=lack_denny,
                        total_cards=total_cards,
                        used_carryover=(used_surplus_d > 0),
                        stage=stage_ctx,
                        max_cards_per_run=max_cards,
                    )
                    continue

                if route.category == 'expert':
                    pool_key = route.family_key
                    avail = get_single_pool(pool_key, item.item_id, item.name)
                    used = min(avail, item.count)
                    single_pool[pool_key] = avail - used
                    lack = item.count - used
                    if lack <= 0:
                        continue

                    surplus_e = single_surplus[pool_key]
                    used_surplus_e = min(surplus_e, lack)
                    single_surplus[pool_key] = surplus_e - used_surplus_e
                    net_lack = lack - used_surplus_e
                    if net_lack <= 0:
                        continue

                    runs = math.ceil(net_lack / EXPERT_DROP_PER_RUN)
                    single_surplus[pool_key] += runs * EXPERT_DROP_PER_RUN - net_lack
                    has_hard_need = True
                    self._append_expert_entry(
                        target_list=stage_charge_entries,
                        route=route,
                        material_name=item.name or route.family_label,
                        lack=lack,
                        runs=runs,
                        used_carryover=(used_surplus_e > 0),
                        stage=stage_ctx,
                    )
                    continue

                if route.category == 'notorious':
                    pool_key = route.family_key
                    avail = get_single_pool(pool_key, item.item_id, item.name)
                    used = min(avail, item.count)
                    single_pool[pool_key] = avail - used
                    lack = item.count - used
                    if lack <= 0:
                        continue

                    has_hard_need = True
                    pending_notorious.append((item, route, lack))

            # ── (d) 判定本角色达标状态与首位深度追猎归属 ────────────────
            hard_material_fulfilled = not has_hard_need
            has_deferred_lack = (
                stage_deferred_denny_lack > 0
                or stage_deferred_agent_exp_lack > 0
                or stage_deferred_weapon_exp_lack > 0
            )
            already_fulfilled = (
                hard_material_fulfilled
                and not has_inline_exp_need
                and not has_inline_denny_need
                and not has_deferred_lack
            )

            is_first_active_agent = False
            if not already_fulfilled and not first_active_agent_claimed:
                is_first_active_agent = True
                first_active_agent_claimed = True

            allow_deep_for_agent = (
                resolved_deep_scope == DeepPursuitScope.ALL_AGENTS
                or (resolved_deep_scope == DeepPursuitScope.FIRST_AGENT and is_first_active_agent)
            )

            # ── (e) 结算周本条目与共享免费额度 ────────────────────────────
            for item, route, lack in pending_notorious:
                runs = math.ceil(lack / NOTORIOUS_DROP_PER_RUN)
                free_used = min(remaining_free_quota, runs)
                remaining_free_quota -= free_used
                self._append_notorious_entries(
                    notorious_list=stage_notorious_entries,
                    charge_list=stage_charge_entries,
                    route=route,
                    material_name=item.name or route.family_label,
                    lack=lack,
                    runs=runs,
                    free_used=free_used,
                    allow_deep=allow_deep_for_agent,
                    stage=stage_ctx,
                )

            summary.charge_plan_entries.extend(stage_charge_entries)
            summary.notorious_hunt_entries.extend(stage_notorious_entries)

            stage_stamina = sum(e.total_stamina for e in stage_charge_entries)
            cumulative_stamina += stage_stamina
            summary.agent_stages.append(
                AgentPlanStage(
                    order=idx,
                    stage_key=stage_key,
                    avatar_id=avatar_id,
                    avatar_name=avatar_name,
                    total_stamina=stage_stamina,
                    estimated_days=round(stage_stamina / daily, 1),
                    cumulative_stamina=cumulative_stamina,
                    cumulative_days=round(cumulative_stamina / daily, 1),
                    deferred_denny_lack=stage_deferred_denny_lack,
                    deferred_agent_exp_lack=stage_deferred_agent_exp_lack,
                    deferred_weapon_exp_lack=stage_deferred_weapon_exp_lack,
                    already_fulfilled=already_fulfilled,
                    hard_material_fulfilled=hard_material_fulfilled,
                )
            )

        # ── (f) 全局沉底段（stage_order = 9999）──────────────────────────
        if deferred_categories:
            deferred_ctx = _StageContext(
                stage_order=DEFERRED_STAGE_ORDER,
                stage_key=DEFERRED_STAGE_KEY,
                stage_label=self._resolve_deferred_stage_label(deferred_categories),
                avatar_id=None,
                avatar_name='',
            )
            for fam_key in ('agent_exp', 'weapon_exp'):
                need_exp = deferred_exp_needs.get(fam_key, 0)
                if need_exp <= 0 or fam_key not in deferred_exp_routes:
                    continue
                owned_exp = get_exp_pool(fam_key)
                lack_exp = max(0, need_exp - owned_exp)
                if lack_exp <= 0:
                    continue
                sample_route = deferred_exp_routes[fam_key]
                rate = _pick_drop_rate_exact(sample_route.category, opts.drop_rate_mode)
                total_cards = math.ceil(Fraction(lack_exp) / rate)
                self._append_exp_entries(
                    target_list=summary.charge_plan_entries,
                    fam_key=fam_key,
                    sample_route=sample_route,
                    top_item=deferred_exp_top_items[fam_key],
                    lack_exp=lack_exp,
                    total_cards=total_cards,
                    used_carryover=False,
                    stage=deferred_ctx,
                    max_cards_per_run=max_cards,
                )

            if 'denny' in deferred_categories and deferred_denny_need > 0 and deferred_denny_route is not None:
                lack_denny = max(0, deferred_denny_need - initial_denny_owned)
                if lack_denny > 0:
                    total_cards = math.ceil(lack_denny / DENNY_PER_CARD)
                    self._append_denny_entries(
                        target_list=summary.charge_plan_entries,
                        route=deferred_denny_route,
                        lack_denny=lack_denny,
                        total_cards=total_cards,
                        used_carryover=False,
                        stage=deferred_ctx,
                        max_cards_per_run=max_cards,
                    )

    def _finalize_summary(self, summary: PlanCalculationSummary, opts: PlannerOptions) -> None:
        summary.charge_plan_entries.sort(
            key=lambda e: (
                e.stage_order,
                e.priority,
                e.category_name,
                e.mission_type_name,
                e.mission_name or '',
                -int(e.card_num) if e.card_num.isdigit() else 0,
            )
        )
        summary.notorious_hunt_entries.sort(
            key=lambda e: (e.stage_order, e.priority, e.mission_type_name)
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

    # ─── 副本条目构造辅助方法（合并总算 / 顺位分段 / 全局沉底共用）─────────

    def _append_exp_entries(
        self,
        target_list: list[DungeonFarmEntry],
        fam_key: str,
        sample_route: MaterialRoute,
        top_item: MaterialItem,
        lack_exp: int,
        total_cards: int,
        used_carryover: bool,
        stage: _StageContext,
        max_cards_per_run: int = 5,
    ) -> None:
        fam_items = self.registry.get_exp_family_items(fam_key)
        top_exp_name = (
            max(fam_items, key=lambda it: it[1])[2]
            if fam_items
            else (top_item.name or sample_route.family_label)
        )
        purple_lack = math.ceil(lack_exp / 3000) if lack_exp > 0 else 0
        carry_note = '，含前序余料抵扣' if used_carryover else ''
        badges = [
            ShortfallBadgeItem(
                name=top_exp_name,
                lack=purple_lack,
                tier=3,
                unit=f'约 {lack_exp:,} EXP',
            )
        ]
        for plan_times, card_num in split_combat_sim_cards(total_cards, max_cards_per_run):
            stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
            target_list.append(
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
                    lack_summary=(
                        f'缺 {lack_exp:,} EXP（约 {purple_lack} 个{top_exp_name}，'
                        f'需 {total_cards} 卡{carry_note}）'
                    ),
                    priority=CATEGORY_PRIORITY[sample_route.category],
                    shortfall_items=list(badges),
                    total_cards=total_cards,
                    stage_order=stage.stage_order,
                    stage_key=stage.stage_key,
                    stage_label=stage.stage_label,
                    avatar_id=stage.avatar_id,
                    avatar_name=stage.avatar_name,
                )
            )

    def _append_tiered_entries(
        self,
        target_list: list[DungeonFarmEntry],
        fam_key: str,
        sample_route: MaterialRoute,
        display_lacks: tuple[int, int, int],
        names_by_tier: dict[int, str],
        lack_purple_equiv: float,
        total_cards: int,
        used_carryover: bool,
        stage: _StageContext,
        max_cards_per_run: int = 5,
    ) -> None:
        fam_names = self.registry.get_tiered_family_names(fam_key)
        lack_desc_parts: list[str] = []
        shortfall_items: list[ShortfallBadgeItem] = []

        for tier_idx in (1, 2, 3):
            tier_lack = display_lacks[tier_idx - 1]
            if tier_lack <= 0:
                continue
            tier_name = names_by_tier.get(tier_idx) or (
                fam_names[tier_idx - 1] if tier_idx <= len(fam_names) else sample_route.family_label
            )
            lack_desc_parts.append(f'{tier_name}缺{tier_lack}')
            shortfall_items.append(
                ShortfallBadgeItem(name=tier_name, lack=tier_lack, tier=tier_idx)
            )

        if not lack_desc_parts:
            lack_desc_parts = [f'折合高阶等效缺 {lack_purple_equiv:.2f}']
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

        carry_note = '，含前序余料抵扣' if used_carryover else ''
        lack_desc = '、'.join(lack_desc_parts) + f'（需 {total_cards} 卡{carry_note}）'

        for plan_times, card_num in split_combat_sim_cards(total_cards, max_cards_per_run):
            stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
            target_list.append(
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
                    stage_order=stage.stage_order,
                    stage_key=stage.stage_key,
                    stage_label=stage.stage_label,
                    avatar_id=stage.avatar_id,
                    avatar_name=stage.avatar_name,
                )
            )

    def _append_denny_entries(
        self,
        target_list: list[DungeonFarmEntry],
        route: MaterialRoute,
        lack_denny: int,
        total_cards: int,
        used_carryover: bool,
        stage: _StageContext,
        max_cards_per_run: int = 5,
    ) -> None:
        denny_badges = [ShortfallBadgeItem(name='丁尼', lack=lack_denny, tier=0)]
        carry_note = '，含前序余料抵扣' if used_carryover else ''
        for plan_times, card_num in split_combat_sim_cards(total_cards, max_cards_per_run):
            stamina_per_run = int(card_num) * COMBAT_SIM_STAMINA_PER_CARD
            target_list.append(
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
                    lack_summary=f'缺 {lack_denny:,} 丁尼（需 {total_cards} 卡{carry_note}）',
                    priority=CATEGORY_PRIORITY['denny'],
                    shortfall_items=list(denny_badges),
                    total_cards=total_cards,
                    stage_order=stage.stage_order,
                    stage_key=stage.stage_key,
                    stage_label=stage.stage_label,
                    avatar_id=stage.avatar_id,
                    avatar_name=stage.avatar_name,
                )
            )

    def _append_expert_entry(
        self,
        target_list: list[DungeonFarmEntry],
        route: MaterialRoute,
        material_name: str,
        lack: int,
        runs: int,
        used_carryover: bool,
        stage: _StageContext,
    ) -> None:
        carry_note = '，含前序余料抵扣' if used_carryover else ''
        target_list.append(
            DungeonFarmEntry(
                target_plan='charge_plan',
                category_name=route.dungeon_category,
                mission_type_name=route.mission_type_name,
                mission_name=None,
                plan_times=runs,
                card_num='默认数量',
                stamina_per_run=EXPERT_STAMINA_PER_RUN,
                total_stamina=runs * EXPERT_STAMINA_PER_RUN,
                material_label=material_name,
                lack_summary=(
                    f'{material_name}缺 {lack} 个'
                    f'（{EXPERT_DROP_PER_RUN} 个/场，需 {runs} 场{carry_note}）'
                ),
                priority=CATEGORY_PRIORITY['expert'],
                shortfall_items=[
                    ShortfallBadgeItem(
                        name=material_name,
                        lack=lack,
                        tier=0,
                        unit=f'{EXPERT_DROP_PER_RUN}个/场',
                    )
                ],
                total_cards=0,
                stage_order=stage.stage_order,
                stage_key=stage.stage_key,
                stage_label=stage.stage_label,
                avatar_id=stage.avatar_id,
                avatar_name=stage.avatar_name,
            )
        )

    def _append_notorious_entries(
        self,
        notorious_list: list[DungeonFarmEntry],
        charge_list: list[DungeonFarmEntry],
        route: MaterialRoute,
        material_name: str,
        lack: int,
        runs: int,
        free_used: int,
        allow_deep: bool,
        stage: _StageContext,
    ) -> None:
        notorious_list.append(
            DungeonFarmEntry(
                target_plan='notorious_hunt',
                category_name='恶名狩猎',
                mission_type_name=route.mission_type_name,
                mission_name=None,
                plan_times=runs,
                card_num='默认数量',
                stamina_per_run=0,
                total_stamina=0,
                material_label=material_name,
                lack_summary=f'{material_name}缺 {lack} 个（优先使用每周免费额度，共需 {runs} 场）',
                priority=CATEGORY_PRIORITY['notorious'],
                shortfall_items=[
                    ShortfallBadgeItem(
                        name=material_name,
                        lack=lack,
                        tier=0,
                        unit=f'{NOTORIOUS_DROP_PER_RUN}个/场',
                    )
                ],
                total_cards=0,
                stage_order=stage.stage_order,
                stage_key=stage.stage_key,
                stage_label=stage.stage_label,
                avatar_id=stage.avatar_id,
                avatar_name=stage.avatar_name,
            )
        )

        if allow_deep:
            deep_runs = max(0, runs - max(0, free_used))
            if deep_runs > 0:
                charge_list.append(
                    DungeonFarmEntry(
                        target_plan='charge_plan',
                        category_name='恶名狩猎',
                        mission_type_name=route.mission_type_name,
                        mission_name=None,
                        plan_times=deep_runs,
                        card_num='默认数量',
                        stamina_per_run=NOTORIOUS_DEEP_STAMINA_PER_RUN,
                        total_stamina=deep_runs * NOTORIOUS_DEEP_STAMINA_PER_RUN,
                        material_label=f'{material_name}（深度追猎）',
                        lack_summary=(
                            f'总缺 {lack} 个，扣除每周免费额度 {free_used} 次后深度追猎 {deep_runs} 场'
                        ),
                        priority=CATEGORY_PRIORITY['notorious'],
                        shortfall_items=[
                            ShortfallBadgeItem(
                                name=material_name,
                                lack=deep_runs,
                                tier=0,
                                unit=f'总缺 {lack} · 扣每周免费 {free_used} 次',
                            )
                        ],
                        total_cards=0,
                        stage_order=stage.stage_order,
                        stage_key=stage.stage_key,
                        stage_label=stage.stage_label,
                        avatar_id=stage.avatar_id,
                        avatar_name=stage.avatar_name,
                    )
                )

    # ─── 全局汇总核算分支（合并总算 + Tab 3 全局材料缺口视图）─────────────

    def _process_exp_family(
        self,
        fam_key: str,
        items_and_routes: list[tuple[MaterialItem, MaterialRoute]],
        owned_map: dict[int, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
        stage: _StageContext,
        emit_entries: bool,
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

        if not emit_entries or lack_exp <= 0:
            return
        if sample_route.category == 'agent_exp' and not opts.include_agent_exp:
            return
        if sample_route.category == 'weapon_exp' and not opts.include_weapon_exp:
            return

        exp_per_card = _pick_drop_rate_exact(sample_route.category, opts.drop_rate_mode)
        total_cards = math.ceil(Fraction(lack_exp) / exp_per_card)
        self._append_exp_entries(
            target_list=summary.charge_plan_entries,
            fam_key=fam_key,
            sample_route=sample_route,
            top_item=top_item,
            lack_exp=lack_exp,
            total_cards=total_cards,
            used_carryover=False,
            stage=stage,
            max_cards_per_run=opts.resolved_max_cards_per_run(),
        )

    def _process_tiered_family(
        self,
        fam_key: str,
        items_and_routes: list[tuple[MaterialItem, MaterialRoute]],
        owned_map: dict[int, int],
        owned_name_map: dict[str, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
        stage: _StageContext,
        emit_entries: bool,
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

        # 换算刷取等效紫数（精确有理数）
        if opts.synthesis_mode == SynthesisMode.BIDIRECTIONAL:
            folded_green = sum(
                (line.need - line.owned) * (SYNTHESIS_RATIO ** (line.tier - 1))
                for line in lines
            )
            lack_purple_equiv = Fraction(max(0, folded_green), SYNTHESIS_RATIO ** 2)
            if lack_purple_equiv <= 0:
                for line in lines:
                    line.lack = 0
        else:
            lack_green = sum(
                line.lack * (SYNTHESIS_RATIO ** (line.tier - 1))
                for line in lines
            )
            lack_purple_equiv = Fraction(lack_green, SYNTHESIS_RATIO ** 2)

        summary.material_lines.extend(lines)

        if not emit_entries or any(line.not_opened for line in lines) or lack_purple_equiv <= 0:
            return

        purple_per_card = _pick_drop_rate_exact(sample_route.category, opts.drop_rate_mode)
        total_cards = math.ceil(lack_purple_equiv / purple_per_card)
        if total_cards <= 0:
            return

        display_lacks = (
            lines_by_tier[1].lack if 1 in lines_by_tier else 0,
            lines_by_tier[2].lack if 2 in lines_by_tier else 0,
            lines_by_tier[3].lack if 3 in lines_by_tier else 0,
        )
        names_by_tier = {line.tier: line.name for line in lines if 1 <= line.tier <= 3}
        self._append_tiered_entries(
            target_list=summary.charge_plan_entries,
            fam_key=fam_key,
            sample_route=sample_route,
            display_lacks=display_lacks,
            names_by_tier=names_by_tier,
            lack_purple_equiv=float(lack_purple_equiv),
            total_cards=total_cards,
            used_carryover=False,
            stage=stage,
            max_cards_per_run=opts.resolved_max_cards_per_run(),
        )

    def _process_single_item(
        self,
        item: MaterialItem,
        route: MaterialRoute | None,
        owned_map: dict[int, int],
        opts: PlannerOptions,
        summary: PlanCalculationSummary,
        stage: _StageContext,
        free_quota_state: list[int],
        allow_deep_for_stage: bool,
        emit_entries: bool,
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

        if not emit_entries or lack <= 0 or item.not_opened:
            return

        if route.category == 'denny':
            if not opts.include_denny:
                return
            total_cards = math.ceil(lack / DENNY_PER_CARD)
            self._append_denny_entries(
                target_list=summary.charge_plan_entries,
                route=route,
                lack_denny=lack,
                total_cards=total_cards,
                used_carryover=False,
                stage=stage,
                max_cards_per_run=opts.resolved_max_cards_per_run(),
            )
            return

        if route.category == 'expert':
            runs = math.ceil(lack / EXPERT_DROP_PER_RUN)
            self._append_expert_entry(
                target_list=summary.charge_plan_entries,
                route=route,
                material_name=line.name,
                lack=lack,
                runs=runs,
                used_carryover=False,
                stage=stage,
            )
            return

        if route.category == 'notorious':
            runs = math.ceil(lack / NOTORIOUS_DROP_PER_RUN)
            free_used = min(free_quota_state[0], runs)
            free_quota_state[0] -= free_used
            self._append_notorious_entries(
                notorious_list=summary.notorious_hunt_entries,
                charge_list=summary.charge_plan_entries,
                route=route,
                material_name=line.name,
                lack=lack,
                runs=runs,
                free_used=free_used,
                allow_deep=allow_deep_for_stage,
                stage=stage,
            )
