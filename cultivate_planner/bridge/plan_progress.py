"""从 OneDragon 实时计划配置读取本插件托管条目的执行进度。

数据来源为同进程 `ChargePlanConfig` / `NotoriousHuntConfig` 的 `plan_list`：
- 仅统计 `plan_id` 属于本插件托管列表的条目，手动添加的计划不纳入进度；
- 按副本字段（优先完整签名，其次兼容手动修改次数的宽松签名）将核算条目与托管条目一一对应；
- 每条进度取 `run_times / plan_times`，用于刷本计划页顶部总进度、行内进度与分组头进度。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class EntryProgress:
    """单条核算条目对应的 OneDragon 执行进度。"""

    executed_runs: int = 0
    planned_runs: int = 0
    matched: bool = False
    plan_id: str = ''

    @property
    def remaining_runs(self) -> int:
        return max(0, self.planned_runs - self.executed_runs)

    @property
    def completed(self) -> bool:
        return self.matched and self.planned_runs > 0 and self.executed_runs >= self.planned_runs


def _normalize_category(entry: Any) -> str:
    return str(getattr(entry, 'category_name', '') or '')


def _signature(entry: Any, *, relaxed: bool = False) -> tuple[str, str, str, str, int]:
    """生成用于匹配的副本签名；非实战模拟室忽略卡数与关卡名差异。"""
    category = _normalize_category(entry)
    mission_type = str(getattr(entry, 'mission_type_name', '') or '')
    mission_name = str(getattr(entry, 'mission_name', '') or '') if category == '实战模拟室' else ''
    if relaxed:
        return (category, mission_type, mission_name, '', 0)
    card_num = str(getattr(entry, 'card_num', '') or '') if category == '实战模拟室' else ''
    plan_times = int(getattr(entry, 'plan_times', 0) or 0)
    return (category, mission_type, mission_name, card_num, plan_times)


def _match_entries(
    entries: list[Any],
    live_items: list[Any],
    managed_ids: list[str] | None,
) -> list[EntryProgress]:
    managed = {str(pid) for pid in (managed_ids or []) if pid}
    candidates = (
        [item for item in live_items if str(getattr(item, 'plan_id', '') or '') in managed]
        if managed
        else []
    )
    used = [False] * len(candidates)
    result: list[EntryProgress] = []

    for entry in entries:
        planned = max(0, int(getattr(entry, 'plan_times', 0) or 0))
        matched_idx = -1
        for relaxed in (False, True):
            target = _signature(entry, relaxed=relaxed)
            for idx, item in enumerate(candidates):
                if used[idx]:
                    continue
                if _signature(item, relaxed=relaxed) == target:
                    matched_idx = idx
                    break
            if matched_idx >= 0:
                break

        if matched_idx < 0:
            result.append(EntryProgress(executed_runs=0, planned_runs=planned, matched=False))
            continue

        used[matched_idx] = True
        item = candidates[matched_idx]
        run_times = max(0, int(getattr(item, 'run_times', 0) or 0))
        result.append(
            EntryProgress(
                executed_runs=min(run_times, planned) if planned > 0 else 0,
                planned_runs=planned,
                matched=True,
                plan_id=str(getattr(item, 'plan_id', '') or ''),
            )
        )
    return result


@dataclass
class PlanProgressReport:
    """当前核算结果对应的完整执行进度报告（与 summary 条目下标一一对应）。"""

    charge: list[EntryProgress] = field(default_factory=list)
    hunt: list[EntryProgress] = field(default_factory=list)
    total_stamina: int = 0
    executed_stamina: int = 0

    @property
    def total_runs(self) -> int:
        return sum(p.planned_runs for p in (*self.charge, *self.hunt))

    @property
    def executed_runs(self) -> int:
        return sum(p.executed_runs for p in (*self.charge, *self.hunt))

    @property
    def remaining_runs(self) -> int:
        return max(0, self.total_runs - self.executed_runs)

    @property
    def remaining_stamina(self) -> int:
        return max(0, self.total_stamina - self.executed_stamina)

    @property
    def tracked_entries(self) -> int:
        return sum(1 for p in (*self.charge, *self.hunt) if p.matched)

    @property
    def total_entries(self) -> int:
        return len(self.charge) + len(self.hunt)

    @property
    def is_tracked(self) -> bool:
        return self.tracked_entries > 0

    @property
    def ratio(self) -> float:
        total = self.total_runs
        if total <= 0:
            return 0.0
        return min(1.0, max(0.0, self.executed_runs / total))

    def entry_progress(self, target_plan: str, index: int) -> EntryProgress:
        items = self.charge if target_plan == 'charge_plan' else self.hunt
        if 0 <= index < len(items):
            return items[index]
        return EntryProgress()

    def sum_refs(self, refs: list[tuple[str, int]]) -> tuple[int, int, bool]:
        """汇总一组 `(target_plan, index)` 条目的 `(已执行场次, 计划场次, 是否已写入)`。"""
        executed = 0
        planned = 0
        tracked = False
        for target_plan, index in refs:
            prog = self.entry_progress(target_plan, index)
            executed += prog.executed_runs
            planned += prog.planned_runs
            tracked = tracked or prog.matched
        return executed, planned, tracked

    def signature(self) -> tuple[tuple[bool, int, int], ...]:
        """用于判断轮询时进度是否发生变化的轻量签名。"""
        return tuple((p.matched, p.executed_runs, p.planned_runs) for p in (*self.charge, *self.hunt))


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
) -> PlanProgressReport:
    """根据核算汇总与 OneDragon 实时计划配置构建执行进度报告。"""
    charge_entries = list(getattr(summary, 'charge_plan_entries', []) or [])
    hunt_entries = list(getattr(summary, 'notorious_hunt_entries', []) or [])
    charge_live = list(getattr(charge_config, 'plan_list', []) or [])
    hunt_live = list(getattr(hunt_config, 'plan_list', []) or [])

    charge = _match_entries(charge_entries, charge_live, managed_charge_ids)
    hunt = _match_entries(hunt_entries, hunt_live, managed_hunt_ids)

    total_stamina = max(0, int(getattr(summary, 'total_stamina', 0) or 0))
    executed_stamina = 0
    for entry, prog in zip(charge_entries, charge):
        stamina_per_run = max(0, int(getattr(entry, 'stamina_per_run', 0) or 0))
        executed_stamina += min(prog.executed_runs, prog.planned_runs) * stamina_per_run
    executed_stamina = min(executed_stamina, total_stamina)

    return PlanProgressReport(
        charge=charge,
        hunt=hunt,
        total_stamina=total_stamina,
        executed_stamina=executed_stamina,
    )
