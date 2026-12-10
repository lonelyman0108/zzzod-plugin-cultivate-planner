"""核心计算引擎、多角色合算、三阶合成、拆卡与恶名狩猎分流单元测试。"""

from __future__ import annotations

from cultivate_planner.core.calculator import (
    CultivateCalculator,
    split_combat_sim_cards,
)
from cultivate_planner.core.models import (
    AvatarCalcResponse,
    CardSplitStrategy,
    CommonResourcePriority,
    DeepPursuitScope,
    DropRateMode,
    MaterialItem,
    PlannerOptions,
    PlanScheduleMode,
    SynthesisMode,
    resolve_max_cards_per_run,
)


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

