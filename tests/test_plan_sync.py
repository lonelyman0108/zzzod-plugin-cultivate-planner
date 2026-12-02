"""OneDragon 真实 ChargePlanConfig / NotoriousHuntConfig 同进程读写与托管 plan_id 增量同步测试。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from one_dragon.utils import os_utils
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
from zzz_od.application.notorious_hunt.notorious_hunt_config import (
    NotoriousHuntConfig,
)
from zzz_od.game_data.compendium import CompendiumService

from cultivate_planner.bridge.plan_sync import PlanSyncOptions, apply_plan_summary
from cultivate_planner.bridge.state_store import InstancePlannerState, PlannerStateStore
from cultivate_planner.core.calculator import CultivateCalculator
from cultivate_planner.core.models import (
    AvatarCalcResponse,
    CultivateTarget,
    MaterialItem,
    PlannerOptions,
    PlanWriteMode,
)


def _make_fake_ctx() -> SimpleNamespace:
    cs = CompendiumService()
    cs.reload()
    return SimpleNamespace(compendium_service=cs)


def test_managed_replace_preserves_user_manual_plans(tmp_path: Path, monkeypatch) -> None:
    """MANAGED_REPLACE 模式只替换插件托管的 plan_id，完整保留用户手动驱动盘计划，且 YAML 可正常重新加载。"""
    # 先从真实 OneDragon 仓库加载 compendium_data.yml，再将配置写盘目录隔离到 tmp_path
    ctx = _make_fake_ctx()
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))

    charge_cfg = ChargePlanConfig(instance_idx=98, group_id='one_dragon')
    hunt_cfg = NotoriousHuntConfig(instance_idx=98, group_id='one_dragon')

    # 用户原有的手动驱动盘刷本计划 & 手动周本计划
    user_disc_plan = ChargePlanItem(
        tab_name='训练',
        category_name='区域巡防',
        mission_type_name='怪兽二重奏',
        mission_name=None,
        plan_times=3,
    )
    charge_cfg.add_plan(user_disc_plan)
    user_hunt_plan = ChargePlanItem(
        tab_name='训练',
        category_name='恶名狩猎',
        mission_type_name='初生死路屠夫',
        mission_name=None,
        plan_times=1,
    )
    hunt_cfg.add_plan(user_hunt_plan)

    calc = CultivateCalculator()
    resp1 = AvatarCalcResponse(
        avatar_id=1091,
        avatar_consume=[
            MaterialItem(item_id=100233, name='掌控者认证章', count=15),
            MaterialItem(item_id=110016, name='高维数据：拟造核心', count=15),
            MaterialItem(item_id=110511, name='赝造离核', count=4),
        ],
        user_owns_materials={},
    )
    summary1 = calc.aggregate_and_plan([resp1], PlannerOptions())
    sync1 = apply_plan_summary(
        summary1,
        charge_cfg,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE, predefined_team_idx=2),
        ctx=ctx,
    )
    assert sync1.skipped_invalid == []
    assert sync1.charge_plan_written == 2  # 专业挑战室 1 条(3场) + 异常认证章 10卡(2×5卡 -> 1 条)
    assert sync1.notorious_hunt_written == 1
    assert any(p.plan_id == user_disc_plan.plan_id for p in charge_cfg.plan_list)
    assert any(p.plan_id == user_hunt_plan.plan_id for p in hunt_cfg.plan_list)

    # 第二次更新目标后重新同步：旧托管条目被清除替换，用户手动计划仍完好保留
    resp2 = AvatarCalcResponse(
        avatar_id=1091,
        avatar_consume=[MaterialItem(item_id=10, name='丁尼', count=100_000)],
        user_owns_materials={},
    )
    summary2 = calc.aggregate_and_plan([resp2], PlannerOptions())
    sync2 = apply_plan_summary(
        summary2,
        charge_cfg,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE, predefined_team_idx=2),
        existing_managed_charge_ids=sync1.new_managed_charge_plan_ids,
        existing_managed_notorious_ids=sync1.new_managed_notorious_hunt_ids,
        ctx=ctx,
    )
    assert sync2.charge_plan_removed == sync1.charge_plan_written
    assert sync2.notorious_hunt_removed == sync1.notorious_hunt_written
    assert sync2.charge_plan_written == 1  # 4 卡赏金专项
    assert sync2.notorious_hunt_written == 0

    # 从磁盘重新实例化 ChargePlanConfig / NotoriousHuntConfig，验证 YAML 格式严格可反序列化
    reloaded_charge = ChargePlanConfig(instance_idx=98, group_id='one_dragon')
    reloaded_hunt = NotoriousHuntConfig(instance_idx=98, group_id='one_dragon')
    assert len(reloaded_charge.plan_list) == 2  # 1 条托管丁尼 + 1 条用户驱动盘
    assert reloaded_charge.plan_list[0].mission_name == '赏金专项'
    assert reloaded_charge.plan_list[0].card_num == '4'
    assert reloaded_charge.plan_list[0].predefined_team_idx == 2
    assert reloaded_charge.plan_list[1].plan_id == user_disc_plan.plan_id
    assert len(reloaded_hunt.plan_list) == 1
    assert reloaded_hunt.plan_list[0].plan_id == user_hunt_plan.plan_id


def test_state_store_roundtrip(tmp_path: Path) -> None:
    store = PlannerStateStore(tmp_path / 'plugin_data')
    state = InstancePlannerState(
        server='cn',
        cookie='cookie_token_v2=test_tok; account_mid_v2=test_mid',
        role_uid='10001234',
        role_region='prod_gf_cn',
        role_nickname='法厄同',
        role_level=60,
        targets=[CultivateTarget(avatar_id=1091, avatar_name='星见雅', target_level=60)],
        managed_charge_plan_ids=['id-1', 'id-2'],
        managed_notorious_hunt_ids=['hunt-1'],
    )
    store.save(1, state)
    loaded = store.load(1)
    assert loaded.cookie == state.cookie
    assert loaded.role_uid == '10001234'
    assert len(loaded.targets) == 1 and loaded.targets[0].avatar_name == '星见雅'
    assert loaded.managed_charge_plan_ids == ['id-1', 'id-2']
    assert loaded.managed_notorious_hunt_ids == ['hunt-1']
