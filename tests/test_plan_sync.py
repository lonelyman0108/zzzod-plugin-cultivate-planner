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
    PhaseDennyPriority,
    PhaseOrder,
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


# ─── 按养成阶段：配置持久化(A09)、写入回读防串段(A10)与阶段换序失效(A11) ────


def test_config_phase_options_defaults_validation_persistence_and_legacy(tmp_path: Path, monkeypatch) -> None:
    """A09：阶段偏好默认值/非法值回退/重启恢复，以及旧配置文件无新字段时保留原有设置。"""
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))
    cfg = CultivatePlannerConfig(instance_idx=93, group_id='one_dragon')
    assert cfg.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON.value
    assert cfg.phase_denny_priority == PhaseDennyPriority.FOLLOW_PHASE.value
    default_opts = cfg.to_planner_options()
    assert default_opts.schedule_mode == PlanScheduleMode.AGGREGATE
    assert default_opts.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON
    assert default_opts.phase_denny_priority == PhaseDennyPriority.FOLLOW_PHASE
    assert default_opts.resolved_deep_pursuit_scope() == DeepPursuitScope.DISABLED

    cfg.schedule_mode = PlanScheduleMode.PHASE.value
    cfg.phase_order = PhaseOrder.AVATAR_WEAPON_SKILL.value
    cfg.phase_denny_priority = PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    # 顺位模式的偏好同时保留，互不覆盖
    cfg.common_resource_priority = CommonResourcePriority.FOLLOW_AGENT.value
    cfg.deep_pursuit_scope = DeepPursuitScope.FIRST_AGENT.value
    reloaded = CultivatePlannerConfig(instance_idx=93, group_id='one_dragon')
    assert reloaded.schedule_mode == PlanScheduleMode.PHASE.value
    assert reloaded.phase_order == PhaseOrder.AVATAR_WEAPON_SKILL.value
    assert reloaded.phase_denny_priority == PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    assert reloaded.common_resource_priority == CommonResourcePriority.FOLLOW_AGENT.value
    assert reloaded.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value
    phase_opts = reloaded.to_planner_options()
    assert phase_opts.schedule_mode == PlanScheduleMode.PHASE
    assert phase_opts.phase_order == PhaseOrder.AVATAR_WEAPON_SKILL
    assert phase_opts.phase_denny_priority == PhaseDennyPriority.DENNY_GLOBAL_LAST
    # FIRST_AGENT 在阶段模式按 DISABLED 生效，但配置原值仍保留供切回顺位恢复
    assert phase_opts.resolved_deep_pursuit_scope() == DeepPursuitScope.DISABLED

    # 其余阶段排列（含技能优先）同样可持久化并在重启后恢复
    reloaded.phase_order = PhaseOrder.SKILL_AVATAR_WEAPON.value
    assert reloaded.phase_order == PhaseOrder.SKILL_AVATAR_WEAPON.value
    skill_cfg = CultivatePlannerConfig(instance_idx=93, group_id='one_dragon')
    assert skill_cfg.phase_order == PhaseOrder.SKILL_AVATAR_WEAPON.value
    assert skill_cfg.to_planner_options().phase_order == PhaseOrder.SKILL_AVATAR_WEAPON
    reloaded.phase_order = PhaseOrder.AVATAR_WEAPON_SKILL.value

    # 非法值回退并写回归一化后的合法值
    reloaded.phase_order = 'avatar_weapon'
    assert reloaded.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON.value
    reloaded.phase_denny_priority = 'denny_and_exp_global_last'
    assert reloaded.phase_denny_priority == PhaseDennyPriority.FOLLOW_PHASE.value
    reloaded.schedule_mode = 'bogus_mode'
    assert reloaded.schedule_mode == PlanScheduleMode.AGGREGATE.value
    reloaded.update('phase_order', 'bogus_raw')
    assert reloaded.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON.value

    # 旧配置文件缺少阶段相关字段：读取时使用默认值，原顺位/资源/追猎设置不丢失
    legacy_path = tmp_path / 'config' / '92' / 'one_dragon' / 'cultivate_planner.yml'
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.write_text(
        'schedule_mode: sequential_agent\n'
        'common_resource_priority: follow_agent\n'
        'deep_pursuit_scope: first_agent\n'
        'include_denny: false\n',
        encoding='utf-8',
    )
    legacy = CultivatePlannerConfig(instance_idx=92, group_id='one_dragon')
    assert legacy.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT.value
    assert legacy.common_resource_priority == CommonResourcePriority.FOLLOW_AGENT.value
    assert legacy.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value
    assert legacy.include_denny is False
    assert legacy.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON.value
    assert legacy.phase_denny_priority == PhaseDennyPriority.FOLLOW_PHASE.value
    legacy_opts = legacy.to_planner_options()
    assert legacy_opts.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT
    assert legacy_opts.resolved_deep_pursuit_scope() == DeepPursuitScope.FIRST_AGENT


def test_phase_same_signature_denny_write_mapping_reload_and_manual_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    """A10：写入两段同签名丁尼计划，只执行其一；重排并重启回读后不串段、不计手动计划。"""
    from cultivate_planner.bridge.plan_progress import build_plan_progress

    ctx = _make_fake_ctx()
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))
    charge_cfg = ChargePlanConfig(instance_idx=95, group_id='one_dragon')
    hunt_cfg = NotoriousHuntConfig(instance_idx=95, group_id='one_dragon')

    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            avatar_consume=[MaterialItem(item_id=10, name='丁尼', count=30_000)],
            user_owns_materials={10: 10_000},
        ),
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            skill_consume=[MaterialItem(item_id=10, name='丁尼', count=15_000)],
            weapon_consume=[MaterialItem(item_id=10, name='丁尼', count=15_000)],
            user_owns_materials={10: 10_000},
        ),
    ]
    summary = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_denny_priority=PhaseDennyPriority.FOLLOW_PHASE,
        ),
    )
    entries = summary.charge_plan_entries
    assert [e.stage_key for e in entries] == ['phase:avatar:agent:1001', 'phase:skill:agent:1001']
    def signature(e):
        return (e.category_name, e.mission_type_name, e.mission_name, e.card_num, e.plan_times)

    assert signature(entries[0]) == signature(entries[1])  # 仅 stage_key 不同：签名完全相同

    sync1 = apply_plan_summary(
        summary,
        charge_cfg,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE),
        ctx=ctx,
    )
    assert sync1.skipped_invalid == []
    assert sync1.charge_plan_written == 2
    assert len(sync1.charge_entry_plan_ids) == 2
    assert all(sync1.charge_entry_plan_ids)
    assert len(set(sync1.charge_entry_plan_ids)) == 2
    assert [p.plan_id for p in charge_cfg.plan_list] == sync1.charge_entry_plan_ids
    assert sync1.hunt_entry_plan_ids == []

    # 只执行第二条（技能阶段），并混入一条同名且已执行的手动计划
    second_pid = sync1.charge_entry_plan_ids[1]
    target_item = next(p for p in charge_cfg.plan_list if p.plan_id == second_pid)
    target_item.run_times = target_item.plan_times
    manual = ChargePlanItem(
        tab_name='训练',
        category_name='实战模拟室',
        mission_type_name='基础材料',
        mission_name='赏金专项',
        plan_times=1,
        card_num='1',
        run_times=1,
    )
    charge_cfg.add_plan(manual)
    charge_cfg.save()

    # 保存映射并模拟重启：重新从磁盘加载配置与状态
    store = PlannerStateStore(tmp_path / 'plugin_data')
    state = InstancePlannerState(
        managed_charge_plan_ids=sync1.new_managed_charge_plan_ids,
        written_charge_plan_ids=sync1.charge_entry_plan_ids,
    )
    store.save(5, state)
    reloaded_charge = ChargePlanConfig(instance_idx=95, group_id='one_dragon')
    reloaded_hunt = NotoriousHuntConfig(instance_idx=95, group_id='one_dragon')
    reloaded_state = store.load(5)
    assert reloaded_state.written_charge_plan_ids == sync1.charge_entry_plan_ids
    assert any(p.plan_id == manual.plan_id for p in reloaded_charge.plan_list)

    # 队列重排（倒序）后回读：按 plan_id 直查，不串段、不重复、不统计手动计划
    reloaded_charge.plan_list.reverse()
    report = build_plan_progress(
        summary,
        charge_config=reloaded_charge,
        hunt_config=reloaded_hunt,
        managed_charge_ids=reloaded_state.managed_charge_plan_ids,
        managed_hunt_ids=reloaded_state.managed_notorious_hunt_ids,
        written_charge_ids=reloaded_state.written_charge_plan_ids,
        written_hunt_ids=reloaded_state.written_notorious_hunt_ids or None,
    )
    assert [(p.matched, p.plan_id, p.executed_runs, p.planned_runs) for p in report.charge] == [
        (True, sync1.charge_entry_plan_ids[0], 0, 1),
        (True, sync1.charge_entry_plan_ids[1], 1, 1),
    ]
    assert (report.executed_runs, report.total_runs) == (1, 2)
    assert report.executed_stamina == 20
    assert report.total_stamina == 40
    assert all(p.plan_id != manual.plan_id for p in report.charge)

    # 条目被删除：对应条目显示未匹配，绝不回退去认领同签名的手动计划
    reloaded_charge.plan_list = [p for p in reloaded_charge.plan_list if p.plan_id != second_pid]
    assert any(p.plan_id == manual.plan_id for p in reloaded_charge.plan_list)
    deleted = build_plan_progress(
        summary,
        charge_config=reloaded_charge,
        managed_charge_ids=reloaded_state.managed_charge_plan_ids,
        written_charge_ids=reloaded_state.written_charge_plan_ids,
    )
    assert [(p.matched, p.executed_runs) for p in deleted.charge] == [(True, 0), (False, 0)]
    assert deleted.tracked_entries == 1
    assert deleted.executed_runs == 0


def test_phase_order_change_invalidates_old_progress_until_resync(tmp_path: Path, monkeypatch) -> None:
    """A11：阶段换序后条目顺序对调且指纹变化；旧进度不得冒充新计划，重新同步后按新顺序匹配。"""
    from cultivate_planner.bridge.plan_progress import (
        build_plan_progress,
        compute_plan_fingerprint,
    )

    ctx = _make_fake_ctx()
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))
    charge_cfg = ChargePlanConfig(instance_idx=94, group_id='one_dragon')
    hunt_cfg = NotoriousHuntConfig(instance_idx=94, group_id='one_dragon')

    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            skill_consume=[MaterialItem(item_id=10, name='丁尼', count=25_000)],
            weapon_consume=[MaterialItem(item_id=10, name='丁尼', count=25_000)],
        ),
    ]
    summary_before = calc.aggregate_and_plan(
        responses,
        PlannerOptions(schedule_mode=PlanScheduleMode.PHASE),
    )
    assert [e.stage_key for e in summary_before.charge_plan_entries] == ['phase:skill:agent:1001', 'phase:weapon:agent:1001']
    sync1 = apply_plan_summary(
        summary_before,
        charge_cfg,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE),
        ctx=ctx,
    )
    assert sync1.charge_plan_written == 2
    first_old = next(p for p in charge_cfg.plan_list if p.plan_id == sync1.charge_entry_plan_ids[0])
    first_old.run_times = first_old.plan_times
    charge_cfg.save()

    reloaded_old = ChargePlanConfig(instance_idx=94, group_id='one_dragon')
    report_before = build_plan_progress(
        summary_before,
        charge_config=reloaded_old,
        managed_charge_ids=sync1.new_managed_charge_plan_ids,
        written_charge_ids=sync1.charge_entry_plan_ids,
    )
    assert [(p.matched, p.executed_runs) for p in report_before.charge] == [(True, 1), (True, 0)]

    # 切换阶段顺序：后两段对调，条目顺序随之改变，计划指纹变化
    summary_after = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_order=PhaseOrder.AVATAR_WEAPON_SKILL,
        ),
    )
    assert [e.stage_key for e in summary_after.charge_plan_entries] == ['phase:weapon:agent:1001', 'phase:skill:agent:1001']
    assert compute_plan_fingerprint(summary_before) != compute_plan_fingerprint(summary_after)

    # 指纹不一致时界面不加载旧映射：新方案未追踪、不沿用旧阶段进度
    stale = build_plan_progress(
        summary_after,
        charge_config=reloaded_old,
        managed_charge_ids=[],
        written_charge_ids=None,
    )
    assert not stale.is_tracked
    assert stale.executed_runs == 0
    assert all(p.executed_runs == 0 for p in stale.charge)

    # 重新同步：替换旧托管计划并生成按新顺序排列的新映射
    sync2 = apply_plan_summary(
        summary_after,
        reloaded_old,
        hunt_cfg,
        sync_opts=PlanSyncOptions(write_mode=PlanWriteMode.MANAGED_REPLACE),
        existing_managed_charge_ids=sync1.new_managed_charge_plan_ids,
        existing_managed_notorious_ids=sync1.new_managed_notorious_hunt_ids,
        ctx=ctx,
    )
    assert sync2.charge_plan_written == 2
    assert sync2.charge_plan_removed == 2
    assert set(sync2.charge_entry_plan_ids).isdisjoint(set(sync1.charge_entry_plan_ids))
    reloaded_new = ChargePlanConfig(instance_idx=94, group_id='one_dragon')
    assert [p.plan_id for p in reloaded_new.plan_list] == sync2.charge_entry_plan_ids

    # 执行新顺序下属于技能阶段的那一条（下标 1），按新映射匹配
    skill_pid = sync2.charge_entry_plan_ids[1]
    assert summary_after.charge_plan_entries[1].stage_key == 'phase:skill:agent:1001'
    skill_item = next(p for p in reloaded_new.plan_list if p.plan_id == skill_pid)
    skill_item.run_times = skill_item.plan_times
    report_after = build_plan_progress(
        summary_after,
        charge_config=reloaded_new,
        managed_charge_ids=sync2.new_managed_charge_plan_ids,
        written_charge_ids=sync2.charge_entry_plan_ids,
    )
    assert [
        (p.matched, p.executed_runs, p.plan_id) for p in report_after.charge
    ] == [
        (True, 0, sync2.charge_entry_plan_ids[0]),
        (True, 1, sync2.charge_entry_plan_ids[1]),
    ]
    assert report_after.executed_runs == 1
    assert report_after.total_runs == 2
