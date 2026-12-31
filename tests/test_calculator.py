"""核心计算引擎、多角色合算、三阶合成、拆卡与恶名狩猎分流单元测试。"""

from __future__ import annotations

import dataclasses
import json
from collections import defaultdict
from pathlib import Path

from cultivate_planner.core.calculator import (
    CultivateCalculator,
    split_combat_sim_cards,
)
from cultivate_planner.core.models import (
    PHASE_BY_ORDER,
    AvatarCalcResponse,
    CardSplitStrategy,
    CommonResourcePriority,
    CultivateTarget,
    DeepPursuitScope,
    DropRateMode,
    MaterialItem,
    PhaseDennyPriority,
    PhaseOrder,
    PlannerOptions,
    PlanScheduleMode,
    SynthesisMode,
    resolve_max_cards_per_run,
)
from cultivate_planner.core.offline_cost import (
    AGENT_LEVEL_EXP,
    compute_avatar_consume_offline,
)
from cultivate_planner.core.snapshot import CultivateSnapshot, plan_from_snapshot


def test_split_combat_sim_cards() -> None:
    assert split_combat_sim_cards(0) == []
    assert split_combat_sim_cards(1) == [(1, '1')]
    assert split_combat_sim_cards(5) == [(1, '5')]
    assert split_combat_sim_cards(10) == [(2, '5')]
    assert split_combat_sim_cards(12) == [(2, '5'), (1, '2')]
    assert split_combat_sim_cards(19) == [(3, '5'), (1, '4')]

    # 指定不同单场最大卡数（4 / 3 / 2 / 1 卡）
    assert split_combat_sim_cards(12, 4) == [(3, '4')]
    assert split_combat_sim_cards(10, 4) == [(2, '4'), (1, '2')]
    assert split_combat_sim_cards(12, 3) == [(4, '3')]
    assert split_combat_sim_cards(10, 3) == [(3, '3'), (1, '1')]
    assert split_combat_sim_cards(12, 2) == [(6, '2')]
    assert split_combat_sim_cards(7, 2) == [(3, '2'), (1, '1')]
    assert split_combat_sim_cards(12, 1) == [(12, '1')]


def test_resolve_max_cards_per_run_and_strategy_stamina_conservation() -> None:
    """校验 AUTO_DAILY 按每日电量整除选卡、固定 1~5 卡及全策略总电量与卡数守恒。"""
    # 自动匹配每日电量：选取 <= 5 且整除 (daily_stamina // 20) 的最大卡数
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 240) == 4  # 3×80 = 240
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 320) == 4  # 4×80 = 320（+汀曼特调 80）
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 300) == 5  # 3×100 = 300（+浓缩咖啡 60）
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 180) == 3  # 3×60 = 180
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 200) == 5  # 2×100 = 200
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 280) == 2  # 7×40 = 280
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 260) == 1  # 13×20 = 260（质数卡数零余留）
    assert resolve_max_cards_per_run(CardSplitStrategy.AUTO_DAILY, 220) == 1  # 11×20 = 220

    # 固定策略不受 daily_stamina 影响
    assert resolve_max_cards_per_run(CardSplitStrategy.FIXED_1, 300) == 1
    assert resolve_max_cards_per_run(CardSplitStrategy.FIXED_2, 300) == 2
    assert resolve_max_cards_per_run(CardSplitStrategy.FIXED_3, 320) == 3
    assert resolve_max_cards_per_run(CardSplitStrategy.FIXED_4, 300) == 4
    assert resolve_max_cards_per_run(CardSplitStrategy.FIXED_5, 240) == 5

    # 多角色 × 合并/顺位 × 全拆卡策略：总卡数与总电量严格守恒，且单场卡数均不超上限
    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1011,
            avatar_name='代理人A',
            avatar_consume=[
                MaterialItem(item_id=10, name='丁尼', count=625_000),  # 25 卡
                MaterialItem(item_id=300003, name='资深调查员记录', count=120),
                MaterialItem(item_id=100231, name='先行者认证章', count=24),
            ],
            user_owns_materials={},
        ),
        AvatarCalcResponse(
            avatar_id=1021,
            avatar_name='代理人B',
            avatar_consume=[
                MaterialItem(item_id=10, name='丁尼', count=375_000),  # 15 卡
                MaterialItem(item_id=100231, name='先行者认证章', count=15),
            ],
            user_owns_materials={},
        ),
    ]
    baseline = calc.aggregate_and_plan(
        responses,
        PlannerOptions(card_split_strategy=CardSplitStrategy.FIXED_5),
    )
    for sched_mode in (PlanScheduleMode.AGGREGATE, PlanScheduleMode.SEQUENTIAL_AGENT):
        for strat in CardSplitStrategy:
            for daily in (240, 300, 320):
                opts = PlannerOptions(
                    schedule_mode=sched_mode,
                    daily_stamina=daily,
                    card_split_strategy=strat,
                )
                expected_cap = opts.resolved_max_cards_per_run()
                s = calc.aggregate_and_plan(responses, opts)
                assert s.total_stamina == baseline.total_stamina
                for entry in s.charge_plan_entries:
                    if entry.category_name == '实战模拟室':
                        assert 1 <= int(entry.card_num) <= expected_cap
                        assert entry.stamina_per_run == int(entry.card_num) * 20
                # 每日 240 / 320 / 300 在 AUTO_DAILY 模式下，单场耗电必须精确整除每日电量（单日满额运行零余留）
                if strat == CardSplitStrategy.AUTO_DAILY:
                    assert daily % (expected_cap * 20) == 0


def test_multi_avatar_deducts_inventory_only_once() -> None:
    """多角色联合规划时，背包库存只能扣除一次，不可分别扣除。"""
    calc = CultivateCalculator()
    # 两个角色都需要 300,000 丁尼 + 15 个高维数据：凶刑讣告；玩家库存 400,000 丁尼 + 20 个高维数据
    # 若错误累加单人 need_get，两者分别不缺；正确合并后总缺 200,000 丁尼(8卡) + 10 个高维数据(2场)
    r1 = AvatarCalcResponse(
        avatar_id=1011,
        avatar_consume=[
            MaterialItem(item_id=10, name='丁尼', count=300_000),
            MaterialItem(item_id=110001, name='高维数据：凶刑讣告', count=15),
        ],
        user_owns_materials={10: 400_000, 110001: 20},
    )
    r2 = AvatarCalcResponse(
        avatar_id=1021,
        avatar_consume=[
            MaterialItem(item_id=10, name='丁尼', count=300_000),
            MaterialItem(item_id=110001, name='高维数据：凶刑讣告', count=15),
        ],
        user_owns_materials={10: 400_000, 110001: 20},
    )
    summary = calc.aggregate_and_plan([r1, r2], PlannerOptions())

    denny_entries = [e for e in summary.charge_plan_entries if e.mission_name == '赏金专项']
    # 默认每日 240 电量自动拆为 4 卡/场：200,000 / 25,000 = 8 卡 -> 2×4卡
    assert [(e.plan_times, e.card_num) for e in denny_entries] == [(2, '4')]

    # 若按含浓缩咖啡 300 电量核算，则自动拆为 5 卡/场：8 卡 -> 1×5卡 + 1×3卡
    summary_300 = calc.aggregate_and_plan([r1, r2], PlannerOptions(daily_stamina=300))
    denny_300 = [e for e in summary_300.charge_plan_entries if e.mission_name == '赏金专项']
    assert [(e.plan_times, e.card_num) for e in denny_300] == [(1, '5'), (1, '3')]

    expert_entries = [e for e in summary.charge_plan_entries if e.category_name == '专业挑战室']
    assert len(expert_entries) == 1
    assert expert_entries[0].mission_type_name == '恶名·杜拉罕'
    assert expert_entries[0].plan_times == 2
    assert expert_entries[0].total_stamina == 80


def test_tiered_synthesis_conservative_vs_bidirectional() -> None:
    """三阶材料：低阶缺口 + 高阶富余时，保守模式仍算缺口，双向模式允许抵扣。"""
    calc = CultivateCalculator()
    # 需：绿 10、蓝 0、紫 5；持有：绿 1、蓝 0、紫 20（高阶极度富余，低阶缺 9 绿 = 1 紫等效）
    r = AvatarCalcResponse(
        avatar_id=1091,
        skill_consume=[
            MaterialItem(item_id=100113, name='基础冰结芯片', count=10),
            MaterialItem(item_id=100133, name='特化冰结芯片', count=5),
        ],
        user_owns_materials={100113: 1, 100133: 20},
    )
    cons = calc.aggregate_and_plan(
        [r],
        PlannerOptions(synthesis_mode=SynthesisMode.CONSERVATIVE_UP, drop_rate_mode=DropRateMode.EXPECTED),
    )
    chip_cons = [e for e in cons.charge_plan_entries if e.mission_name == '冰结测试']
    assert len(chip_cons) == 1
    assert chip_cons[0].plan_times == 1
    assert chip_cons[0].card_num == '1'

    bidir = calc.aggregate_and_plan(
        [r],
        PlannerOptions(synthesis_mode=SynthesisMode.BIDIRECTIONAL, drop_rate_mode=DropRateMode.EXPECTED),
    )
    chip_bidir = [e for e in bidir.charge_plan_entries if e.mission_name == '冰结测试']
    assert chip_bidir == []


def test_tiered_low_surplus_synthesizes_upward() -> None:
    """低阶富余按 3:1 向上合成抵扣高阶需求。"""
    calc = CultivateCalculator()
    # 需：绿 4、蓝 10、紫 10；持有：绿 13（余 9 -> 3 蓝）、蓝 16（+3=19，余 9 -> 3 紫）、紫 7（+3=10 -> 刚好够！）
    r = AvatarCalcResponse(
        avatar_id=1041,
        avatar_consume=[
            MaterialItem(item_id=100211, name='初阶强攻认证章', count=4),
            MaterialItem(item_id=100221, name='高阶强攻认证章', count=10),
            MaterialItem(item_id=100231, name='先行者认证章', count=10),
        ],
        user_owns_materials={100211: 13, 100221: 16, 100231: 7},
    )
    summary = calc.aggregate_and_plan([r], PlannerOptions(synthesis_mode=SynthesisMode.CONSERVATIVE_UP))
    assert summary.charge_plan_entries == []
    cert_lines = {m.name: m for m in summary.material_lines}
    assert cert_lines['先行者认证章'].synthesized == 3
    assert cert_lines['先行者认证章'].lack == 0


def test_exp_family_merges_green_blue_purple_inventory() -> None:
    """经验书统一折算 EXP，自动把背包里的绿/蓝记录纳入抵扣。"""
    calc = CultivateCalculator()
    # 需 300 紫记录 = 900,000 EXP；持有 200 紫(600k) + 300 蓝(180k) + 1200 绿(120k) = 900,000 EXP -> 刚好 0 缺口
    r = AvatarCalcResponse(
        avatar_id=1011,
        avatar_consume=[MaterialItem(item_id=300003, name='资深调查员记录', count=300)],
        user_owns_materials={300001: 1200, 300002: 300, 300003: 200},
    )
    summary = calc.aggregate_and_plan([r], PlannerOptions())
    assert summary.charge_plan_entries == []


def test_notorious_hunt_free_vs_deep_pursuit() -> None:
    """周本材料默认仅进恶名狩猎计划；勾选深度追猎后溢出部分才进体力计划。"""
    calc = CultivateCalculator()
    r = AvatarCalcResponse(
        avatar_id=1301,
        skill_consume=[
            MaterialItem(item_id=110501, name='浊纹晶质', count=9),
            MaterialItem(item_id=100941, name='「仓鼠笼」访问器', count=2),
        ],
        user_owns_materials={110501: 2, 100941: 1},
    )
    # 缺 7 个周本材料 + 1 个仓鼠笼
    no_deep = calc.aggregate_and_plan([r], PlannerOptions(allow_deep_pursuit=False))
    assert len(no_deep.notorious_hunt_entries) == 1
    assert no_deep.notorious_hunt_entries[0].mission_type_name == '魇缚者·叶释渊'
    assert no_deep.notorious_hunt_entries[0].plan_times == 7
    assert no_deep.charge_plan_entries == []
    assert len(no_deep.special_materials) == 1
    assert no_deep.special_materials[0].lack == 1

    with_deep = calc.aggregate_and_plan(
        [r],
        PlannerOptions(allow_deep_pursuit=True, weekly_free_hunt_quota=3),
    )
    assert len(with_deep.notorious_hunt_entries) == 1
    assert len(with_deep.charge_plan_entries) == 1
    deep_entry = with_deep.charge_plan_entries[0]
    assert deep_entry.category_name == '恶名狩猎'
    assert deep_entry.mission_type_name == '魇缚者·叶释渊'
    assert deep_entry.plan_times == 4  # 7 - 3 免费
    assert deep_entry.total_stamina == 240


def test_drop_rate_conservative_vs_expected() -> None:
    """保守下界换算所需卡数 >= 期望中值。"""
    calc = CultivateCalculator()
    r = AvatarCalcResponse(
        avatar_id=1011,
        avatar_consume=[MaterialItem(item_id=100231, name='先行者认证章', count=30)],
        user_owns_materials={},
    )
    exp_sum = calc.aggregate_and_plan([r], PlannerOptions(drop_rate_mode=DropRateMode.EXPECTED))
    con_sum = calc.aggregate_and_plan([r], PlannerOptions(drop_rate_mode=DropRateMode.CONSERVATIVE))
    # 30 / 1.5 = 20 卡(400电量) vs ceil(30 / 1.3333) = 23 卡(460电量)
    assert exp_sum.total_stamina == 400
    assert con_sum.total_stamina == 460


def test_shortfall_items_and_total_cards_populated_across_categories() -> None:
    """校验经验、三阶材料、丁尼、高维数据、恶名狩猎与深度追猎均填充结构化 shortfall_items 与 total_cards。"""
    calc = CultivateCalculator()
    resp = AvatarCalcResponse(
        avatar_id=1091,
        avatar_consume=[
            MaterialItem(item_id=300003, name='资深调查员记录', count=100),  # 300,000 EXP
            MaterialItem(item_id=10, name='丁尼', count=300_000),
            MaterialItem(item_id=100211, name='初阶强攻认证章', count=4),
            MaterialItem(item_id=100221, name='高阶强攻认证章', count=32),
            MaterialItem(item_id=100231, name='先行者认证章', count=30),
        ],
        skill_consume=[
            MaterialItem(item_id=100112, name='基础引燃芯片', count=25),
            MaterialItem(item_id=100122, name='进阶引燃芯片', count=75),
            MaterialItem(item_id=100132, name='特化引燃芯片', count=250),
            MaterialItem(item_id=110016, name='高维数据：拟造核心', count=60),
            MaterialItem(item_id=110501, name='浊纹晶质', count=9),
        ],
        weapon_consume=[
            MaterialItem(item_id=301003, name='音擎能源模块', count=50),
        ],
        user_owns_materials={
            300003: 20,   # 缺 80 个资深调查员记录 (240,000 EXP)
            10: 50_000,   # 缺 250,000 丁尼 -> 10 卡
            100112: 1,    # 缺 24 绿引燃芯片
            110501: 2,    # 缺 7 周本 -> 免费 7 场 + 深度追猎 4 场
        },
    )
    summary = calc.aggregate_and_plan(
        [resp],
        PlannerOptions(allow_deep_pursuit=True, weekly_free_hunt_quota=3),
    )

    # 1. 代理人经验
    exp_entries = [e for e in summary.charge_plan_entries if e.mission_name == '调查专项']
    assert len(exp_entries) >= 1
    assert exp_entries[0].total_cards > 0
    assert len(exp_entries[0].shortfall_items) == 1
    assert exp_entries[0].shortfall_items[0].name == '资深调查员记录'
    assert exp_entries[0].shortfall_items[0].lack == 80
    assert exp_entries[0].shortfall_items[0].tier == 3
    assert 'EXP' in exp_entries[0].shortfall_items[0].unit

    # 2. 音擎经验
    wp_exp_entries = [e for e in summary.charge_plan_entries if e.mission_name == '音擎专项']
    assert len(wp_exp_entries) >= 1
    assert wp_exp_entries[0].shortfall_items[0].name == '音擎能源模块'
    assert wp_exp_entries[0].shortfall_items[0].lack == 50

    # 3. 丁尼（250,000 丁尼 = 10 卡；默认每日 240 自动拆为 2×4卡 + 1×2卡）
    denny_entries = [e for e in summary.charge_plan_entries if e.mission_name == '赏金专项']
    assert [(e.plan_times, e.card_num) for e in denny_entries] == [(2, '4'), (1, '2')]
    assert denny_entries[0].total_cards == 10
    assert [(i.name, i.lack, i.tier) for i in denny_entries[0].shortfall_items] == [('丁尼', 250_000, 0)]

    # 4. 三阶技能芯片（拆卡多条均携带完整 3 阶结构化缺口）
    fire_entries = [e for e in summary.charge_plan_entries if e.mission_name == '升温测试']
    assert len(fire_entries) >= 1
    for entry in fire_entries:
        assert entry.total_cards > 0
        assert [(i.name, i.lack, i.tier) for i in entry.shortfall_items] == [
            ('基础引燃芯片', 24, 1),
            ('进阶引燃芯片', 75, 2),
            ('特化引燃芯片', 250, 3),
        ]

    # 5. 高维数据
    expert_entries = [e for e in summary.charge_plan_entries if e.category_name == '专业挑战室']
    assert len(expert_entries) == 1
    assert expert_entries[0].total_cards == 0
    assert [(i.name, i.lack, i.tier, i.unit) for i in expert_entries[0].shortfall_items] == [
        ('高维数据：拟造核心', 60, 0, '5个/场')
    ]

    # 6. 恶名狩猎（每周免费 + 深度追猎）
    assert len(summary.notorious_hunt_entries) == 1
    nh_item = summary.notorious_hunt_entries[0].shortfall_items[0]
    assert (nh_item.name, nh_item.lack, nh_item.tier, nh_item.unit) == ('浊纹晶质', 7, 0, '1个/场')

    deep_entries = [e for e in summary.charge_plan_entries if e.category_name == '恶名狩猎']
    assert len(deep_entries) == 1
    deep_item = deep_entries[0].shortfall_items[0]
    assert deep_item.name == '浊纹晶质'
    assert deep_item.lack == 4
    assert '7' in deep_item.unit and '3' in deep_item.unit


def test_aggregate_multi_boss_shares_single_weekly_free_quota() -> None:
    """合并总算模式下，多周本首领共享同一份每周免费额度，不再按首领重复扣减。"""
    calc = CultivateCalculator()
    resp = AvatarCalcResponse(
        avatar_id=1091,
        skill_consume=[
            MaterialItem(item_id=110501, name='浊纹晶质', count=5),  # 魇缚者·叶释渊
            MaterialItem(item_id=110502, name='腥风之握', count=6),  # 初生死路屠夫（排序靠前）
        ],
        user_owns_materials={},
    )
    summary = calc.aggregate_and_plan(
        [resp],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.AGGREGATE,
            allow_deep_pursuit=True,
            weekly_free_hunt_quota=3,
        ),
    )
    deep_entries = [e for e in summary.charge_plan_entries if e.category_name == '恶名狩猎']
    assert [(e.mission_type_name, e.plan_times) for e in deep_entries] == [
        ('初生死路屠夫', 3),  # 6 - 3 免费 = 3
        ('魇缚者·叶释渊', 5),  # 免费额度已用尽，5 - 0 = 5
    ]
    assert sum(e.plan_times for e in deep_entries) == 8

    # 跨首领部分扣减：首领 1 仅缺 2 次，剩余 1 次免费流转给首领 2
    resp_partial = AvatarCalcResponse(
        avatar_id=1091,
        skill_consume=[
            MaterialItem(item_id=110502, name='腥风之握', count=2),
            MaterialItem(item_id=110501, name='浊纹晶质', count=5),
        ],
        user_owns_materials={},
    )
    partial_summary = calc.aggregate_and_plan(
        [resp_partial],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.AGGREGATE,
            deep_pursuit_scope=DeepPursuitScope.ALL_AGENTS,
            weekly_free_hunt_quota=3,
        ),
    )
    deep_partial = [e for e in partial_summary.charge_plan_entries if e.category_name == '恶名狩猎']
    assert [(e.mission_type_name, e.plan_times) for e in deep_partial] == [('魇缚者·叶释渊', 4)]

    # 合并总算模式下若误传 FIRST_AGENT，应安全降级为 DISABLED 不越权消耗体力
    downgraded = calc.aggregate_and_plan(
        [resp],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.AGGREGATE,
            deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
            weekly_free_hunt_quota=3,
        ),
    )
    assert [e for e in downgraded.charge_plan_entries if e.category_name == '恶名狩猎'] == []


def test_sequential_agent_ordering_and_per_stage_card_split() -> None:
    """按代理人顺位模式严格按 A -> C 分段拆卡，不提前合并后位角色的同名芯片副本。"""
    calc = CultivateCalculator()
    # A(星见雅) 缺 5 紫冰结芯片(ceil(5 / (11/6))=3卡) + 高维数据 10(2场)
    # C(艾莲) 缺 7 紫冰结芯片(含余料后仍归属阶段 2 独立拆卡)
    r_a = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='星见雅',
        skill_consume=[
            MaterialItem(item_id=100133, name='特化冰结芯片', count=5),
            MaterialItem(item_id=110012, name='高维数据：蚀梦残铁', count=10),
        ],
        user_owns_materials={},
    )
    r_c = AvatarCalcResponse(
        avatar_id=1191,
        avatar_name='艾莲',
        skill_consume=[
            MaterialItem(item_id=100133, name='特化冰结芯片', count=7),
        ],
        user_owns_materials={},
    )
    opts_seq = PlannerOptions(
        schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
        drop_rate_mode=DropRateMode.EXPECTED,
    )
    summary = calc.aggregate_and_plan([r_a, r_c], opts_seq)
    assert summary.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT

    # 阶段 1 全部为星见雅，阶段 2 全部为艾莲；同名冰结测试独立分段，不把 C 提前合入 A
    assert [(e.stage_order, e.stage_key, e.mission_name or e.mission_type_name, e.card_num, e.plan_times) for e in summary.charge_plan_entries] == [
        (1, 'agent:1091', '秽蚀·狛野真斗', '默认数量', 2),
        (1, 'agent:1091', '冰结测试', '3', 1),
        (2, 'agent:1191', '冰结测试', '4', 1),
    ]
    assert summary.charge_plan_entries[0].stage_label == '#1 星见雅'
    assert summary.charge_plan_entries[2].stage_label == '#2 艾莲'

    # 总卡数 3 + 4 = 7，与合并总算 ceil(12 / (11/6)) = 7 完全守恒
    agg_summary = calc.aggregate_and_plan([r_a, r_c], PlannerOptions(schedule_mode=PlanScheduleMode.AGGREGATE))
    assert summary.total_stamina == agg_summary.total_stamina
    assert [(m.name, m.need, m.owned, m.lack) for m in summary.material_lines] == [
        (m.name, m.need, m.owned, m.lack) for m in agg_summary.material_lines
    ]

    assert len(summary.agent_stages) == 2
    assert summary.agent_stages[0].total_stamina == 140
    assert summary.agent_stages[0].cumulative_stamina == 140
    assert summary.agent_stages[1].total_stamina == 80
    assert summary.agent_stages[1].cumulative_stamina == 220


def test_sequential_tiered_conservative_lazy_min_synthesis_preserves_low_tier_and_mod3() -> None:
    """保守单向 3 合 1 串行扣减：按需最小合成，不毁坏后位所需低阶材料，且保留 mod 3 余数。"""
    calc = CultivateCalculator()
    # 场景 1：背包 10 绿 20 蓝 0 紫；A 仅需 2 紫（耗 6 蓝，留 10 绿 14 蓝）；C 需 5 绿 15 蓝（耗 5 绿 14 蓝 + 3 绿合 1 蓝）-> 均不缺
    r_a = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='代理人A',
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=2)],
        user_owns_materials={100113: 10, 100123: 20, 100133: 0},
    )
    r_c = AvatarCalcResponse(
        avatar_id=1191,
        avatar_name='代理人C',
        skill_consume=[
            MaterialItem(item_id=100113, name='基础冰结芯片', count=5),
            MaterialItem(item_id=100123, name='进阶冰结芯片', count=15),
        ],
        user_owns_materials={100113: 10, 100123: 20, 100133: 0},
    )
    summary1 = calc.aggregate_and_plan(
        [r_a, r_c],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            synthesis_mode=SynthesisMode.CONSERVATIVE_UP,
        ),
    )
    assert summary1.charge_plan_entries == []
    assert all(stage.already_fulfilled for stage in summary1.agent_stages)

    # 场景 2：背包 4 绿 2 蓝 0 紫；A 需 1 紫（耗 2 蓝 + 3 绿，严格保留 1 绿）；C 需 1 绿 -> 均不缺
    r_a2 = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='代理人A',
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=1)],
        user_owns_materials={100113: 4, 100123: 2, 100133: 0},
    )
    r_c2 = AvatarCalcResponse(
        avatar_id=1191,
        avatar_name='代理人C',
        skill_consume=[MaterialItem(item_id=100113, name='基础冰结芯片', count=1)],
        user_owns_materials={100113: 4, 100123: 2, 100133: 0},
    )
    summary2 = calc.aggregate_and_plan(
        [r_a2, r_c2],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            synthesis_mode=SynthesisMode.CONSERVATIVE_UP,
        ),
    )
    assert summary2.charge_plan_entries == []


def test_sequential_tiered_bidirectional_integer_conservation() -> None:
    """双向折算串行模式使用精确整数绿等效扣减，总电量与合并模式严格守恒。"""
    calc = CultivateCalculator()
    r_a = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='代理人A',
        skill_consume=[
            MaterialItem(item_id=100113, name='基础冰结芯片', count=10),
            MaterialItem(item_id=100133, name='特化冰结芯片', count=5),
        ],
        user_owns_materials={100113: 0, 100123: 0, 100133: 20},
    )
    r_c = AvatarCalcResponse(
        avatar_id=1191,
        avatar_name='代理人C',
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=20)],
        user_owns_materials={100113: 0, 100123: 0, 100133: 20},
    )
    agg = calc.aggregate_and_plan(
        [r_a, r_c],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.AGGREGATE,
            synthesis_mode=SynthesisMode.BIDIRECTIONAL,
        ),
    )
    seq = calc.aggregate_and_plan(
        [r_a, r_c],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            synthesis_mode=SynthesisMode.BIDIRECTIONAL,
        ),
    )
    assert seq.total_stamina == agg.total_stamina
    assert seq.agent_stages[0].already_fulfilled is True
    assert seq.agent_stages[1].already_fulfilled is False


def test_sequential_farm_surplus_carryover_conserves_total_stamina_across_10_agents() -> None:
    """10 代理人共享高维/芯片/经验/丁尼时，独立刷本余料池结转确保总电量与合并总算严格守恒，且不污染真实库存展示。"""
    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1000 + i,
            avatar_name=f'代理人{i}',
            avatar_consume=[
                MaterialItem(item_id=300003, name='资深调查员记录', count=7),  # 21,000 EXP
                MaterialItem(item_id=10, name='丁尼', count=30_000),
            ],
            skill_consume=[
                MaterialItem(item_id=110001, name='高维数据：凶刑讣告', count=3),
                MaterialItem(item_id=100133, name='特化冰结芯片', count=2),
            ],
            user_owns_materials={10: 10_000, 110001: 1, 100133: 1, 300003: 2},
        )
        for i in range(1, 11)
    ]
    for drop_mode in (DropRateMode.EXPECTED, DropRateMode.CONSERVATIVE):
        for common_prio in (
            CommonResourcePriority.FOLLOW_AGENT,
            CommonResourcePriority.DENNY_GLOBAL_LAST,
            CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST,
        ):
            agg = calc.aggregate_and_plan(
                responses,
                PlannerOptions(
                    schedule_mode=PlanScheduleMode.AGGREGATE,
                    drop_rate_mode=drop_mode,
                ),
            )
            seq = calc.aggregate_and_plan(
                responses,
                PlannerOptions(
                    schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
                    drop_rate_mode=drop_mode,
                    common_resource_priority=common_prio,
                ),
            )
            assert seq.total_stamina == agg.total_stamina
            # 真实背包 owned 展示未被虚拟刷本余料污染
            owned_by_name = {m.name: m.owned for m in seq.material_lines}
            assert owned_by_name['丁尼'] == 10_000
            assert owned_by_name['高维数据：凶刑讣告'] == 1
            assert owned_by_name['特化冰结芯片'] == 1


def test_sequential_common_resource_priority_modes_and_deferred_conservation() -> None:
    """校验三种基础资源沉底策略及各阶段 deferred_*_lack 与全局沉底缺口的严格守恒。"""
    calc = CultivateCalculator()
    # 3 人各需 400k 丁尼（总 1,200k，库存 500k -> 全局缺 700k）、80 紫书=240k EXP（总 720k，库存 100 紫书=300k -> 全局缺 420k EXP）
    responses = [
        AvatarCalcResponse(
            avatar_id=1010 + i,
            avatar_name=name,
            avatar_consume=[
                MaterialItem(item_id=10, name='丁尼', count=400_000),
                MaterialItem(item_id=300003, name='资深调查员记录', count=80),
                MaterialItem(item_id=100231, name='先行者认证章', count=3),
            ],
            user_owns_materials={10: 500_000, 300003: 100},
        )
        for i, name in enumerate(('星见雅', '仪玄', '猫又'))
    ]

    # 1) 仅丁尼全局沉底（默认）
    denny_last = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_GLOBAL_LAST,
        ),
    )
    denny_entries = [e for e in denny_last.charge_plan_entries if e.mission_name == '赏金专项']
    assert all(
        e.stage_order == 9999 and e.stage_key == 'deferred_common' and e.stage_label == '全局沉底 · 丁尼'
        for e in denny_entries
    )
    assert [s.deferred_denny_lack for s in denny_last.agent_stages] == [0, 300_000, 400_000]
    assert sum(s.deferred_denny_lack for s in denny_last.agent_stages) == 700_000
    assert all(s.deferred_agent_exp_lack == 0 for s in denny_last.agent_stages)
    exp_entries_inline = [e for e in denny_last.charge_plan_entries if e.mission_name == '调查专项']
    assert all(e.stage_order < 9999 for e in exp_entries_inline)

    # 2) 丁尼与经验书全局沉底
    both_last = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST,
        ),
    )
    deferred_entries = [e for e in both_last.charge_plan_entries if e.stage_order == 9999]
    assert {e.mission_name for e in deferred_entries} == {'赏金专项', '调查专项'}
    assert all(e.stage_label == '全局沉底 · 丁尼与经验' for e in deferred_entries)
    assert sum(s.deferred_denny_lack for s in both_last.agent_stages) == 700_000
    assert [s.deferred_agent_exp_lack for s in both_last.agent_stages] == [0, 180_000, 240_000]
    assert sum(s.deferred_agent_exp_lack for s in both_last.agent_stages) == 420_000

    # 3) 跟随代理人（角色内沉底）
    follow = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.FOLLOW_AGENT,
        ),
    )
    assert all(e.stage_order < 9999 for e in follow.charge_plan_entries)
    assert all(s.deferred_denny_lack == 0 and s.deferred_agent_exp_lack == 0 for s in follow.agent_stages)
    # 三种沉底策略总电量严格守恒
    assert denny_last.total_stamina == both_last.total_stamina == follow.total_stamina

    # 4) 关闭 include_denny 时，不生成全局沉底丁尼，且各阶段 deferred_denny_lack 为 0
    no_denny = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_GLOBAL_LAST,
            include_denny=False,
        ),
    )
    assert [e for e in no_denny.charge_plan_entries if e.mission_name == '赏金专项'] == []
    assert all(s.deferred_denny_lack == 0 for s in no_denny.agent_stages)


def test_sequential_notorious_hunt_and_deep_pursuit_scopes() -> None:
    """校验顺位模式周本分段排程及 DeepPursuitScope 三态边界（含首位已达标顺延与周本缺口为 0 不越级）。"""
    calc = CultivateCalculator()
    # A(Boss1×4) -> C(Boss2×6) -> B(Boss1×5)
    r_a = AvatarCalcResponse(
        avatar_id=101,
        avatar_name='代理人A',
        skill_consume=[MaterialItem(item_id=110501, name='浊纹晶质', count=4)],
        user_owns_materials={},
    )
    r_c = AvatarCalcResponse(
        avatar_id=102,
        avatar_name='代理人C',
        skill_consume=[MaterialItem(item_id=110502, name='腥风之握', count=6)],
        user_owns_materials={},
    )
    r_b = AvatarCalcResponse(
        avatar_id=103,
        avatar_name='代理人B',
        skill_consume=[MaterialItem(item_id=110501, name='浊纹晶质', count=5)],
        user_owns_materials={},
    )

    # 1) 恶名狩猎必须严格按 A -> C -> B 分段输出，不可把 B 的同首领提前并入 A
    first_only = calc.aggregate_and_plan(
        [r_a, r_c, r_b],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
            weekly_free_hunt_quota=3,
        ),
    )
    assert [(e.stage_order, e.mission_type_name, e.plan_times) for e in first_only.notorious_hunt_entries] == [
        (1, '魇缚者·叶释渊', 4),
        (2, '初生死路屠夫', 6),
        (3, '魇缚者·叶释渊', 5),
    ]
    # 仅首位 A 开启深度追猎：4 - 3 免费 = 1 场；C 与 B 均不生成深度追猎
    deep_first = [e for e in first_only.charge_plan_entries if e.category_name == '恶名狩猎']
    assert [(e.stage_order, e.mission_type_name, e.plan_times) for e in deep_first] == [
        (1, '魇缚者·叶释渊', 1),
    ]

    # 2) ALL_AGENTS：共享 3 次免费，总深度追猎 = (4+6+5)-3 = 12 场
    all_agents = calc.aggregate_and_plan(
        [r_a, r_c, r_b],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            deep_pursuit_scope=DeepPursuitScope.ALL_AGENTS,
            weekly_free_hunt_quota=3,
        ),
    )
    deep_all = [e for e in all_agents.charge_plan_entries if e.category_name == '恶名狩猎']
    assert [(e.stage_order, e.mission_type_name, e.plan_times) for e in deep_all] == [
        (1, '魇缚者·叶释渊', 1),
        (2, '初生死路屠夫', 6),
        (3, '魇缚者·叶释渊', 5),
    ]

    # 3) 首位待培养代理人仍在刷芯片但周本缺口为 0：不可越级为后位开启深度追猎
    r_a_chip_only = AvatarCalcResponse(
        avatar_id=101,
        avatar_name='代理人A',
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=10)],
        user_owns_materials={},
    )
    no_spill = calc.aggregate_and_plan(
        [r_a_chip_only, r_c],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
            weekly_free_hunt_quota=3,
        ),
    )
    assert no_spill.agent_stages[0].already_fulfilled is False
    assert [e for e in no_spill.charge_plan_entries if e.category_name == '恶名狩猎'] == []

    # 4) 首位代理人已完全达标（库存已满足所有需求）：首位资格自然顺延至 C
    r_a_done = AvatarCalcResponse(
        avatar_id=101,
        avatar_name='代理人A',
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=5)],
        user_owns_materials={100133: 10},
    )
    rollover = calc.aggregate_and_plan(
        [r_a_done, r_c, r_b],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
            weekly_free_hunt_quota=3,
        ),
    )
    assert rollover.agent_stages[0].already_fulfilled is True
    assert rollover.agent_stages[1].already_fulfilled is False
    deep_rollover = [e for e in rollover.charge_plan_entries if e.category_name == '恶名狩猎']
    assert [(e.stage_order, e.mission_type_name, e.plan_times) for e in deep_rollover] == [
        (2, '初生死路屠夫', 3),  # C 独享 3 次免费，剩余 3 场深度追猎；B 不开启
    ]



# ─── 按养成阶段（agent_phase）验收 A01–A06 与旧模式基线回归 ──────────────


def _legacy_baseline_snapshot() -> CultivateSnapshot:
    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-01T10:00:00Z',
            'avatars': [
                {
                    'avatar_id': 1371, 'name': '仪玄', 'rarity': 'S', 'element_type': 203, 'profession': 6,
                    'unlocked': True, 'level': 50, 'promotes': 5, 'rank': 0,
                    'skills': {0: 9, 1: 9, 2: 9, 3: 9, 6: 9, 5: 5},
                    'signature_weapon_id': 14137,
                },
                {
                    'avatar_id': 1021, 'name': '猫又', 'rarity': 'S', 'element_type': 200, 'profession': 1,
                    'unlocked': True, 'level': 40, 'promotes': 4, 'rank': 0,
                    'skills': {0: 7, 1: 7, 2: 7, 3: 7, 6: 7, 5: 4},
                    'equipped_weapon': {
                        'weapon_id': 13004, 'name': '星徽引擎', 'rarity': 'A', 'profession': 1, 'level': 40,
                    },
                },
                {
                    'avatar_id': 1031, 'name': '妮可', 'rarity': 'A', 'element_type': 205, 'profession': 4,
                    'unlocked': True, 'level': 60, 'promotes': 6, 'rank': 6,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                    'signature_weapon_id': 13103,
                    'equipped_weapon': {
                        'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4, 'level': 0,
                    },
                },
            ],
            'weapons': [
                {
                    'weapon_id': 14137, 'name': '青溟鸟笼', 'rarity': 'S', 'profession': 6,
                    'owned': [{'level': 10, 'promotes': 0}, {'level': 40, 'promotes': 3}],
                },
                {
                    'weapon_id': 13004, 'name': '星徽引擎', 'rarity': 'A', 'profession': 1,
                    'owned': [{'level': 40, 'promotes': 3}],
                },
                {
                    'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4,
                    'owned': [{'level': 0, 'promotes': 0}, {'level': 60, 'promotes': 5}],
                },
            ],
            'inventory': {'10': 120000, '300003': 40, '301003': 30},
            'inventory_by_name': {
                '丁尼': 120000, '资深调查员记录': 40, '音擎能源模块': 30,
                '初阶命破认证章': 2, '高阶命破认证章': 4, '掌控者认证章': 1,
                '基础物理芯片': 3, '进阶物理芯片': 6, '特化物理芯片': 2,
                '基础以太芯片': 2, '进阶以太芯片': 4, '特化以太芯片': 1,
                '基础冰结芯片': 1,
            },
            'avatar_materials': {
                '1371': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
                '1021': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
                '1031': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
            },
        }
    )


def _legacy_baseline_targets() -> list[CultivateTarget]:
    return [
        CultivateTarget(avatar_id=1371, avatar_name='仪玄', target_level=60, include_weapon=True),
        CultivateTarget(avatar_id=1021, avatar_name='猫又', target_level=60, include_weapon=True),
        CultivateTarget(avatar_id=1031, avatar_name='妮可', target_level=60, include_weapon=True),
    ]


def _dump_legacy_summary(summary) -> dict:
    def entry_dict(entry) -> dict:
        return {
            'target_plan': entry.target_plan, 'category_name': entry.category_name,
            'mission_type_name': entry.mission_type_name, 'mission_name': entry.mission_name,
            'plan_times': entry.plan_times, 'card_num': entry.card_num,
            'stamina_per_run': entry.stamina_per_run, 'total_stamina': entry.total_stamina,
            'total_cards': entry.total_cards, 'priority': entry.priority,
            'stage_order': entry.stage_order, 'stage_key': entry.stage_key, 'stage_label': entry.stage_label,
            'avatar_id': entry.avatar_id, 'avatar_name': entry.avatar_name,
            'material_label': entry.material_label, 'lack_summary': entry.lack_summary,
        }

    return {
        'schedule_mode': summary.schedule_mode.value,
        'total_stamina': summary.total_stamina,
        'estimated_days': summary.estimated_days,
        'material_lines': [
            [m.item_id, m.name, m.category, m.need, m.owned, m.synthesized, m.lack, m.tier, m.family_key]
            for m in summary.material_lines
        ],
        'charge_plan_entries': [entry_dict(x) for x in summary.charge_plan_entries],
        'notorious_hunt_entries': [entry_dict(x) for x in summary.notorious_hunt_entries],
        'agent_stages': [
            [s.order, s.stage_key, s.avatar_id, s.avatar_name, s.total_stamina, s.estimated_days,
             s.cumulative_stamina, s.cumulative_days, s.deferred_denny_lack, s.deferred_agent_exp_lack,
             s.deferred_weapon_exp_lack, s.already_fulfilled, s.hard_material_fulfilled]
            for s in summary.agent_stages
        ],
        'warnings': list(summary.warnings),
        'special_materials': [[m.name, m.lack] for m in summary.special_materials],
        'unmapped_materials': [[m.name, m.lack] for m in summary.unmapped_materials],
    }


def test_legacy_schedule_modes_match_frozen_baseline() -> None:
    """A12 回归：合并总算与按代理人顺位的 5 组旧选项输出与固化基线逐字段一致。"""
    fixture = Path(__file__).resolve().parent / 'fixtures' / 'legacy_schedule_baseline.json'
    expected = json.loads(fixture.read_text(encoding='utf-8'))
    snap = _legacy_baseline_snapshot()
    targets = _legacy_baseline_targets()
    cases = {
        'aggregate_default': PlannerOptions(schedule_mode=PlanScheduleMode.AGGREGATE),
        'aggregate_bidir_conservative': PlannerOptions(
            schedule_mode=PlanScheduleMode.AGGREGATE,
            synthesis_mode=SynthesisMode.BIDIRECTIONAL,
            drop_rate_mode=DropRateMode.CONSERVATIVE,
            card_split_strategy=CardSplitStrategy.FIXED_4,
        ),
        'sequential_denny_last': PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_GLOBAL_LAST,
        ),
        'sequential_denny_exp_last': PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.DENNY_AND_EXP_GLOBAL_LAST,
            deep_pursuit_scope=DeepPursuitScope.ALL_AGENTS,
        ),
        'sequential_follow_agent': PlannerOptions(
            schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
            common_resource_priority=CommonResourcePriority.FOLLOW_AGENT,
            card_split_strategy=CardSplitStrategy.FIXED_3,
        ),
    }
    for name, opts in cases.items():
        summary = plan_from_snapshot(snap, targets, options=opts)
        assert _dump_legacy_summary(summary) == expected[name], f'旧模式基线出现漂移：{name}'


def _phase_example_snapshot() -> CultivateSnapshot:
    """第 1 节三人样例：甲(仪玄) 40→60、乙(猫又) 30→50、丙(妮可) 60 级仅补核心技。"""
    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-01T10:00:00Z',
            'avatars': [
                {
                    'avatar_id': 1371, 'name': '仪玄', 'rarity': 'S', 'element_type': 203, 'profession': 6,
                    'unlocked': True, 'level': 40, 'promotes': 4, 'rank': 0,
                    'skills': {0: 7, 1: 7, 2: 7, 3: 7, 6: 7, 5: 4},
                    'signature_weapon_id': 14137,
                },
                {
                    'avatar_id': 1021, 'name': '猫又', 'rarity': 'S', 'element_type': 200, 'profession': 1,
                    'unlocked': True, 'level': 30, 'promotes': 3, 'rank': 0,
                    'skills': {0: 7, 1: 7, 2: 7, 3: 7, 6: 7, 5: 4},
                    'equipped_weapon': {
                        'weapon_id': 13004, 'name': '星徽引擎', 'rarity': 'A', 'profession': 1,
                        'level': 30, 'promotes': 2,
                    },
                },
                {
                    'avatar_id': 1031, 'name': '妮可', 'rarity': 'A', 'element_type': 205, 'profession': 4,
                    'unlocked': True, 'level': 60, 'promotes': 6, 'rank': 6,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 6, 5: 7},
                    'signature_weapon_id': 13103,
                    'equipped_weapon': {
                        'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4,
                        'level': 60, 'promotes': 5,
                    },
                },
            ],
            'weapons': [
                {
                    'weapon_id': 14137, 'name': '青溟鸟笼', 'rarity': 'S', 'profession': 6,
                    'owned': [{'level': 10, 'promotes': 0}],
                },
                {
                    'weapon_id': 13004, 'name': '星徽引擎', 'rarity': 'A', 'profession': 1,
                    'owned': [{'level': 30, 'promotes': 2}],
                },
                {
                    'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4,
                    'owned': [{'level': 60, 'promotes': 5}],
                },
            ],
            'inventory': {'10': 120000},
            'inventory_by_name': {'丁尼': 120000},
            'avatar_materials': {
                '1371': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
                '1021': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
                '1031': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
            },
        }
    )


def _phase_example_targets() -> list[CultivateTarget]:
    return [
        CultivateTarget(avatar_id=1371, avatar_name='仪玄', target_level=60, include_weapon=True),
        CultivateTarget(avatar_id=1021, avatar_name='猫又', target_level=50, include_weapon=True),
        CultivateTarget(avatar_id=1031, avatar_name='妮可', target_level=60, include_weapon=True),
    ]


def _phase_result_snapshot(summary) -> dict:
    return {
        'stages': [
            (
                s.order, s.stage_key, s.stage_label, s.avatar_id, s.agent_count, s.total_stamina,
                s.cumulative_stamina, s.already_fulfilled, s.hard_material_fulfilled,
                list(s.missing_agents), s.unplanned_note,
            )
            for s in summary.agent_stages
        ],
        'charge': [
            (
                e.stage_key, e.stage_order, e.category_name, e.mission_type_name, e.mission_name,
                e.card_num, e.plan_times, e.total_stamina, e.total_cards, e.material_label,
            )
            for e in summary.charge_plan_entries
        ],
        'hunt': [
            (e.stage_key, e.stage_order, e.mission_type_name, e.plan_times)
            for e in summary.notorious_hunt_entries
        ],
        'material_lines': [
            (m.item_id, m.name, m.category, m.need, m.owned, m.synthesized, m.lack)
            for m in summary.material_lines
        ],
        'total_stamina': summary.total_stamina,
        'estimated_days': summary.estimated_days,
        'warnings': list(summary.warnings),
    }


def test_phase_schedule_three_agent_example_follows_priority_order() -> None:
    """A01：阶段为主序、阶段内按角色顺位逐个完成；阶段汇总正确，换序后角色段顺序与分配随顺位变化。"""
    snap = _phase_example_snapshot()
    targets = _phase_example_targets()
    opts = PlannerOptions(schedule_mode=PlanScheduleMode.PHASE)

    forward = plan_from_snapshot(snap, targets, options=opts)
    reverse = plan_from_snapshot(snap, list(reversed(targets)), options=opts)

    assert [s.stage_key for s in forward.agent_stages] == [
        'phase:avatar', 'phase:skill', 'phase:weapon',
    ]
    assert [s.order for s in forward.agent_stages] == [1, 2, 3]
    assert [s.stage_label for s in forward.agent_stages] == ['角色等级与突破', '技能与核心', '音擎']
    assert all(s.avatar_id == 0 and s.avatar_name == '' for s in forward.agent_stages)
    # 阶段人数：等级 2（甲、乙），技能 3（三人都有技能/核心需求），音擎 1（仅甲的专武需培养）
    assert [s.agent_count for s in forward.agent_stages] == [2, 3, 1]
    assert [s.total_stamina for s in forward.agent_stages] == [2940, 11100, 1440]
    assert forward.total_stamina == 15480

    # 阶段内按输入顺位（培养顺位）分角色段，段键形如 phase:<key>:agent:<id>
    assert [
        (s.stage_key, s.phase_key, s.order, s.avatar_id, s.total_stamina)
        for s in forward.phase_avatar_stages
    ] == [
        ('phase:avatar:agent:1371', 'phase:avatar', 1, 1371, 1880),
        ('phase:avatar:agent:1021', 'phase:avatar', 2, 1021, 1060),
        ('phase:skill:agent:1371', 'phase:skill', 1, 1371, 3920),
        ('phase:skill:agent:1021', 'phase:skill', 2, 1021, 3900),
        ('phase:skill:agent:1031', 'phase:skill', 3, 1031, 3280),
        ('phase:weapon:agent:1371', 'phase:weapon', 1, 1371, 1440),
    ]
    assert all(e.stage_key.startswith('phase:') and ':agent:' in e.stage_key for e in forward.charge_plan_entries)
    assert [e.stage_order for e in forward.charge_plan_entries] == sorted(
        e.stage_order for e in forward.charge_plan_entries
    )

    # 反转培养顺位：阶段顺序/阶段汇总/总电量不变，阶段内段序与分配随顺位变化
    assert [s.stage_key for s in reverse.agent_stages] == ['phase:avatar', 'phase:skill', 'phase:weapon']
    assert [s.total_stamina for s in reverse.agent_stages] == [2940, 11100, 1440]
    assert reverse.total_stamina == 15480
    assert [(s.phase_key, s.order, s.avatar_id) for s in reverse.phase_avatar_stages] == [
        ('phase:avatar', 1, 1021),
        ('phase:avatar', 2, 1371),
        ('phase:skill', 1, 1031),
        ('phase:skill', 2, 1021),
        ('phase:skill', 3, 1371),
        ('phase:weapon', 1, 1371),
    ]
    assert [s.total_stamina for s in reverse.phase_avatar_stages] != [
        s.total_stamina for s in forward.phase_avatar_stages
    ]
    assert [segment.priority_order for segment in reverse.phase_avatar_stages] == [2, 3, 1, 2, 3, 3]
    assert reverse.phase_avatar_stages[-1].stage_label.startswith('#3 ')

    # 逐人核对：乙按 30→50 计经验、丙 60 级无升级/突破消耗（仅技能与核心）
    avatar_map = {a.avatar_id: a for a in snap.avatars}
    target_map = {t.avatar_id: t for t in targets}
    resp_b, _ = compute_avatar_consume_offline(
        detail=avatar_map[1021],
        target=target_map[1021],
        weapon_catalog=snap.weapon_catalog,
        boss_materials=snap.avatar_materials[1021],
    )
    exp_b = sum(m.count for m in resp_b.avatar_consume if m.name == '资深调查员记录')
    assert exp_b * 3000 == sum(AGENT_LEVEL_EXP[29:49])  # 30→50 级经验，而非 30→60
    resp_c, _ = compute_avatar_consume_offline(
        detail=avatar_map[1031],
        target=target_map[1031],
        weapon_catalog=snap.weapon_catalog,
        boss_materials=snap.avatar_materials[1031],
    )
    assert all(m.count <= 0 for m in resp_c.avatar_consume)
    assert any(m.count > 0 for m in resp_c.skill_consume)


def test_phase_schedule_keeps_role_order_and_carries_surplus_within_skill_phase() -> None:
    """A02：技能阶段内按顺位逐位完成；甲先刷 1 场（得 5 个），余料结转给乙后乙无需再刷，换序则反过来。"""
    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            skill_consume=[MaterialItem(item_id=990001, name='高维数据：蚀梦残铁', count=2)],
        ),
        AvatarCalcResponse(
            avatar_id=1002,
            avatar_name='乙',
            skill_consume=[MaterialItem(item_id=990001, name='高维数据：蚀梦残铁', count=2)],
        ),
    ]
    summary = calc.aggregate_and_plan(
        responses,
        PlannerOptions(schedule_mode=PlanScheduleMode.PHASE),
    )
    skill_stage = summary.agent_stages[1]
    assert skill_stage.stage_key == 'phase:skill'
    assert skill_stage.agent_count == 2
    assert skill_stage.total_stamina == 40  # 1 场 × 40 电量
    assert [(s.stage_key, s.order, s.avatar_id, s.total_stamina) for s in summary.phase_avatar_stages] == [
        ('phase:skill:agent:1001', 1, 1001, 40),
        ('phase:skill:agent:1002', 2, 1002, 0),
    ]
    expert_entries = [e for e in summary.charge_plan_entries if e.category_name == '专业挑战室']
    assert len(expert_entries) == 1
    assert expert_entries[0].stage_key == 'phase:skill:agent:1001'
    assert expert_entries[0].mission_type_name == '秽蚀·狛野真斗'
    assert expert_entries[0].plan_times == 1
    assert summary.total_stamina == 40
    assert [s.agent_count for s in summary.agent_stages] == [0, 2, 0]
    assert summary.agent_stages[0].already_fulfilled is True
    assert summary.agent_stages[2].already_fulfilled is True

    # 交换培养顺位：乙先刷，条目归到乙且总电量不变
    swapped = calc.aggregate_and_plan(
        list(reversed(responses)),
        PlannerOptions(schedule_mode=PlanScheduleMode.PHASE),
    )
    swapped_entries = [e for e in swapped.charge_plan_entries if e.category_name == '专业挑战室']
    assert len(swapped_entries) == 1 and swapped_entries[0].stage_key == 'phase:skill:agent:1002'
    assert [(s.stage_key, s.total_stamina) for s in swapped.phase_avatar_stages] == [
        ('phase:skill:agent:1002', 40),
        ('phase:skill:agent:1001', 0),
    ]
    assert swapped.total_stamina == 40


def _denny_carryover_responses() -> list[AvatarCalcResponse]:
    """第 4.1 节样例：库存 10,000 丁尼；等级 30,000 / 技能 15,000 / 音擎 15,000。"""
    return [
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


def test_phase_denny_carryover_follow_vs_global_last() -> None:
    """A03：丁尼跟随阶段为 1/1/0 卡并结转余料；全局沉底仅末尾 2 卡；两者总电量均为 40。"""
    calc = CultivateCalculator()
    responses = _denny_carryover_responses()

    follow = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_denny_priority=PhaseDennyPriority.FOLLOW_PHASE,
        ),
    )
    denny_entries = [e for e in follow.charge_plan_entries if e.material_label == '丁尼']
    assert [(e.stage_key, e.total_cards, e.plan_times, e.total_stamina) for e in denny_entries] == [
        ('phase:avatar:agent:1001', 1, 1, 20),
        ('phase:skill:agent:1001', 1, 1, 20),
    ]
    assert [(s.stage_key, s.total_stamina) for s in follow.phase_avatar_stages] == [
        ('phase:avatar:agent:1001', 20),
        ('phase:skill:agent:1001', 20),
        ('phase:weapon:agent:1001', 0),
    ]
    assert [s.total_stamina for s in follow.agent_stages] == [20, 20, 0]
    assert follow.agent_stages[2].agent_count == 1  # 音擎仍有丁尼需求，只是已被前序余料满足
    assert follow.total_stamina == 40
    assert follow.estimated_days == round(40 / 240, 1)

    last = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_denny_priority=PhaseDennyPriority.DENNY_GLOBAL_LAST,
        ),
    )
    assert [s.total_stamina for s in last.agent_stages] == [0, 0, 0]
    assert [s.deferred_denny_lack for s in last.agent_stages] == [20_000, 15_000, 15_000]
    deferred = [e for e in last.charge_plan_entries if e.stage_key == 'deferred_common']
    assert len(deferred) == 1
    assert deferred[0].stage_order == 9999
    assert (deferred[0].total_cards, deferred[0].plan_times, deferred[0].total_stamina) == (2, 1, 40)
    assert [e for e in last.charge_plan_entries if e.stage_key != 'deferred_common'] == []
    assert last.total_stamina == 40

    # 每场允许 2 卡时：跟随阶段仍分两场，全局沉底可合为一场
    follow_two = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_denny_priority=PhaseDennyPriority.FOLLOW_PHASE,
            card_split_strategy=CardSplitStrategy.FIXED_2,
        ),
    )
    follow_two_entries = [e for e in follow_two.charge_plan_entries if e.material_label == '丁尼']
    assert [(e.stage_key, e.card_num, e.plan_times) for e in follow_two_entries] == [
        ('phase:avatar:agent:1001', '1', 1),
        ('phase:skill:agent:1001', '1', 1),
    ]
    assert sum(e.plan_times for e in follow_two_entries) == 2
    assert follow_two.total_stamina == 40

    last_two = calc.aggregate_and_plan(
        responses,
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            phase_denny_priority=PhaseDennyPriority.DENNY_GLOBAL_LAST,
            card_split_strategy=CardSplitStrategy.FIXED_2,
        ),
    )
    deferred_two = [e for e in last_two.charge_plan_entries if e.stage_key == 'deferred_common']
    assert [(e.card_num, e.plan_times, e.stage_order) for e in deferred_two] == [('2', 1, 9999)]
    assert last_two.total_stamina == 40


def test_phase_order_and_weapon_boundaries() -> None:
    """A04：调整阶段顺序只改阶段先后与条目归属；音擎材料始终留在音擎阶段；禁用音擎后不产生音擎需求。"""
    calc = CultivateCalculator()
    resp = AvatarCalcResponse(
        avatar_id=1001,
        avatar_name='甲',
        avatar_consume=[MaterialItem(item_id=10, name='丁尼', count=25_000)],
        skill_consume=[MaterialItem(item_id=100133, name='特化冰结芯片', count=2)],
        weapon_consume=[
            MaterialItem(item_id=301003, name='音擎能源模块', count=30),
            MaterialItem(item_id=990201, name='异常组件', count=2),
            MaterialItem(item_id=10, name='丁尼', count=25_000),
        ],
    )
    base_opts = {'schedule_mode': PlanScheduleMode.PHASE}

    default = calc.aggregate_and_plan([resp], PlannerOptions(**base_opts))
    assert [s.stage_key for s in default.agent_stages] == ['phase:avatar', 'phase:skill', 'phase:weapon']
    assert [s.total_stamina for s in default.agent_stages] == [20, 40, 160]
    assert default.total_stamina == 220

    reordered = calc.aggregate_and_plan(
        [resp],
        PlannerOptions(phase_order=PhaseOrder.AVATAR_WEAPON_SKILL, **base_opts),
    )
    assert [s.stage_key for s in reordered.agent_stages] == ['phase:avatar', 'phase:weapon', 'phase:skill']
    assert [s.order for s in reordered.agent_stages] == [1, 2, 3]
    assert [s.total_stamina for s in reordered.agent_stages] == [20, 160, 40]
    assert reordered.total_stamina == default.total_stamina == 220
    assert [e.stage_order for e in reordered.charge_plan_entries] == sorted(
        e.stage_order for e in reordered.charge_plan_entries
    )
    skill_entries = [e for e in reordered.charge_plan_entries if e.stage_key.startswith('phase:skill')]
    assert skill_entries and all(e.stage_order == 3 for e in skill_entries)

    # 阶段顺序六种排列：均按所选顺序输出阶段，总电量不变；技能优先不再被强制等级在前
    assert len(PhaseOrder) == 6
    for order, keys in PHASE_BY_ORDER.items():
        variant = calc.aggregate_and_plan([resp], PlannerOptions(phase_order=order, **base_opts))
        assert [s.stage_key for s in variant.agent_stages] == list(keys)
        assert [s.order for s in variant.agent_stages] == [1, 2, 3]
        assert variant.total_stamina == 220
        assert all(
            e.stage_key.startswith('phase:weapon')
            for e in variant.charge_plan_entries
            if e.material_label == '音擎能源模块'
        )

    skill_first = calc.aggregate_and_plan(
        [resp],
        PlannerOptions(phase_order=PhaseOrder.SKILL_AVATAR_WEAPON, **base_opts),
    )
    assert [s.stage_key for s in skill_first.agent_stages] == [
        'phase:skill', 'phase:avatar', 'phase:weapon',
    ]
    assert [s.total_stamina for s in skill_first.agent_stages] == [40, 20, 160]
    skill_first_skill_entries = [
        e for e in skill_first.charge_plan_entries if e.stage_key.startswith('phase:skill')
    ]
    assert skill_first_skill_entries
    assert all(e.stage_order == 1 for e in skill_first_skill_entries)
    assert [e.stage_order for e in skill_first.charge_plan_entries] == sorted(
        e.stage_order for e in skill_first.charge_plan_entries
    )
    assert [e.stage_key for e in skill_first.notorious_hunt_entries] == []
    assert all(
        e.stage_order == 2
        for e in skill_first.charge_plan_entries
        if e.stage_key.startswith('phase:avatar')
    )

    # 禁用音擎培养（目标 include_weapon=False）：音擎阶段无需求、不产生任何音擎条目
    snap = _phase_example_snapshot()
    no_weapon_targets = [
        dataclasses.replace(t, include_weapon=False) for t in _phase_example_targets()
    ]
    disabled = plan_from_snapshot(
        snap,
        no_weapon_targets,
        options=PlannerOptions(**base_opts),
    )
    weapon_stage = disabled.agent_stages[2]
    assert weapon_stage.stage_key == 'phase:weapon'
    assert weapon_stage.agent_count == 0
    assert weapon_stage.already_fulfilled is True
    assert weapon_stage.total_stamina == 0
    assert [e for e in disabled.charge_plan_entries if e.stage_key.startswith('phase:weapon')] == []
    assert not any(
        '音擎' in (e.mission_type_name or '') or '音擎' in (e.material_label or '')
        for e in disabled.charge_plan_entries
    )
    assert disabled.total_stamina == 14_040


def _aggregate_dungeon_totals(summary) -> dict[tuple[str, str, str | None], tuple[int, int]]:
    """按副本汇总 (实际分配的卡数, 总电量)；阶段逐角色分段可能把尾场拆成两场，故不比较场次。"""
    totals: dict[tuple[str, str, str | None], list[int]] = defaultdict(lambda: [0, 0])
    for entry in summary.charge_plan_entries:
        key = (entry.category_name, entry.mission_type_name, entry.mission_name)
        totals[key][0] += int(entry.card_num) * entry.plan_times if entry.card_num.isdigit() else 0
        totals[key][1] += entry.total_stamina
    return {key: tuple(vals) for key, vals in totals.items()}


def test_phase_denny_global_last_matches_aggregate_across_all_strategies() -> None:
    """A05：覆盖全部合成/掉落/拆卡策略，阶段模式(丁尼沉底)与合并总算全局缺口与各副本总量一致。"""
    snap = _legacy_baseline_snapshot()
    targets = _legacy_baseline_targets()
    for synthesis in SynthesisMode:
        for drop_rate in DropRateMode:
            for split in CardSplitStrategy:
                common = {
                    'synthesis_mode': synthesis,
                    'drop_rate_mode': drop_rate,
                    'card_split_strategy': split,
                }
                aggregate = plan_from_snapshot(
                    snap,
                    targets,
                    options=PlannerOptions(schedule_mode=PlanScheduleMode.AGGREGATE, **common),
                )
                phase = plan_from_snapshot(
                    snap,
                    targets,
                    options=PlannerOptions(
                        schedule_mode=PlanScheduleMode.PHASE,
                        phase_denny_priority=PhaseDennyPriority.DENNY_GLOBAL_LAST,
                        **common,
                    ),
                )
                label = f'{synthesis.value}/{drop_rate.value}/{split.value}'
                assert phase.material_lines == aggregate.material_lines, f'全局缺口不一致：{label}'
                assert phase.total_stamina == aggregate.total_stamina, f'总电量不一致：{label}'
                assert _aggregate_dungeon_totals(phase) == _aggregate_dungeon_totals(aggregate), (
                    f'各副本实际卡数/电量不一致：{label}'
                )
                # 逐角色分段只可能把尾场拆成两场，场次不多于下限且不减少
                assert sum(e.plan_times for e in phase.charge_plan_entries) >= sum(
                    e.plan_times for e in aggregate.charge_plan_entries
                )
                # 仅分组与顺序不同：阶段条目全部带阶段/角色段标识且按执行先后排序，合并总算不带阶段
                assert all(e.stage_key != '' for e in phase.charge_plan_entries)
                assert all(
                    e.stage_key == 'deferred_common'
                    or e.stage_key.startswith(('phase:avatar', 'phase:skill', 'phase:weapon'))
                    for e in phase.charge_plan_entries
                )
                assert [e.stage_order for e in phase.charge_plan_entries] == sorted(
                    e.stage_order for e in phase.charge_plan_entries
                )
                assert all(e.stage_key == '' for e in aggregate.charge_plan_entries)


def test_phase_shared_weekly_quota_and_deep_pursuit_scope() -> None:
    """A06：两周本首领各需 2 场共享 3 次免费额度；仅 ALL_AGENTS 追加 1 场深度追猎(60 电量)。"""
    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            skill_consume=[MaterialItem(item_id=990301, name='浊纹晶质', count=2)],
        ),
        AvatarCalcResponse(
            avatar_id=1002,
            avatar_name='乙',
            skill_consume=[MaterialItem(item_id=990302, name='腥风之握', count=2)],
        ),
    ]

    # FIRST_AGENT 在阶段模式按 DISABLED 生效
    assert PlannerOptions(
        schedule_mode=PlanScheduleMode.PHASE,
        deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
    ).resolved_deep_pursuit_scope() == DeepPursuitScope.DISABLED
    assert PlannerOptions(
        schedule_mode=PlanScheduleMode.SEQUENTIAL_AGENT,
        deep_pursuit_scope=DeepPursuitScope.FIRST_AGENT,
    ).resolved_deep_pursuit_scope() == DeepPursuitScope.FIRST_AGENT

    def run(scope: DeepPursuitScope | None, *, allow_deep: bool = False):
        return calc.aggregate_and_plan(
            responses,
            PlannerOptions(
                schedule_mode=PlanScheduleMode.PHASE,
                allow_deep_pursuit=allow_deep,
                deep_pursuit_scope=scope,
                weekly_free_hunt_quota=3,
            ),
        )

    # 旧布尔字段 TRUE（scope=None）等价于 ALL_AGENTS
    for summary in (
        run(DeepPursuitScope.ALL_AGENTS),
        run(None, allow_deep=True),
    ):
        hunt = summary.notorious_hunt_entries
        assert sorted((e.stage_key, e.mission_type_name, e.plan_times) for e in hunt) == [
            ('phase:skill:agent:1001', '魇缚者·叶释渊', 2),
            ('phase:skill:agent:1002', '初生死路屠夫', 2),
        ]
        deep = [e for e in summary.charge_plan_entries if e.category_name == '恶名狩猎']
        assert len(deep) == 1
        assert deep[0].stage_key == 'phase:skill:agent:1002'
        assert deep[0].mission_type_name == '初生死路屠夫'
        assert deep[0].plan_times == 1
        assert deep[0].total_stamina == 60
        assert summary.total_stamina == 60
        skill_stage = summary.agent_stages[1]
        assert skill_stage.agent_count == 2
        assert skill_stage.total_stamina == 60
        assert [(s.stage_key, s.total_stamina) for s in summary.phase_avatar_stages] == [
            ('phase:skill:agent:1001', 0),
            ('phase:skill:agent:1002', 60),
        ]

    for scope in (DeepPursuitScope.DISABLED, DeepPursuitScope.FIRST_AGENT):
        summary = run(scope)
        hunt = summary.notorious_hunt_entries
        assert sorted((e.stage_key, e.mission_type_name, e.plan_times) for e in hunt) == [
            ('phase:skill:agent:1001', '魇缚者·叶释渊', 2),
            ('phase:skill:agent:1002', '初生死路屠夫', 2),
        ]
        assert [e for e in summary.charge_plan_entries if e.category_name == '恶名狩猎'] == []
        assert summary.total_stamina == 0
        # 无可刷电量但仍有周本需求：技能阶段不是“已完成/无需培养”
        skill_stage = summary.agent_stages[1]
        assert skill_stage.agent_count == 2
        assert skill_stage.already_fulfilled is False

def test_phase_nonfarm_inventory_is_shared_across_agents_and_phases() -> None:
    calc = CultivateCalculator()
    cage = MaterialItem(item_id=100941, name='「仓鼠笼」访问器', count=1)
    unknown = MaterialItem(item_id=998877, name='未收录的材料', count=1)
    responses = [
        AvatarCalcResponse(avatar_id=1001, avatar_consume=[unknown], skill_consume=[cage]),
        AvatarCalcResponse(avatar_id=1002, skill_consume=[cage, unknown]),
    ]
    summary = calc.aggregate_and_plan(
        responses,
        PlannerOptions(schedule_mode=PlanScheduleMode.PHASE),
        extra_owned_overrides={cage.item_id: 1, unknown.item_id: 1},
    )
    avatar, skill, _ = summary.agent_stages
    assert avatar.already_fulfilled and not avatar.unplanned_note
    assert not skill.already_fulfilled
    assert '特殊材料' in skill.unplanned_note and '未映射' in skill.unplanned_note
    assert summary.phase_avatar_stages[1].already_fulfilled
    assert not summary.phase_avatar_stages[2].already_fulfilled
    assert summary.special_materials[0].lack == summary.unmapped_materials[0].lack == 1
    assert not summary.charge_plan_entries and not summary.notorious_hunt_entries


def test_phase_role_priority_controls_shared_inventory_allocation() -> None:
    """A13：阶段内按培养顺位扣共享库存；库存只够第一位时，换序决定谁需要刷本。"""
    calc = CultivateCalculator()
    responses = [
        AvatarCalcResponse(
            avatar_id=1001,
            avatar_name='甲',
            skill_consume=[MaterialItem(item_id=990001, name='高维数据：蚀梦残铁', count=2)],
        ),
        AvatarCalcResponse(
            avatar_id=1002,
            avatar_name='乙',
            skill_consume=[MaterialItem(item_id=990001, name='高维数据：蚀梦残铁', count=2)],
        ),
    ]
    # 库存 2 个：仅够第一位角色
    opts = PlannerOptions(schedule_mode=PlanScheduleMode.PHASE)
    first = calc.aggregate_and_plan(responses, opts, extra_owned_overrides={990001: 2})
    assert [(s.avatar_id, s.order, s.total_stamina) for s in first.phase_avatar_stages] == [
        (1001, 1, 0),
        (1002, 2, 40),
    ]
    assert [
        (e.stage_key, e.category_name, e.mission_type_name, e.plan_times)
        for e in first.charge_plan_entries
    ] == [
        ('phase:skill:agent:1002', '专业挑战室', '秽蚀·狛野真斗', 1),
    ]
    assert first.agent_stages[1].total_stamina == 40
    assert first.total_stamina == 40
    assert first.agent_stages[1].agent_count == 2

    swapped = calc.aggregate_and_plan(list(reversed(responses)), opts, extra_owned_overrides={990001: 2})
    assert [(s.avatar_id, s.order, s.total_stamina) for s in swapped.phase_avatar_stages] == [
        (1002, 1, 0),
        (1001, 2, 40),
    ]
    assert [
        (e.stage_key, e.plan_times) for e in swapped.charge_plan_entries
    ] == [('phase:skill:agent:1001', 1)]
    assert swapped.total_stamina == 40
    # 全局缺口与总人数与顺序无关
    assert [(m.name, m.lack) for m in first.material_lines] == [
        (m.name, m.lack) for m in swapped.material_lines
    ]
    assert [s.agent_count for s in first.agent_stages] == [0, 2, 0]
    assert [s.agent_count for s in swapped.agent_stages] == [0, 2, 0]


def test_phase_disabled_basic_switches_do_not_warn_and_missing_core_keeps_agent_count() -> None:
    """回归：关闭丁尼/经验开关不误报告警或部分未纳入；仅缺核心映射且关闭丁尼时阶段人数不为 0。"""
    from cultivate_planner.core.models import CostIssue

    calc = CultivateCalculator()
    # 1) 正常缺口 + 主动关闭丁尼/经验：不得向 summary.warnings 或 unplanned_note 注入告警
    resp_normal = AvatarCalcResponse(
        avatar_id=1001,
        avatar_name='甲',
        avatar_consume=[
            MaterialItem(item_id=300003, name='资深调查员记录', count=10),
            MaterialItem(item_id=10, name='丁尼', count=50_000),
        ],
        skill_consume=[
            MaterialItem(item_id=100133, name='特化冰结芯片', count=2),
            MaterialItem(item_id=10, name='丁尼', count=50_000),
        ],
        weapon_consume=[
            MaterialItem(item_id=301003, name='音擎能源模块', count=10),
            MaterialItem(item_id=10, name='丁尼', count=50_000),
        ],
    )
    summary = calc.aggregate_and_plan(
        [resp_normal],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            include_denny=False,
            include_agent_exp=False,
            include_weapon_exp=False,
        ),
    )
    assert summary.warnings == []
    assert all(stage.unplanned_note == '' for stage in summary.agent_stages)
    assert all(seg.unplanned_note == '' for seg in summary.phase_avatar_stages)
    # 等级与音擎阶段在关闭经验与丁尼后无刷本需求，应归为 0 位无需培养
    assert [s.agent_count for s in summary.agent_stages] == [0, 1, 0]
    assert summary.agent_stages[0].already_fulfilled is True
    assert summary.agent_stages[2].already_fulfilled is True

    # 2) 仅缺核心技映射且关闭丁尼（技能消耗仅余丁尼）：必须仍计入阶段人数并保留角色段，避免 0 位代理人 + 缺失数据矛盾
    resp_missing = AvatarCalcResponse(
        avatar_id=1091,
        avatar_name='星见雅',
        skill_consume=[MaterialItem(item_id=10, name='丁尼', count=200_000)],
        cost_issues=[
            CostIssue(
                avatar_id=1091,
                avatar_name='星见雅',
                phase_key='phase:skill',
                message='星见雅：快照未包含核心技高维数据材料映射',
            )
        ],
    )
    missing_summary = calc.aggregate_and_plan(
        [resp_missing],
        PlannerOptions(
            schedule_mode=PlanScheduleMode.PHASE,
            include_denny=False,
        ),
    )
    skill_stage = missing_summary.agent_stages[1]
    assert skill_stage.stage_key == 'phase:skill'
    assert skill_stage.agent_count == 1
    assert skill_stage.missing_agents == ['星见雅']
    assert skill_stage.already_fulfilled is False
    assert [seg.stage_key for seg in missing_summary.phase_avatar_stages] == ['phase:skill:agent:1091']
    assert missing_summary.phase_avatar_stages[0].missing_agents == ['星见雅']
    assert missing_summary.phase_avatar_stages[0].already_fulfilled is False
