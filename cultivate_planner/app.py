"""养成材料规划离线同步应用（基于本地已导入快照重算并刷新一条龙计划，无需联网或打开游戏）。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from zzz_od.application.zzz_application import ZApplication

from . import const
from .bridge.plan_progress import compute_plan_fingerprint
from .bridge.plan_sync import PlanSyncOptions, apply_plan_summary
from .bridge.state_store import PlannerStateStore
from .config import CultivatePlannerConfig
from .core.game_catalog import GameCatalog
from .core.material_map import MaterialDungeonRegistry
from .core.models import PlanWriteMode
from .core.snapshot import plan_from_snapshot

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class CultivatePlannerApp(ZApplication):
    """不依赖游戏窗口与网络的本地应用：按已导入快照与目标清单重新生成并写入一条龙计划。"""

    def __init__(self, ctx: ZContext, instance_idx: int | None = None, group_id: str = DEFAULT_GROUP_ID):
        ZApplication.__init__(
            self,
            ctx=ctx,
            app_id=const.APP_ID,
            op_name=const.APP_NAME,
            need_check_game_win=False,
        )
        self._instance_idx = instance_idx if instance_idx is not None else ctx.current_instance_idx
        self._group_id = group_id

    @operation_node(name='按本地快照重算并更新一条龙计划', is_start_node=True)
    def sync_and_update_plans(self) -> OperationRoundResult:
        getter = getattr(self.ctx, 'get_plugin_data_dir', None)
        if callable(getter):
            data_dir = Path(getter(const.APP_ID))
        else:
            from one_dragon.utils import os_utils

            data_dir = Path(os_utils.get_path_under_work_dir('plugin_data', const.APP_ID))
        store = PlannerStateStore(data_dir)
        snapshot = store.load_snapshot(self._instance_idx)
        if snapshot is None:
            return self.round_fail('尚未导入养成快照 JSON，请先在插件设置页粘贴或导入快照')
        snapshot = GameCatalog.load_builtin().enrich_snapshot(snapshot)

        state = store.load(self._instance_idx)
        enabled_targets = state.ordered_enabled_targets()
        if not enabled_targets:
            return self.round_fail('尚未勾选启用的培养目标，请先在插件设置页勾选至少一位代理人')

        cfg: CultivatePlannerConfig = self.ctx.run_context.get_config(
            app_id=const.APP_ID,
            instance_idx=self._instance_idx,
            group_id=self._group_id,
        )
        registry = MaterialDungeonRegistry(custom_override_file=store.custom_material_map_file)
        summary = plan_from_snapshot(
            snapshot=snapshot,
            targets=enabled_targets,
            options=cfg.to_planner_options(),
            strip_mindscape_bonus=state.strip_mindscape_bonus,
            registry=registry,
        )

        if cfg.auto_write_on_run:
            charge_cfg = self.ctx.run_context.get_config(
                app_id='charge_plan',
                instance_idx=self._instance_idx,
                group_id=DEFAULT_GROUP_ID,
            )
            hunt_cfg = self.ctx.run_context.get_config(
                app_id='notorious_hunt',
                instance_idx=self._instance_idx,
                group_id=DEFAULT_GROUP_ID,
            )
            write_mode = (
                PlanWriteMode(cfg.write_mode)
                if cfg.write_mode in (m.value for m in PlanWriteMode)
                else PlanWriteMode.MANAGED_REPLACE
            )
            sync_opts = PlanSyncOptions(
                write_mode=write_mode,
                predefined_team_idx=cfg.predefined_team_idx,
                auto_battle_config=cfg.auto_battle_config,
                notorious_hunt_buff_num=cfg.notorious_hunt_buff_num,
            )
            res = apply_plan_summary(
                summary=summary,
                charge_config=charge_cfg,
                notorious_config=hunt_cfg,
                sync_opts=sync_opts,
                existing_managed_charge_ids=state.managed_charge_plan_ids,
                existing_managed_notorious_ids=state.managed_notorious_hunt_ids,
                ctx=self.ctx,
            )
            state.managed_charge_plan_ids = res.new_managed_charge_plan_ids
            state.managed_notorious_hunt_ids = res.new_managed_notorious_hunt_ids
            state.written_charge_plan_ids = res.charge_entry_plan_ids
            state.written_notorious_hunt_ids = res.hunt_entry_plan_ids
            state.last_written_snapshot_at = snapshot.exported_at
            state.last_written_plan_hash = compute_plan_fingerprint(summary)
            store.save(self._instance_idx, state)
            return self.round_success(
                status=(
                    f'已写入计划：体力计划 {res.charge_plan_written} 条，'
                    f'恶名狩猎 {res.notorious_hunt_written} 条，预计消耗电量 {summary.total_stamina}'
                )
            )

        return self.round_success(status=f'离线核算完成，预计消耗电量 {summary.total_stamina}')
