"""OneDragon 真实 ChargePlanConfig / NotoriousHuntConfig 同进程读写与托管 plan_id 增量同步测试。"""

from __future__ import annotations

import json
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
from cultivate_planner.config import CultivatePlannerConfig
from cultivate_planner.core.calculator import CultivateCalculator
from cultivate_planner.core.models import (
    AvatarCalcResponse,
    CardSplitStrategy,
    CommonResourcePriority,
    CultivateTarget,
    DeepPursuitScope,
    MaterialItem,
    PlannerOptions,
    PlanScheduleMode,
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
    assert sync1.charge_plan_written == 3  # 专业挑战室 1 条(3场) + 异常认证章 10卡(默认 240 自动拆为 2×4卡 + 1×2卡 -> 2 条)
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


def test_state_store_priority_order_and_legacy_compat(tmp_path: Path) -> None:
    """校验顺位持久化、取消勾选保留顺位、重置顺位与旧版状态文件向后兼容。"""
    store = PlannerStateStore(tmp_path / 'plugin_data')
    t1 = CultivateTarget(avatar_id=101, avatar_name='代理人A', enabled=True)
    t2 = CultivateTarget(avatar_id=102, avatar_name='代理人B', enabled=True)
    t3 = CultivateTarget(avatar_id=103, avatar_name='代理人C', enabled=True)
    state = InstancePlannerState(
        targets=[t1, t2, t3],
        priority_avatar_ids=[103, 101],
        written_charge_plan_ids=['c1', '', 'c2'],
        written_notorious_hunt_ids=['h1'],
        last_written_snapshot_at='2026-12-03T09:30:00Z',
        last_written_plan_hash='abc123',
    )
    assert [t.avatar_id for t in state.ordered_enabled_targets()] == [103, 101, 102]

    state.ensure_priority_order()
    assert state.priority_avatar_ids == [103, 101, 102]

    # 取消勾选 103 后再重新勾选，原顺位仍保持首位
    t3.enabled = False
    assert [t.avatar_id for t in state.ordered_enabled_targets()] == [101, 102]
    assert state.priority_avatar_ids == [103, 101, 102]
    t3.enabled = True
    assert [t.avatar_id for t in state.ordered_enabled_targets()] == [103, 101, 102]

    store.save(2, state)
    reloaded = store.load(2)
    assert store.state_mtime_ns(2) is not None
    assert reloaded.priority_avatar_ids == [103, 101, 102]
    assert reloaded.written_charge_plan_ids == ['c1', '', 'c2']
    assert reloaded.written_notorious_hunt_ids == ['h1']
    assert reloaded.last_written_snapshot_at == '2026-12-03T09:30:00Z'
    assert reloaded.last_written_plan_hash == 'abc123'

    reloaded.reset_priority_order()
    assert reloaded.priority_avatar_ids == [101, 102, 103]

    # 旧版 JSON 缺少新字段时平稳加载
    legacy_file = tmp_path / 'plugin_data' / 'state_03.json'
    legacy_file.write_text(
        json.dumps({'server': 'cn', 'targets': [t1.to_dict(), t2.to_dict()]}, ensure_ascii=False),
        encoding='utf-8',
    )
    legacy_loaded = store.load(3)
    assert legacy_loaded.priority_avatar_ids == []
    assert legacy_loaded.written_charge_plan_ids == []
    assert legacy_loaded.written_notorious_hunt_ids == []
    assert legacy_loaded.last_written_snapshot_at == ''
    assert legacy_loaded.last_written_plan_hash == ''
    assert [t.avatar_id for t in legacy_loaded.ordered_enabled_targets()] == [101, 102]


def test_sequential_multi_stage_same_dungeon_sync_and_managed_replace(tmp_path: Path, monkeypatch) -> None:
    """顺位模式下同副本多阶段条目与同首领分段恶名狩猎可无损写入 OneDragon 并精准托管替换。"""
    ctx = _make_fake_ctx()
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))

    charge_cfg = ChargePlanConfig(instance_idx=97, group_id='one_dragon')
    hunt_cfg = NotoriousHuntConfig(instance_idx=97, group_id='one_dragon')

    calc = CultivateCalculator()
    r_a = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='星见雅',
        skill_consume=[
            MaterialItem(item_id=100133, name='特化冰结芯片', count=5),
            MaterialItem(item_id=110501, name='浊纹晶质', count=4),
        ],
        avatar_consume=[MaterialItem(item_id=10, name='丁尼', count=50_000)],
    )
    r_c = AvatarCalcResponse(
        avatar_id=1021,
        avatar_name='猫又',
        skill_consume=[MaterialItem(item_id=110502, name='腥风之握', count=3)],
        avatar_consume=[MaterialItem(item_id=10, name='丁尼', count=50_000)],
    )
    r_b = AvatarCalcResponse(
        avatar_id=1191,
        avatar_name='艾莲',
        skill_consume=[
            MaterialItem(item_id=100133, name='特化冰结芯片', count=7),
            MaterialItem(item_id=110501, name='浊纹晶质', count=5),
        ],
    )
    summary = calc.aggregate_and_plan(
        [r_a, r_c, r_b],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_GLOBAL_LAST,
        ),
    )
    sync_res = apply_plan_summary(
        summary,
        charge_cfg,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE),
        ctx=ctx,
    )
    assert sync_res.skipped_invalid == []
    assert len(set(sync_res.new_managed_charge_plan_ids)) == sync_res.charge_plan_written
    assert len(set(sync_res.new_managed_notorious_hunt_ids)) == sync_res.notorious_hunt_written

    reloaded_charge = ChargePlanConfig(instance_idx=97, group_id='one_dragon')
    reloaded_hunt = NotoriousHuntConfig(instance_idx=97, group_id='one_dragon')
    assert [(p.mission_name, p.card_num, p.plan_times) for p in reloaded_charge.plan_list] == [
        ('冰结测试', '3', 1),
        ('冰结测试', '4', 1),
        ('赏金专项', '4', 1),
    ]
    assert [(p.mission_type_name, p.plan_times) for p in reloaded_hunt.plan_list] == [
        ('魇缚者·叶释渊', 4),
        ('初生死路屠夫', 3),
        ('魇缚者·叶释渊', 5),
    ]


def test_config_new_properties_and_deep_pursuit_compat(tmp_path: Path, monkeypatch) -> None:
    """校验 CultivatePlannerConfig 新增排程属性及旧 allow_deep_pursuit 字段双向兼容。"""
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))
    cfg = CultivatePlannerConfig(instance_idx=96, group_id='one_dragon')
    assert cfg.schedule_mode == PlanScheduleMode.AGGREGATE.value
    assert cfg.common_resource_priority == CommonResourcePriority.DENNY_GLOBAL_LAST.value
    assert cfg.deep_pursuit_scope == DeepPursuitScope.DISABLED.value
    assert cfg.card_split_strategy == CardSplitStrategy.AUTO_DAILY.value

    # 非法旧值安全回退为 AUTO_DAILY
    cfg.update('card_split_strategy', 'invalid_legacy_mode')
    assert cfg.card_split_strategy == CardSplitStrategy.AUTO_DAILY.value

    # 模拟旧版仅写入 allow_deep_pursuit: true（无 deep_pursuit_scope 键）
    cfg.update('allow_deep_pursuit', True)
    assert cfg.deep_pursuit_scope == DeepPursuitScope.ALL_AGENTS.value

    # 设置新三态策略与拆卡策略同步持久化并透传至 PlannerOptions
    cfg.schedule_mode = PlanScheduleMode.SEQUENTIAL_AGENT.value
    cfg.common_resource_priority = CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST.value
    cfg.deep_pursuit_scope = DeepPursuitScope.FIRST_AGENT.value
    cfg.card_split_strategy = CardSplitStrategy.FIXED_3.value
    assert cfg.allow_deep_pursuit is True

    reloaded = CultivatePlannerConfig(instance_idx=96, group_id='one_dragon')
    opts = reloaded.to_planner_options()
    assert opts.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT
    assert opts.common_resource_priority == CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST
    assert opts.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT
    assert opts.resolved_deep_pursuit_scope() == DeepPursuitScope.FIRST_AGENT
    assert opts.card_split_strategy == CardSplitStrategy.FIXED_3
    assert opts.resolved_max_cards_per_run() == 3

    reloaded.deep_pursuit_scope = DeepPursuitScope.DISABLED.value
    assert reloaded.allow_deep_pursuit is False


def test_state_store_snapshot_roundtrip_promotes_bom_and_permission_fallback(tmp_path: Path, monkeypatch) -> None:
    """校验快照落盘保留 equipped_weapon.promotes、支持 UTF-8 BOM、Windows 替换占用回退与损坏错误记录。"""
    from cultivate_planner.core.snapshot import CultivateSnapshot

    store = PlannerStateStore(tmp_path / 'plugin_data')
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-10T08:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '持久化测试', 'level': 60},
            'avatars': [
                {
                    'avatar_id': 1091,
                    'name': '星见雅',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 3,
                    'unlocked': True,
                    'level': 50,
                    'promotes': 5,
                    'skills': {'0': 9, '5': 5},
                    'equipped_weapon': {
                        'weapon_id': 14109,
                        'name': '霰落星殿',
                        'rarity': 'S',
                        'profession': 3,
                        'level': 50,
                        'promotes': 4,
                        'star': 1,
                    },
                }
            ],
            'inventory_by_name': {'丁尼': 123_456},
        }
    )

    # 模拟 Windows 下 tmp.replace(path) 遭遇短暂 PermissionError，仍应安全落盘
    orig_replace = Path.replace

    def _fail_replace(self: Path, target: Path):
        if self.name.endswith('.tmp'):
            raise PermissionError('simulated windows file lock')
        return orig_replace(self, target)

    monkeypatch.setattr(Path, 'replace', _fail_replace)
    saved = store.save_snapshot(1, snap)
    assert saved.exists()

    loaded = store.load_snapshot(1)
    assert loaded is not None
    assert store.last_snapshot_error == ''
    assert loaded.role is not None and loaded.role.nickname == '持久化测试'
    assert loaded.avatars[0].equipped_weapon is not None
    assert loaded.avatars[0].equipped_weapon.promotes == 4

    # 支持 UTF-8 BOM
    saved.write_bytes(b'\xef\xbb\xbf' + saved.read_bytes())
    loaded_bom = store.load_snapshot(1)
    assert loaded_bom is not None
    assert loaded_bom.inventory_by_name['丁尼'] == 123_456

    # 损坏的快照应记录清晰错误而非静默吞错
    saved.write_text('{invalid json', encoding='utf-8')
    assert store.load_snapshot(1) is None
    assert 'snapshot_01.json' in store.last_snapshot_error
