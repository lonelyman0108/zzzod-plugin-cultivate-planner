"""核心计算引擎、多角色合算、三阶合成、拆卡与恶名狩猎分流单元测试。"""

from __future__ import annotations

from cultivate_planner.core.calculator import (
    CultivateCalculator,
    split_combat_sim_cards,
)
from cultivate_planner.core.models import (
    AvatarCalcResponse,
    DropRateMode,
    MaterialItem,
    PlannerOptions,
    SynthesisMode,
)


def test_split_combat_sim_cards() -> None:
    assert split_combat_sim_cards(0) == []
    assert split_combat_sim_cards(1) == [(1, '1')]
    assert split_combat_sim_cards(5) == [(1, '5')]
    assert split_combat_sim_cards(10) == [(2, '5')]
    assert split_combat_sim_cards(12) == [(2, '5'), (1, '2')]
    assert split_combat_sim_cards(19) == [(3, '5'), (1, '4')]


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
    # 200,000 / 25,000 = 8 卡 -> 1×5卡 + 1×3卡
    assert [(e.plan_times, e.card_num) for e in denny_entries] == [(1, '5'), (1, '3')]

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

    # 3. 丁尼
    denny_entries = [e for e in summary.charge_plan_entries if e.mission_name == '赏金专项']
    assert len(denny_entries) == 1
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

