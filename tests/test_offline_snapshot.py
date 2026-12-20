"""离线逐级消耗表、下阶背包富余向上 3 合 1、以及快照 JSON 端到端单元测试。"""

from __future__ import annotations

import json

from cultivate_planner.core.models import (
    CommonResourcePriority,
    CultivateTarget,
    PlannerOptions,
    PlanScheduleMode,
    SkillType,
    WeaponPlanPolicy,
)
from cultivate_planner.core.offline_cost import (
    AGENT_LEVEL_EXP,
    WEAPON_LEVEL_EXP,
    AvatarBossMaterials,
    adjust_mindscape_skill_level,
    compute_avatar_consume_offline,
    is_target_fulfilled,
    resolve_effective_weapon,
)
from cultivate_planner.core.snapshot import CultivateSnapshot, plan_from_snapshot


def test_equipped_drive_discs_round_trip() -> None:
    """复用 v1 快照，区分已装备、未装备、旧快照和异常数据。"""
    disc = {
        'id': 123,
        'name': '测试盘[4]',
        'equipment_type': 4,
        'level': 15,
        'rarity': 'S',
        'equip_suit': {'name': '测试套装'},
        'main_properties': [{'property_name': '暴击率', 'base': '24%', 'level': 0}],
        'properties': [{'property_name': '暴击伤害', 'base': '9.6%', 'level': 1}],
    }
    data = {
        'schema': 'cultivate_snapshot_v1',
        'avatars': [
            {'avatar_id': 1011, 'unlocked': True, 'drive_discs': [dict(disc, icon='忽略')]},
            {'avatar_id': 1021, 'unlocked': True, 'drive_discs': []},
            {'avatar_id': 1031, 'unlocked': True},
            {'avatar_id': 1041, 'unlocked': True, 'drive_discs': [disc, disc]},
            {'avatar_id': 1051, 'unlocked': True, 'drive_discs': [dict(disc, equipment_type=7)]},
        ],
    }
    saved = CultivateSnapshot.from_json_text(json.dumps(data)).to_dict()
    assert saved['schema'] == data['schema']
    assert saved['avatars'][0]['drive_discs'] == [disc]
    assert saved['avatars'][1]['drive_discs'] == []
    assert all('drive_discs' not in avatar for avatar in saved['avatars'][2:])
    assert CultivateSnapshot.from_dict(saved).to_dict() == saved


def test_offline_cost_tables_match_exact_game_totals() -> None:
    """校验内置游戏消耗表总和与绝区零官方数值 100% 精确一致。"""
    assert sum(AGENT_LEVEL_EXP) == 900_000
    assert sum(WEAPON_LEVEL_EXP['S']) == 600_000
    assert sum(WEAPON_LEVEL_EXP['A']) == 480_000
    assert sum(WEAPON_LEVEL_EXP['B']) == 360_000


def test_offline_full_1_to_60_agent_and_s_weapon() -> None:
    """未拥有/1 级代理人满养（1→60 + 核心 F + 5 技能 12 + S 级音擎 0→60）精确总量核对。"""
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'avatars': [
                {
                    'avatar_id': 1091,
                    'name': '星见雅',
                    'rarity': 'S',
                    'element_type': 202,   # 冰结
                    'profession': 3,       # 异常
                    'unlocked': False,
                    'level': 0,
                    'promotes': 1,
                    'rank': 0,
                    'skills': {},
                }
            ],
            'weapons': [
                {
                    'weapon_id': 14109,
                    'name': '霰落星殿',
                    'rarity': 'S',
                    'profession': 3,
                    'owned': [],
                }
            ],
            'avatar_materials': {
                '1091': {
                    'expert_name': '高维数据：蚀梦残铁',
                    'weekly_name': '浊纹晶质',
                }
            },
        }
    )
    target = CultivateTarget(
        avatar_id=1091,
        avatar_name='星见雅',
        target_level=60,
        target_skills={0: 12, 1: 12, 2: 12, 3: 12, 6: 12, 5: 7},
        include_weapon=True,
        target_weapon_id=14109,
        target_weapon_level=60,
    )
    resp, warns = compute_avatar_consume_offline(
        detail=snap.avatars[0],
        target=target,
        weapon_catalog=snap.weapon_catalog,
        boss_materials=snap.avatar_materials[1091],
    )
    assert warns == []

    def bucket(items):
        return {m.name: m.count for m in items}

    av = bucket(resp.avatar_consume)
    sk = bucket(resp.skill_consume)
    wp = bucket(resp.weapon_consume)

    assert av == {
        '资深调查员记录': 300,
        '丁尼': 800_000,
        '初阶异常认证章': 4,
        '高阶异常认证章': 32,
        '掌控者认证章': 30,
    }
    assert sk == {
        '丁尼': 500_000 * 5 + 405_000,
        '基础冰结芯片': 25,
        '进阶冰结芯片': 75,
        '特化冰结芯片': 250,
        '「仓鼠笼」访问器': 5,
        '高维数据：蚀梦残铁': 60,
        '浊纹晶质': 9,
    }
    assert wp == {
        '音擎能源模块': 200,
        '丁尼': 400_000,
        '异常组件': 4,
        '增强型异常组件': 32,
        '特化型异常组件': 30,
    }


def test_promote_boundary_lv50_unpromoted_vs_promoted() -> None:
    """50/50 未突破（promotes=5）需要 50 级突破材料；50/60 已突破（promotes=6）不需要突破材料。"""
    base_av = {
        'avatar_id': 1021,
        'name': '猫又',
        'rarity': 'S',
        'element_type': 200,
        'profession': 1,
        'unlocked': True,
        'level': 50,
        'rank': 0,
        'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
    }
    target = CultivateTarget(
        avatar_id=1021,
        avatar_name='猫又',
        target_level=60,
        target_skills={0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
        include_weapon=False,
    )
    snap_unprom = CultivateSnapshot.from_dict({'avatars': [{**base_av, 'promotes': 5}]})
    snap_prom = CultivateSnapshot.from_dict({'avatars': [{**base_av, 'promotes': 6}]})

    r_unprom, _ = compute_avatar_consume_offline(snap_unprom.avatars[0], target)
    r_prom, _ = compute_avatar_consume_offline(snap_prom.avatars[0], target)

    names_unprom = {m.name: m.count for m in r_unprom.avatar_consume}
    names_prom = {m.name: m.count for m in r_prom.avatar_consume}
    assert names_unprom['丁尼'] == 400_000
    assert names_unprom['先行者认证章'] == 20
    assert '丁尼' not in names_prom
    assert '先行者认证章' not in names_prom
    assert names_unprom['资深调查员记录'] == names_prom['资深调查员记录']


def test_snapshot_roundtrip_and_lower_tier_inventory_synthesis() -> None:
    """只缺紫认证章时，背包里未消耗的绿/蓝认证章也能自动按 3:1 向上合成抵扣！"""
    raw_json = json.dumps(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-02T18:00:00Z',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '示例绳匠', 'level': 60},
            'selected_avatar_ids': [1021],
            'avatars': [
                {
                    'avatar_id': 1021,
                    'name': '猫又',
                    'rarity': 'S',
                    'element_type': 200,
                    'profession': 1,
                    'unlocked': True,
                    'level': 50,
                    'promotes': 5,  # 升 60 需 20 个紫「先行者认证章」 + 400k 丁尼
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                }
            ],
            'weapons': [],
            'inventory': {'10': 1_000_000, '300003': 500},
            'inventory_by_name': {
                '丁尼': 1_000_000,
                '资深调查员记录': 500,
                '初阶强攻认证章': 9,     # -> 合成 3 蓝
                '高阶强攻认证章': 30,    # +3 = 33 蓝 -> 合成 11 紫
                '先行者认证章': 5,       # +11 = 16 紫 -> 仅缺 4 紫！
            },
            'avatar_materials': {
                '1021': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
            },
        },
        ensure_ascii=False,
    )
    snap = CultivateSnapshot.from_json_text(raw_json)
    # 序列化再反序列化不丢失
    snap2 = CultivateSnapshot.from_dict(snap.to_dict())
    assert snap2.role is not None and snap2.role.nickname == '示例绳匠'
    assert snap2.avatar_materials[1021] == AvatarBossMaterials(
        expert_name='高维数据：凶刑讣告', weekly_name='腥风之握'
    )

    target = CultivateTarget(
        avatar_id=1021,
        avatar_name='猫又',
        target_level=60,
        target_skills={
            SkillType.BASIC.value: 11,
            SkillType.DODGE.value: 11,
            SkillType.ASSIST.value: 11,
            SkillType.SPECIAL.value: 11,
            SkillType.CHAIN.value: 11,
            SkillType.CORE.value: 7,
        },
        include_weapon=False,
    )
    summary = plan_from_snapshot(snap2, [target], options=PlannerOptions())
    cert_line = next(m for m in summary.material_lines if m.name == '先行者认证章')
    assert cert_line.need == 20
    assert cert_line.owned == 5
    assert cert_line.synthesized == 11
    assert cert_line.lack == 4
    # 缺 4 紫 / 1.5 = ceil(2.67) = 3 张卡 -> 1 场 3 卡强攻演练 (60 电量)
    assert len(summary.charge_plan_entries) == 1
    assert summary.charge_plan_entries[0].mission_name == '强攻演练'
    assert summary.charge_plan_entries[0].card_num == '3'
    assert summary.charge_plan_entries[0].plan_times == 1


def test_signature_weapon_owned_but_unequipped_and_policy_switch() -> None:
    """专武已持有但未装备（甚至身上装着别的过渡音擎）时，SIGNATURE_ONLY 仍按仓库最高专武等级核算；未持有专武则跳过。"""
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'weapon_policy': 'signature_only',
            'avatars': [
                {
                    # 代理人 1：持有专武（仓库 Lv.40/p3），但当前装备的是非专武 Lv.60
                    'avatar_id': 1371,
                    'name': '仪玄',
                    'rarity': 'S',
                    'element_type': 205,
                    'profession': 6,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                    'signature_weapon_id': 14137,
                    'equipped_weapon': {
                        'weapon_id': 13004,
                        'name': '星徽引擎',
                        'rarity': 'A',
                        'profession': 1,
                        'level': 60,
                    },
                },
                {
                    # 代理人 2：未持有专武，当前装着 Lv.40 非专武
                    'avatar_id': 1021,
                    'name': '猫又',
                    'rarity': 'S',
                    'element_type': 200,
                    'profession': 1,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                    'signature_weapon_id': 14102,
                    'equipped_weapon': {
                        'weapon_id': 13004,
                        'name': '星徽引擎',
                        'rarity': 'A',
                        'profession': 1,
                        'level': 40,
                    },
                },
                {
                    # 代理人 3：拥有两把同款专武（Lv.0 和 Lv.60），当前身上装备的是 Lv.0 那把
                    'avatar_id': 1031,
                    'name': '妮可',
                    'rarity': 'A',
                    'element_type': 205,
                    'profession': 4,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'rank': 6,
                    'skills': {0: 15, 1: 15, 2: 15, 3: 15, 6: 15, 5: 7},
                    'signature_weapon_id': 13103,
                    'equipped_weapon': {
                        'weapon_id': 13103,
                        'name': '聚宝箱',
                        'rarity': 'A',
                        'profession': 4,
                        'level': 0,
                    },
                },
            ],
            'weapons': [
                {
                    'weapon_id': 14137,
                    'name': '青溟鸟笼',
                    'rarity': 'S',
                    'profession': 6,
                    'owned': [{'level': 10, 'promotes': 0}, {'level': 40, 'promotes': 3}],
                },
                {
                    'weapon_id': 14102,
                    'name': '钢铁肉垫',
                    'rarity': 'S',
                    'profession': 1,
                    'owned': [],
                },
                {
                    'weapon_id': 13004,
                    'name': '星徽引擎',
                    'rarity': 'A',
                    'profession': 1,
                    'owned': [{'level': 40, 'promotes': 3}, {'level': 60, 'promotes': 5}],
                },
                {
                    'weapon_id': 13103,
                    'name': '聚宝箱',
                    'rarity': 'A',
                    'profession': 4,
                    'owned': [{'level': 0, 'promotes': 0}, {'level': 60, 'promotes': 5}],
                },
            ],
        }
    )

    t1 = CultivateTarget(avatar_id=1371, avatar_name='仪玄', include_weapon=True, target_weapon_id=None)
    t2 = CultivateTarget(avatar_id=1021, avatar_name='猫又', include_weapon=True, target_weapon_id=None)
    t3 = CultivateTarget(avatar_id=1031, avatar_name='妮可', include_weapon=True, target_weapon_id=None)

    # 1) 仓库持有未装备专武：命中最高档 (40, 3) -> 升 60 需 40/50 两档改装（10+20=30 紫命破组件 + 300k 丁尼）
    r1_state = resolve_effective_weapon(snap.avatars[0], t1, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_ONLY)
    assert r1_state.weapon_id == 14137
    assert r1_state.source == 'signature_unequipped'
    assert r1_state.current_level == 40
    assert r1_state.current_promotes == 3
    assert not is_target_fulfilled(snap.avatars[0], t1, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_ONLY)

    resp1, _ = compute_avatar_consume_offline(
        snap.avatars[0], t1, snap.weapon_catalog, weapon_policy=WeaponPlanPolicy.SIGNATURE_ONLY
    )
    wp1 = {m.name: m.count for m in resp1.weapon_consume}
    assert wp1['特化型命破组件'] == 30
    assert wp1['丁尼'] == 300_000

    # 2) 未持有专武：SIGNATURE_ONLY 下跳过音擎且角色整体视为已达标；切到 SIGNATURE_OR_EQUIPPED 后计入非专武星徽引擎
    r2_sig = resolve_effective_weapon(snap.avatars[1], t2, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_ONLY)
    assert r2_sig.weapon_id is None
    assert r2_sig.source == 'missing_signature'
    assert is_target_fulfilled(snap.avatars[1], t2, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_ONLY)
    resp2_sig, _ = compute_avatar_consume_offline(
        snap.avatars[1], t2, snap.weapon_catalog, weapon_policy=WeaponPlanPolicy.SIGNATURE_ONLY
    )
    assert resp2_sig.weapon_consume == []

    r2_fb = resolve_effective_weapon(snap.avatars[1], t2, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED)
    assert r2_fb.weapon_id == 13004
    assert r2_fb.source == 'equipped_non_sig'
    assert r2_fb.current_level == 40
    resp2_fb, _ = compute_avatar_consume_offline(
        snap.avatars[1], t2, snap.weapon_catalog, weapon_policy=WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED
    )
    wp2_fb = {m.name: m.count for m in resp2_fb.weapon_consume}
    assert wp2_fb['特化型强攻组件'] == 24  # A级音擎 40/50 两档改装：8 + 16 = 24

    # 3) 同款多把专武：身上装备 Lv.0 时应按 (0, 0) 而非错配另一把 Lv.60
    r3_state = resolve_effective_weapon(snap.avatars[2], t3, snap.weapon_catalog, WeaponPlanPolicy.SIGNATURE_ONLY)
    assert r3_state.weapon_id == 13103
    assert r3_state.source == 'signature_equipped'
    assert r3_state.current_level == 0
    assert r3_state.current_promotes == 0


def test_mindscape_skill_adjustment() -> None:
    """校验 3/5 影画技能加成剥离逻辑。"""
    assert adjust_mindscape_skill_level(11, SkillType.BASIC.value, rank=2) == 11
    assert adjust_mindscape_skill_level(13, SkillType.BASIC.value, rank=3) == 11
    assert adjust_mindscape_skill_level(7, SkillType.CORE.value, rank=3) == 7
    assert adjust_mindscape_skill_level(16, SkillType.SPECIAL.value, rank=6) == 12
    assert adjust_mindscape_skill_level(5, SkillType.DODGE.value, rank=5) == 1
    assert adjust_mindscape_skill_level(11, SkillType.BASIC.value, rank=5, strip_mindscape_bonus=False) == 11


def test_plan_from_snapshot_sequential_populates_avatar_names_and_stages() -> None:
    """快照离线入口在顺位模式下自动填充代理人姓名、阶段摘要，并与合并总算总电量守恒。"""
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-03T10:00:00Z',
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
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 6},
                },
                {
                    'avatar_id': 1021,
                    'name': '猫又',
                    'rarity': 'S',
                    'element_type': 200,
                    'profession': 1,
                    'unlocked': True,
                    'level': 50,
                    'promotes': 5,
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 6},
                },
            ],
            'inventory': {'10': 650_000, '300003': 500},
            'inventory_by_name': {'丁尼': 650_000, '资深调查员记录': 500},
            'avatar_materials': {
                '1091': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
                '1021': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
            },
        }
    )
    t_cat = CultivateTarget(avatar_id=1021, avatar_name='猫又', target_level=60, include_weapon=False)
    t_miyabi = CultivateTarget(avatar_id=1091, avatar_name='星见雅', target_level=60, include_weapon=False)

    # 传入顺序为 [猫又, 星见雅]，验证阶段顺位与名称透传
    agg = plan_from_snapshot(
        snap,
        [t_cat, t_miyabi],
        options=PlannerOptions(schedule_mode=PlanScheduleMode.AGGREGATE),
    )
    seq = plan_from_snapshot(
        snap,
        [t_cat, t_miyabi],
        options=PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_GLOBAL_LAST,
        ),
    )

    assert seq.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT
    assert [s.avatar_name for s in seq.agent_stages] == ['猫又', '星见雅']
    assert [s.stage_key for s in seq.agent_stages] == ['agent:1021', 'agent:1091']
    # 每人升 60 突破 400k + 核心 E->F 200k = 600k 丁尼；库存 650k 覆盖猫又后剩 50k，星见雅沉底缺 550k
    assert [s.deferred_denny_lack for s in seq.agent_stages] == [0, 550_000]
    assert seq.total_stamina == agg.total_stamina
    assert [e.mission_type_name for e in seq.notorious_hunt_entries] == [
        '初生死路屠夫',
        '魇缚者·叶释渊',
    ]
