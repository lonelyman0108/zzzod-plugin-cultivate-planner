"""从 OneDragon 实时计划配置读取本插件托管条目的执行进度。

数据来源为同进程 `ChargePlanConfig` / `NotoriousHuntConfig` 的 `plan_list`：
- 优先按最近一次写入记录的 1:1 `plan_id` 映射精确查表，彻底避免改次数、改卡数、重排、
  顺位共享副本及 `APPEND` 追加批次带来的错配；
- 仅在升级老状态缺少 1:1 映射时回退多趟签名匹配（先全量精确，再保卡数放宽次数，最后放宽卡数）；
- 统计总进度与分段进度时自动处理深度追猎双队列重叠场次，并区分未收录跳过项与已从一条龙移除项。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from ..core.models import COMBAT_SIM_STAMINA_PER_CARD


@dataclass
class EntryProgress:
    """单条核算条目对应的 OneDragon 执行进度。"""

    executed_runs: int = 0
    planned_runs: int = 0
    matched: bool = False
    plan_id: str = ''
    skipped: bool = False
    stamina_per_run: int = 0
    live_stamina_per_run: int = 0
    raw_run_times: int = 0
    category_name: str = ''
    mission_type_name: str = ''
    stage_key: str = ''

    @property
    def remaining_runs(self) -> int:
        return max(0, self.planned_runs - self.executed_runs)

    @property
    def completed(self) -> bool:
        return self.matched and self.planned_runs > 0 and self.executed_runs >= self.planned_runs


def _normalize_category(entry: Any) -> str:
    return str(getattr(entry, 'category_name', '') or '')


def _signature(entry: Any, *, mode: str = 'exact') -> tuple[str, str, str, str, int]:
    """生成用于兜底匹配的副本签名。

    mode:
      - `exact`: 完整匹配分类、副本类型、关卡名、卡数、计划次数；
      - `keep_card`: 忽略计划次数，保留实战模拟室卡数；
      - `relaxed`: 同时忽略计划次数与卡数。
    """
    category = _normalize_category(entry)
    mission_type = str(getattr(entry, 'mission_type_name', '') or '')
    mission_name = str(getattr(entry, 'mission_name', '') or '') if category == '实战模拟室' else ''
    if mode == 'relaxed':
        return (category, mission_type, mission_name, '', 0)
    card_num = str(getattr(entry, 'card_num', '') or '') if category == '实战模拟室' else ''
    if mode == 'keep_card':
        return (category, mission_type, mission_name, card_num, 0)
    plan_times = int(getattr(entry, 'plan_times', 0) or 0)
    return (category, mission_type, mission_name, card_num, plan_times)


def _resolve_live_stamina_per_run(entry: Any, live_item: Any | None) -> int:
    planned_stamina = max(0, int(getattr(entry, 'stamina_per_run', 0) or 0))
    if live_item is None:
        return planned_stamina
    if _normalize_category(entry) == '实战模拟室':
        raw_card = str(getattr(live_item, 'card_num', '') or '').strip()
        if raw_card.isdigit():
            cards = int(raw_card)
            if 1 <= cards <= 5:
                return cards * COMBAT_SIM_STAMINA_PER_CARD
    return planned_stamina


def _make_entry_progress(
    entry: Any,
    live_item: Any | None,
    *,
    matched: bool,
    plan_id: str = '',
    skipped: bool = False,
) -> EntryProgress:
    planned = max(0, int(getattr(entry, 'plan_times', 0) or 0))
    run_times = max(0, int(getattr(live_item, 'run_times', 0) or 0)) if (matched and live_item is not None) else 0
    executed = min(run_times, planned) if (matched and planned > 0) else 0
    stamina_per_run = max(0, int(getattr(entry, 'stamina_per_run', 0) or 0))
    return EntryProgress(
        executed_runs=executed,
        planned_runs=planned,
        matched=matched,
        plan_id=plan_id,
        skipped=skipped,
        stamina_per_run=stamina_per_run,
        live_stamina_per_run=_resolve_live_stamina_per_run(entry, live_item if matched else None),
        raw_run_times=run_times,
        category_name=_normalize_category(entry),
        mission_type_name=str(getattr(entry, 'mission_type_name', '') or ''),
        stage_key=str(getattr(entry, 'stage_key', '') or ''),
    )


def _match_entries_by_written_ids(
    entries: list[Any],
    live_items: list[Any],
    written_ids: list[str],
) -> list[EntryProgress]:
    live_by_id: dict[str, Any] = {}
    for item in live_items:
        pid = str(getattr(item, 'plan_id', '') or '')
        if pid and pid not in live_by_id:
            live_by_id[pid] = item

    result: list[EntryProgress] = []
    for entry, pid in zip(entries, written_ids):
        pid_str = str(pid or '')
        if not pid_str:
            result.append(_make_entry_progress(entry, None, matched=False, plan_id='', skipped=True))
            continue
        live_item = live_by_id.get(pid_str)
        # 宿主原地修改某条目的副本分类/关卡时保留原 plan_id，需核验目标副本未改配
        if live_item is None or _signature(live_item, mode='relaxed') != _signature(entry, mode='relaxed'):
            result.append(_make_entry_progress(entry, None, matched=False, plan_id=pid_str, skipped=False))
            continue
        result.append(_make_entry_progress(entry, live_item, matched=True, plan_id=pid_str, skipped=False))
    return result


def _match_entries_by_signature(
    entries: list[Any],
    live_items: list[Any],
    managed_ids: list[str] | None,
) -> list[EntryProgress]:
    """多趟签名兜底匹配（仅在缺少 1:1 写入映射的老状态下启用）。"""
    managed = {str(pid) for pid in (managed_ids or []) if pid}
    candidates = (
        [item for item in live_items if str(getattr(item, 'plan_id', '') or '') in managed]
        if managed
        else []
    )
    used = [False] * len(candidates)
    matched_items: list[Any | None] = [None] * len(entries)

    for mode in ('exact', 'keep_card', 'relaxed'):
        for entry_idx, entry in enumerate(entries):
            if matched_items[entry_idx] is not None:
                continue
            target = _signature(entry, mode=mode)
            for cand_idx, item in enumerate(candidates):
                if used[cand_idx]:
                    continue
                if _signature(item, mode=mode) == target:
                    used[cand_idx] = True
                    matched_items[entry_idx] = item
                    break

    result: list[EntryProgress] = []
    for entry, item in zip(entries, matched_items):
        if item is None:
            result.append(_make_entry_progress(entry, None, matched=False))
        else:
            pid = str(getattr(item, 'plan_id', '') or '')
            result.append(_make_entry_progress(entry, item, matched=True, plan_id=pid))
    return result


def _match_entries(
    entries: list[Any],
    live_items: list[Any],
    managed_ids: list[str] | None,
    written_ids: list[str] | None = None,
) -> list[EntryProgress]:
    if written_ids is not None and len(entries) > 0:
        if len(written_ids) != len(entries):
            # 映射与当前条目数量不一致（方案已变更或映射损坏）：归属不明，全部按未匹配处理，
            # 不回退签名猜配，避免同签名跨阶段条目或同名手动计划被误计入进度
            return [_make_entry_progress(entry, None, matched=False) for entry in entries]
        return _match_entries_by_written_ids(entries, live_items, written_ids)
    return _match_entries_by_signature(entries, live_items, managed_ids)


def _aggregate_run_counts(
    charge_items: list[EntryProgress],
    hunt_items: list[EntryProgress],
    *,
    matched_only: bool = False,
) -> tuple[int, int]:
    """汇总 `(已执行场次, 计划场次)`，自动合并同阶段同首领的「恶名狩猎」与「深度追猎」重叠场次。"""
    deep_by_key: dict[tuple[str, str], list[EntryProgress]] = {}
    hunt_by_key: dict[tuple[str, str], list[EntryProgress]] = {}
    regular_charge: list[EntryProgress] = []

    for prog in charge_items:
        if matched_only and not prog.matched:
            continue
        if prog.category_name == '恶名狩猎':
            key = (prog.stage_key, prog.mission_type_name)
            deep_by_key.setdefault(key, []).append(prog)
        else:
            regular_charge.append(prog)

    for prog in hunt_items:
        if matched_only and not prog.matched:
            continue
        key = (prog.stage_key, prog.mission_type_name)
        hunt_by_key.setdefault(key, []).append(prog)

    executed = sum(p.executed_runs for p in regular_charge)
    planned = sum(p.planned_runs for p in regular_charge)

    all_boss_keys = set(deep_by_key.keys()) | set(hunt_by_key.keys())
    for key in all_boss_keys:
        deep_list = deep_by_key.get(key, [])
        hunt_list = hunt_by_key.get(key, [])
        deep_planned = sum(p.planned_runs for p in deep_list)
        deep_exec = sum(p.executed_runs for p in deep_list)
        hunt_planned = sum(p.planned_runs for p in hunt_list)
        hunt_exec = sum(p.executed_runs for p in hunt_list)
        # 同一首领的恶名狩猎条目已涵盖全部材料缺口，深度追猎为其付费加速子集
        combined_planned = max(hunt_planned, deep_planned)
        combined_exec = min(combined_planned, hunt_exec + deep_exec) if combined_planned > 0 else 0
        planned += combined_planned
        executed += combined_exec

    return executed, planned


@dataclass
class PlanProgressReport:
    """当前核算结果对应的完整执行进度报告（与 summary 条目下标一一对应）。"""

    charge: list[EntryProgress] = field(default_factory=list)
    hunt: list[EntryProgress] = field(default_factory=list)
    total_stamina: int = 0
    executed_stamina: int = 0
    tracked_stamina: int = 0
    computed_remaining_stamina: int | None = None

    def _run_counts(self) -> tuple[int, int]:
        return _aggregate_run_counts(self.charge, self.hunt, matched_only=self.is_tracked)

    @property
    def total_runs(self) -> int:
        _, planned = self._run_counts()
        return planned

    @property
    def executed_runs(self) -> int:
        executed, _ = self._run_counts()
        return executed

    @property
    def remaining_runs(self) -> int:
        executed, planned = self._run_counts()
        return max(0, planned - executed)

    @property
    def effective_total_stamina(self) -> int:
        return self.tracked_stamina if self.is_tracked else self.total_stamina

    @property
    def remaining_stamina(self) -> int:
        if self.is_tracked and self.computed_remaining_stamina is not None:
            return max(0, self.computed_remaining_stamina)
        return max(0, self.effective_total_stamina - self.executed_stamina)

    @property
    def tracked_entries(self) -> int:
        return sum(1 for p in (*self.charge, *self.hunt) if p.matched)

    @property
    def skipped_entries(self) -> int:
        return sum(1 for p in (*self.charge, *self.hunt) if p.skipped)

    @property
    def missing_entries(self) -> int:
        if self.is_tracked:
            return sum(1 for p in (*self.charge, *self.hunt) if (not p.matched and not p.skipped))
        # 即使全部已写条目都被删除或改配，只要仍保留写入时的 plan_id 即视为已移除
        return sum(
            1
            for p in (*self.charge, *self.hunt)
            if (not p.matched and not p.skipped and bool(p.plan_id))
        )

    @property
    def all_skipped(self) -> bool:
        return self.total_entries > 0 and self.skipped_entries == self.total_entries

    @property
    def total_entries(self) -> int:
        return len(self.charge) + len(self.hunt)

    @property
    def is_tracked(self) -> bool:
        return self.tracked_entries > 0

    @property
    def ratio(self) -> float:
        executed, total = self._run_counts()
        if total <= 0:
            return 0.0
        return min(1.0, max(0.0, executed / total))

    def entry_progress(self, target_plan: str, index: int) -> EntryProgress:
        items = self.charge if target_plan == 'charge_plan' else self.hunt
        if 0 <= index < len(items):
            return items[index]
        return EntryProgress()

    def sum_refs(self, refs: list[tuple[str, int]], *, dedup_deep_pursuit: bool = False) -> tuple[int, int, bool]:
        """汇总一组 `(target_plan, index)` 条目的 `(已执行场次, 计划场次, 是否已写入)`。"""
        progs: list[tuple[str, EntryProgress]] = []
        for target_plan, index in refs:
            progs.append((target_plan, self.entry_progress(target_plan, index)))
        tracked = any(p.matched for _, p in progs)
        if not dedup_deep_pursuit:
            executed = sum(p.executed_runs for _, p in progs if (p.matched or not tracked))
            planned = sum(p.planned_runs for _, p in progs if (p.matched or not tracked))
            return executed, planned, tracked
        c_list = [p for tp, p in progs if tp == 'charge_plan']
        h_list = [p for tp, p in progs if tp != 'charge_plan']
        executed, planned = _aggregate_run_counts(c_list, h_list, matched_only=tracked)
        return executed, planned, tracked

    def resolve_row_progress(
        self,
        refs: list[tuple[str, int]],
        *,
        target_plan: str,
        category_name: str = '',
        mission_type_name: str = '',
        stage_key: str = '',
    ) -> tuple[int, int, bool, str]:
        """解析表格聚合行的展示进度 `(已执行, 计划, 是否已追踪, 自定义 tooltip)`。

        对同一首领同阶段的「恶名狩猎」与「深度追猎」双队列自动联动折算，确保明细行与总览条口径一致：
        - 恶名狩猎行计入同首领深度追猎已完成场次（`min(总需, 免费已刷 + 追猎已刷)`）；
        - 深度追猎行在免费恶名狩猎超额覆盖部分/全部追猎场次时同步折算剩余需求。
        """
        executed, planned, tracked = self.sum_refs(refs)
        if not tracked or planned <= 0:
            return executed, planned, tracked, ''

        if target_plan == 'notorious_hunt':
            deep_matched = [
                p
                for p in self.charge
                if p.matched
                and p.category_name == '恶名狩猎'
                and p.stage_key == stage_key
                and p.mission_type_name == mission_type_name
            ]
            deep_exec = sum(p.executed_runs for p in deep_matched)
            if deep_exec > 0:
                eff_exec = min(planned, executed + deep_exec)
                if eff_exec >= planned:
                    tip = f'已完成全部 {planned} 场（恶名狩猎 {executed} 场 + 深度追猎 {deep_exec} 场）'
                else:
                    tip = (
                        f'已执行 {eff_exec}/{planned} 场（恶名狩猎 {executed} 场 + 深度追猎 {deep_exec} 场），'
                        f'剩余 {planned - eff_exec} 场'
                    )
                return eff_exec, planned, True, tip
            return executed, planned, True, ''

        if target_plan == 'charge_plan' and category_name == '恶名狩猎':
            hunt_matched = [
                p
                for p in self.hunt
                if p.matched and p.stage_key == stage_key and p.mission_type_name == mission_type_name
            ]
            if hunt_matched:
                hunt_planned = sum(p.planned_runs for p in hunt_matched)
                hunt_exec = sum(p.executed_runs for p in hunt_matched)
                free_quota = max(0, hunt_planned - planned)
                surplus_free = max(0, hunt_exec - free_quota)
                if surplus_free > 0:
                    eff_exec = min(planned, executed + surplus_free)
                    if eff_exec >= planned:
                        tip = (
                            f'恶名狩猎已免费完成 {hunt_exec}/{hunt_planned} 场，'
                            f'无需继续消耗深度追猎体力（深度追猎实际 {executed}/{planned} 场）'
                        )
                    else:
                        tip = (
                            f'深度追猎实际 {executed}/{planned} 场'
                            f'（免费恶名狩猎额外覆盖 {surplus_free} 场，剩余需追猎 {planned - eff_exec} 场）'
                        )
                    return eff_exec, planned, True, tip
        return executed, planned, True, ''

    def refs_all_skipped(self, refs: list[tuple[str, int]]) -> bool:
        progs = [self.entry_progress(tp, idx) for tp, idx in refs]
        return bool(progs) and all(p.skipped for p in progs)

    def signature(self) -> tuple[Any, ...]:
        """用于判断刷新时进度是否发生变化的轻量签名。"""
        entries_sig = tuple(
            (p.matched, p.skipped, p.executed_runs, p.raw_run_times, p.planned_runs, p.live_stamina_per_run)
            for p in (*self.charge, *self.hunt)
        )
        return (entries_sig, self.remaining_stamina)


def compute_plan_fingerprint(summary: Any) -> str:
    """计算当前核算结果的稳定指纹，用于判断页面展示的方案是否已写入一条龙。"""

    def _entry_row(entry: Any) -> list[Any]:
        return [
            str(getattr(entry, 'target_plan', '') or ''),
            str(getattr(entry, 'category_name', '') or ''),
            str(getattr(entry, 'mission_type_name', '') or ''),
            str(getattr(entry, 'mission_name', '') or ''),
            str(getattr(entry, 'card_num', '') or ''),
            int(getattr(entry, 'plan_times', 0) or 0),
            int(getattr(entry, 'stamina_per_run', 0) or 0),
            str(getattr(entry, 'stage_key', '') or ''),
        ]

    payload = {
        'charge': [_entry_row(e) for e in (getattr(summary, 'charge_plan_entries', []) or [])],
        'hunt': [_entry_row(e) for e in (getattr(summary, 'notorious_hunt_entries', []) or [])],
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()


def build_plan_progress(
    summary: Any,
    charge_config: Any = None,
    hunt_config: Any = None,
    managed_charge_ids: list[str] | None = None,
    managed_hunt_ids: list[str] | None = None,
    written_charge_ids: list[str] | None = None,
    written_hunt_ids: list[str] | None = None,
) -> PlanProgressReport:
    """根据核算汇总与 OneDragon 实时计划配置构建执行进度报告。"""
    charge_entries = list(getattr(summary, 'charge_plan_entries', []) or [])
    hunt_entries = list(getattr(summary, 'notorious_hunt_entries', []) or [])
    charge_live = list(getattr(charge_config, 'plan_list', []) or [])
    hunt_live = list(getattr(hunt_config, 'plan_list', []) or [])

    charge = _match_entries(charge_entries, charge_live, managed_charge_ids, written_charge_ids)
    hunt = _match_entries(hunt_entries, hunt_live, managed_hunt_ids, written_hunt_ids)

    total_stamina = max(0, int(getattr(summary, 'total_stamina', 0) or 0))
    tracked_stamina = 0
    executed_stamina = 0
    regular_remaining_stamina = 0
    deep_remaining_by_boss: dict[tuple[str, str], list[tuple[EntryProgress, int, int]]] = {}

    for entry, prog in zip(charge_entries, charge):
        entry_total = max(
            0,
            int(getattr(entry, 'total_stamina', 0) or 0)
            or (prog.planned_runs * prog.stamina_per_run),
        )
        if prog.matched:
            tracked_stamina += entry_total
            per_run = prog.live_stamina_per_run or prog.stamina_per_run
            # 降卡增次（如 4 卡×3 改 2 卡×6 并刷满 6/6）按未截断 raw_run_times 计算已耗电量，上限不超过原计划电量
            entry_exec_stamina = min(entry_total, prog.raw_run_times * per_run)
            executed_stamina += entry_exec_stamina
            entry_rem_stamina = max(0, entry_total - entry_exec_stamina)
            if prog.category_name == '恶名狩猎':
                key = (prog.stage_key, prog.mission_type_name)
                deep_remaining_by_boss.setdefault(key, []).append((prog, entry_rem_stamina, per_run))
            else:
                regular_remaining_stamina += entry_rem_stamina

    # 若免费恶名狩猎已跨周覆盖部分或全部首领缺口，同步扣减同首领深度追猎的剩余电量
    hunt_by_boss: dict[tuple[str, str], list[EntryProgress]] = {}
    for prog in hunt:
        if prog.matched:
            key = (prog.stage_key, prog.mission_type_name)
            hunt_by_boss.setdefault(key, []).append(prog)

    deep_remaining_stamina = 0
    for key, items in deep_remaining_by_boss.items():
        raw_rem = sum(rem for _, rem, _ in items)
        deep_progs = [p for p, _, _ in items]
        hunt_progs = hunt_by_boss.get(key, [])
        deep_planned = sum(p.planned_runs for p in deep_progs)
        deep_exec = sum(p.executed_runs for p in deep_progs)
        hunt_planned = sum(p.planned_runs for p in hunt_progs)
        hunt_exec = sum(p.executed_runs for p in hunt_progs)
        combined_planned = max(hunt_planned, deep_planned)
        combined_exec = min(combined_planned, hunt_exec + deep_exec) if combined_planned > 0 else 0
        combined_rem_runs = max(0, combined_planned - combined_exec)
        unit_cost = next((cost for _, _, cost in items if cost > 0), 60)
        deep_remaining_stamina += min(raw_rem, combined_rem_runs * unit_cost)

    cap_stamina = tracked_stamina if tracked_stamina > 0 else total_stamina
    executed_stamina = min(executed_stamina, cap_stamina)
    computed_remaining_stamina = regular_remaining_stamina + deep_remaining_stamina

    return PlanProgressReport(
        charge=charge,
        hunt=hunt,
        total_stamina=total_stamina,
        executed_stamina=executed_stamina,
        tracked_stamina=tracked_stamina,
        computed_remaining_stamina=computed_remaining_stamina,
    )
