"""OneDragon 体力计划（ChargePlanConfig）与恶名狩猎计划（NotoriousHuntConfig）同进程同步桥接层。

设计要点：
1. 必须操作 `config.plan_list` 并调用 `config.save()`，绝不直接改 `config.data['plan_list']`；
2. 写入前统一调用 `validate_item(ctx, item)` 校验副本合法性（当提供 `ctx` 时）；
3. 支持 `MANAGED_REPLACE`（仅替换本插件记录的 `plan_id`，完整保留用户手动驱动盘/合成电池计划）、
   `APPEND` 与 `OVERWRITE_ALL` 三种写入策略。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
from zzz_od.application.notorious_hunt.notorious_hunt_config import (
    NotoriousHuntConfig,
    NotoriousHuntLevelEnum,
)

from ..core.models import (
    DungeonFarmEntry,
    PlanCalculationSummary,
    PlanWriteMode,
)


@dataclass
class PlanSyncOptions:
    """写入 OneDragon 计划时的参数设置。"""

    write_mode: PlanWriteMode = PlanWriteMode.MANAGED_REPLACE
    predefined_team_idx: int = -1
    auto_battle_config: str = '全配队通用'
    notorious_hunt_buff_num: int = 1
    notorious_hunt_level: str = NotoriousHuntLevelEnum.DEFAULT.value.value
    sync_charge_plan: bool = True
    sync_notorious_hunt: bool = True


@dataclass
class PlanSyncResult:
    """一次计划同步的执行摘要。"""

    charge_plan_written: int = 0
    charge_plan_removed: int = 0
    notorious_hunt_written: int = 0
    notorious_hunt_removed: int = 0
    new_managed_charge_plan_ids: list[str] = field(default_factory=list)
    new_managed_notorious_hunt_ids: list[str] = field(default_factory=list)
    charge_entry_plan_ids: list[str] = field(default_factory=list)
    hunt_entry_plan_ids: list[str] = field(default_factory=list)
    skipped_invalid: list[str] = field(default_factory=list)


def entry_to_charge_plan_item(
    entry: DungeonFarmEntry,
    sync_opts: PlanSyncOptions,
) -> ChargePlanItem:
    """将通用 `DungeonFarmEntry` 转换为 OneDragon `ChargePlanItem`。"""
    return ChargePlanItem(
        tab_name='训练',
        category_name=entry.category_name,
        mission_type_name=entry.mission_type_name,
        mission_name=entry.mission_name if entry.category_name == '实战模拟室' else None,
        level=sync_opts.notorious_hunt_level,
        auto_battle_config=sync_opts.auto_battle_config,
        run_times=0,
        plan_times=max(1, int(entry.plan_times)),
        card_num=entry.card_num if entry.category_name == '实战模拟室' else '默认数量',
        predefined_team_idx=int(sync_opts.predefined_team_idx),
        notorious_hunt_buff_num=int(sync_opts.notorious_hunt_buff_num),
    )


def apply_plan_summary(
    summary: PlanCalculationSummary,
    charge_config: ChargePlanConfig | None,
    notorious_config: NotoriousHuntConfig | None,
    sync_opts: PlanSyncOptions | None = None,
    existing_managed_charge_ids: list[str] | None = None,
    existing_managed_notorious_ids: list[str] | None = None,
    ctx: Any = None,
) -> PlanSyncResult:
    """将核算结果写入 `ChargePlanConfig` 与 `NotoriousHuntConfig` 并立即落盘。"""
    opts = sync_opts or PlanSyncOptions()
    result = PlanSyncResult()
    managed_charge_set = set(existing_managed_charge_ids or [])
    managed_notorious_set = set(existing_managed_notorious_ids or [])

    # 1. 写入体力计划（ChargePlanConfig）
    if opts.sync_charge_plan and charge_config is not None:
        valid_items: list[ChargePlanItem] = []
        charge_entry_ids: list[str] = []
        for entry in summary.charge_plan_entries:
            item = entry_to_charge_plan_item(entry, opts)
            if ctx is not None and getattr(ctx, 'compendium_service', None) is not None:
                err = ChargePlanConfig.validate_item(ctx, item)
                if err:
                    result.skipped_invalid.append(
                        f'体力计划[{entry.category_name}/{entry.mission_type_name}/{entry.mission_name}]: {err}'
                    )
                    charge_entry_ids.append('')
                    continue
            valid_items.append(item)
            charge_entry_ids.append(str(item.plan_id or ''))

        if opts.write_mode == PlanWriteMode.OVERWRITE_ALL:
            result.charge_plan_removed = len(charge_config.plan_list)
            charge_config.plan_list = list(valid_items)
        elif opts.write_mode == PlanWriteMode.MANAGED_REPLACE:
            kept: list[ChargePlanItem] = []
            for old in charge_config.plan_list:
                if old.plan_id and old.plan_id in managed_charge_set:
                    result.charge_plan_removed += 1
                else:
                    kept.append(old)
            # 插件生成的计划放在前面优先执行，保留的用户手动计划保持原有相对顺序在后
            charge_config.plan_list = [*valid_items, *kept]
        else:  # APPEND
            charge_config.plan_list.extend(valid_items)

        charge_config.save()
        result.charge_plan_written = len(valid_items)
        result.charge_entry_plan_ids = charge_entry_ids
        if opts.write_mode == PlanWriteMode.APPEND:
            result.new_managed_charge_plan_ids = [
                *(existing_managed_charge_ids or []),
                *[it.plan_id for it in valid_items if it.plan_id],
            ]
        else:
            result.new_managed_charge_plan_ids = [it.plan_id for it in valid_items if it.plan_id]
    else:
        result.new_managed_charge_plan_ids = list(existing_managed_charge_ids or [])
        result.charge_entry_plan_ids = [''] * len(summary.charge_plan_entries)

    # 2. 写入恶名狩猎计划（NotoriousHuntConfig）
    if opts.sync_notorious_hunt and notorious_config is not None:
        valid_hunt_items: list[ChargePlanItem] = []
        hunt_entry_ids: list[str] = []
        for entry in summary.notorious_hunt_entries:
            item = entry_to_charge_plan_item(entry, opts)
            if ctx is not None and getattr(ctx, 'compendium_service', None) is not None:
                err = NotoriousHuntConfig.validate_item(ctx, item)
                if err:
                    result.skipped_invalid.append(
                        f'恶名狩猎[{entry.mission_type_name}]: {err}'
                    )
                    hunt_entry_ids.append('')
                    continue
            valid_hunt_items.append(item)
            hunt_entry_ids.append(str(item.plan_id or ''))

        if opts.write_mode == PlanWriteMode.OVERWRITE_ALL:
            result.notorious_hunt_removed = len(notorious_config.plan_list)
            notorious_config.plan_list = list(valid_hunt_items)
        elif opts.write_mode == PlanWriteMode.MANAGED_REPLACE:
            kept_hunt: list[ChargePlanItem] = []
            for old in notorious_config.plan_list:
                if old.plan_id and old.plan_id in managed_notorious_set:
                    result.notorious_hunt_removed += 1
                else:
                    kept_hunt.append(old)
            notorious_config.plan_list = [*valid_hunt_items, *kept_hunt]
        else:  # APPEND
            notorious_config.plan_list.extend(valid_hunt_items)

        notorious_config.save()
        result.notorious_hunt_written = len(valid_hunt_items)
        result.hunt_entry_plan_ids = hunt_entry_ids
        if opts.write_mode == PlanWriteMode.APPEND:
            result.new_managed_notorious_hunt_ids = [
                *(existing_managed_notorious_ids or []),
                *[it.plan_id for it in valid_hunt_items if it.plan_id],
            ]
        else:
            result.new_managed_notorious_hunt_ids = [
                it.plan_id for it in valid_hunt_items if it.plan_id
            ]
    else:
        result.new_managed_notorious_hunt_ids = list(existing_managed_notorious_ids or [])
        result.hunt_entry_plan_ids = [''] * len(summary.notorious_hunt_entries)

    return result
