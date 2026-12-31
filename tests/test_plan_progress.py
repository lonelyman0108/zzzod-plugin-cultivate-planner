"""计划执行进度解析单元测试（与 OneDragon 实时 plan_list 字段对齐）。"""

from __future__ import annotations

from types import SimpleNamespace

from cultivate_planner.bridge.plan_progress import build_plan_progress
from cultivate_planner.core.models import DungeonFarmEntry, PlanCalculationSummary


def _entry(
    *,
    target_plan: str = 'charge_plan',
    category_name: str = '实战模拟室',
    mission_type_name: str = '基础材料',
    mission_name: str | None = '调查专项',
    plan_times: int = 4,
    card_num: str = '4',
    stamina_per_run: int = 80,
    stage_key: str = 'agent:1',
) -> DungeonFarmEntry:
    return DungeonFarmEntry(
        target_plan=target_plan,
        category_name=category_name,
        mission_type_name=mission_type_name,
        mission_name=mission_name,
        plan_times=plan_times,
        card_num=card_num,
        stamina_per_run=stamina_per_run,
        total_stamina=stamina_per_run * plan_times,
        stage_key=stage_key,
    )


def _live(
    *,
    plan_id: str,
    run_times: int,
    plan_times: int,
    category_name: str = '实战模拟室',
    mission_type_name: str = '基础材料',
    mission_name: str | None = '调查专项',
    card_num: str = '4',
) -> SimpleNamespace:
    return SimpleNamespace(
        plan_id=plan_id,
        run_times=run_times,
        plan_times=plan_times,
        category_name=category_name,
        mission_type_name=mission_type_name,
        mission_name=mission_name,
        card_num=card_num,
        tab_name='训练',
    )


def test_build_plan_progress_matches_managed_items_and_ignores_manual_plans() -> None:
    entries = [
        _entry(plan_times=4, card_num='4', stamina_per_run=80),
        _entry(plan_times=2, card_num='3', stamina_per_run=60),
        _entry(
            category_name='专业挑战室',
            mission_type_name='专业挑战室',
            mission_name=None,
            plan_times=3,
            card_num='默认数量',
            stamina_per_run=40,
            stage_key='agent:2',
        ),
    ]
    hunt_entries = [
        _entry(
            target_plan='notorious_hunt',
            category_name='恶名狩猎',
            mission_type_name='恶名狩猎',
            mission_name=None,
            plan_times=2,
            card_num='默认数量',
            stamina_per_run=0,
            stage_key='agent:1',
        ),
    ]
    summary = PlanCalculationSummary(
        charge_plan_entries=entries,
        notorious_hunt_entries=hunt_entries,
        total_stamina=80 * 4 + 60 * 2 + 40 * 3,

    )

    charge_live = [
        # 手动计划（不在托管 plan_id 中），即便字段一致也不应计入进度
        _live(plan_id='manual', run_times=4, plan_times=4, card_num='4'),
        _live(plan_id='c1', run_times=4, plan_times=4, card_num='4'),
        _live(plan_id='c2', run_times=1, plan_times=2, card_num='3'),
        _live(
            plan_id='c3',
            run_times=0,
            plan_times=3,
            category_name='专业挑战室',
            mission_type_name='专业挑战室',
            mission_name=None,
            card_num='默认数量',
        ),
    ]
    hunt_live = [
        _live(
            plan_id='h1',
            run_times=1,
            plan_times=2,
            category_name='恶名狩猎',
            mission_type_name='恶名狩猎',
            mission_name=None,
            card_num='默认数量',
        )
    ]

    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        hunt_config=SimpleNamespace(plan_list=hunt_live),
        managed_charge_ids=['c1', 'c2', 'c3'],
        managed_hunt_ids=['h1'],
    )

    assert [p.matched for p in report.charge] == [True, True, True]
    assert [p.executed_runs for p in report.charge] == [4, 1, 0]
    assert [p.plan_id for p in report.charge] == ['c1', 'c2', 'c3']
    assert report.hunt[0].matched and report.hunt[0].executed_runs == 1
    assert report.charge[0].completed and not report.charge[1].completed
    assert (report.executed_runs, report.total_runs, report.remaining_runs) == (6, 11, 5)
    # 已执行电量：4*80 + 1*60 + 0*40 = 380；剩余电量 = 560 - 380 = 180
    assert report.executed_stamina == 380
    assert report.total_stamina == 560
    assert report.remaining_stamina == 180
    assert report.is_tracked


def test_build_plan_progress_without_managed_items_is_untracked() -> None:
    summary = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=2, card_num='4', stamina_per_run=80)],
        total_stamina=160,
    )
    charge_live = [_live(plan_id='manual', run_times=2, plan_times=2, card_num='4')]

    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        managed_charge_ids=[],
    )
    assert not report.is_tracked
    assert report.executed_runs == 0
    assert report.total_runs == 2
    assert report.ratio == 0.0

    # 即使托管列表非空，但 OneDragon 中已找不到对应条目，同样视为未追踪
    report2 = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[]),
        managed_charge_ids=['missing-id'],
    )
    assert not report2.is_tracked


def test_build_plan_progress_relaxed_match_after_manual_plan_times_edit() -> None:
    summary = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=4, card_num='4', stamina_per_run=80)],
        total_stamina=320,
    )
    # 在一条龙界面手动将 plan_times 从 4 改为 2，宽松签名仍可匹配到原托管条目
    charge_live = [_live(plan_id='c1', run_times=2, plan_times=2, card_num='4')]

    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        managed_charge_ids=['c1'],
    )
    prog = report.charge[0]
    assert prog.matched and prog.plan_id == 'c1'
    assert prog.executed_runs == 2
    assert prog.planned_runs == 4
    assert report.ratio == 0.5


def test_build_plan_progress_caps_overrun_and_handles_missing_config() -> None:
    summary = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=2, card_num='4', stamina_per_run=80)],
        total_stamina=160,
    )
    charge_live = [_live(plan_id='c1', run_times=9, plan_times=2, card_num='4')]

    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        hunt_config=None,
        managed_charge_ids=['c1'],
    )
    assert report.charge[0].executed_runs == 2
    assert report.executed_stamina == 160
    assert report.remaining_stamina == 0
    assert report.ratio == 1.0

    empty_report = build_plan_progress(PlanCalculationSummary())
    assert not empty_report.is_tracked
    assert empty_report.total_runs == 0
    assert empty_report.ratio == 0.0
    assert empty_report.sum_refs([('charge_plan', 0), ('notorious_hunt', 5)]) == (0, 0, False)


def test_plan_fingerprint_changes_with_plan_and_stage() -> None:
    from cultivate_planner.bridge.plan_progress import compute_plan_fingerprint

    base = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=4, card_num='4', stamina_per_run=80)],
        total_stamina=320,
    )
    same = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=4, card_num='4', stamina_per_run=80)],
        total_stamina=320,
    )
    changed_times = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=2, card_num='4', stamina_per_run=80)],
        total_stamina=160,
    )
    changed_stage = PlanCalculationSummary(
        charge_plan_entries=[_entry(plan_times=4, card_num='4', stamina_per_run=80, stage_key='agent:2')],
        total_stamina=320,
    )
    assert compute_plan_fingerprint(base) == compute_plan_fingerprint(same)
    assert compute_plan_fingerprint(base) != compute_plan_fingerprint(changed_times)
    assert compute_plan_fingerprint(base) != compute_plan_fingerprint(changed_stage)


def test_written_ids_exact_match_survives_reorder_edit_card_and_append() -> None:
    """1:1 写入 plan_id 映射不受改次数、改卡数、重排、顺位同副本及 APPEND 历史批次污染影响。"""
    entries = [
        _entry(plan_times=5, card_num='4', stamina_per_run=80, stage_key='agent:1'),
        _entry(plan_times=5, card_num='4', stamina_per_run=80, stage_key='agent:2'),
        _entry(plan_times=2, card_num='2', stamina_per_run=40, stage_key='agent:2'),
    ]
    summary = PlanCalculationSummary(
        charge_plan_entries=entries,
        total_stamina=5 * 80 + 5 * 80 + 2 * 40,
    )
    # 模拟：
    # - 队列头存在 APPEND 模式留下的旧批次已完成项 old-done；
    # - 顺位 #2 的条目 new-2 被 move_top 调至前面（0/5）；
    # - 顺位 #1 的条目 new-1 被手动改为 4 场且已跑完 4/4，且卡数由 4 改为 2（每场 40 电量）；
    # - 顺位 #2 的拆卡尾条 new-3 已跑 1/2。
    charge_live = [
        _live(plan_id='old-done', run_times=5, plan_times=5, card_num='4'),
        _live(plan_id='new-2', run_times=0, plan_times=5, card_num='4'),
        _live(plan_id='new-1', run_times=4, plan_times=4, card_num='2'),
        _live(plan_id='new-3', run_times=1, plan_times=2, card_num='2'),
    ]

    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        managed_charge_ids=['old-done', 'new-1', 'new-2', 'new-3'],
        written_charge_ids=['new-1', 'new-2', 'new-3'],
    )
    assert [p.plan_id for p in report.charge] == ['new-1', 'new-2', 'new-3']
    assert [p.executed_runs for p in report.charge] == [4, 0, 1]
    assert report.charge[0].live_stamina_per_run == 40
    # 已耗电量：new-1 实际 4*40=160 + new-2 0 + new-3 1*40=40 -> 200
    assert report.executed_stamina == 200
    assert report.remaining_stamina == summary.total_stamina - 200


def test_legacy_signature_fallback_is_multi_pass_no_greedy_steal() -> None:
    """缺少 1:1 映射的老状态回退多趟匹配：前序改次数+重排不会抢走后序拆卡的精确匹配。"""
    entries = [
        _entry(plan_times=22, card_num='4', stamina_per_run=80),
        _entry(plan_times=1, card_num='2', stamina_per_run=40),
    ]
    summary = PlanCalculationSummary(charge_plan_entries=entries, total_stamina=22 * 80 + 40)
    # 2 卡条目被置顶排在前面，4 卡条目 plan_times 被手动从 22 改为 15 且跑了 5 场
    charge_live = [
        _live(plan_id='c2', run_times=1, plan_times=1, card_num='2'),
        _live(plan_id='c1', run_times=5, plan_times=15, card_num='4'),
    ]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        managed_charge_ids=['c1', 'c2'],
    )
    assert [p.plan_id for p in report.charge] == ['c1', 'c2']
    assert [p.executed_runs for p in report.charge] == [5, 1]
    assert report.executed_stamina == 5 * 80 + 1 * 40


def test_deep_pursuit_dual_queue_runs_not_double_counted() -> None:
    """开启深度追猎时，同一首领的恶名狩猎（总需 7 场）与深度追猎（4 场）不重复计入总场次分母。"""
    deep_entry = _entry(
        target_plan='charge_plan',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        mission_name=None,
        plan_times=4,
        card_num='默认数量',
        stamina_per_run=60,
        stage_key='agent:1',
    )
    hunt_entry = _entry(
        target_plan='notorious_hunt',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        mission_name=None,
        plan_times=7,
        card_num='默认数量',
        stamina_per_run=0,
        stage_key='agent:1',
    )
    summary = PlanCalculationSummary(
        charge_plan_entries=[deep_entry],
        notorious_hunt_entries=[hunt_entry],
        total_stamina=240,
    )
    charge_live = [
        _live(
            plan_id='dp1',
            run_times=4,
            plan_times=4,
            category_name='恶名狩猎',
            mission_type_name='秽息司祭',
            mission_name=None,
            card_num='默认数量',
        )
    ]
    hunt_live = [
        _live(
            plan_id='nh1',
            run_times=3,
            plan_times=7,
            category_name='恶名狩猎',
            mission_type_name='秽息司祭',
            mission_name=None,
            card_num='默认数量',
        )
    ]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        hunt_config=SimpleNamespace(plan_list=hunt_live),
        written_charge_ids=['dp1'],
        written_hunt_ids=['nh1'],
    )
    # 3 免费 + 4 追猎 = 7/7 (100%)，而非 7/11 (64%)
    assert report.total_runs == 7
    assert report.executed_runs == 7
    assert report.ratio == 1.0
    assert report.sum_refs([('charge_plan', 0), ('notorious_hunt', 0)], dedup_deep_pursuit=True) == (7, 7, True)


def test_skipped_and_removed_entries_do_not_block_completion() -> None:
    """被 validate_item 跳过或手动从一条龙移除的条目不阻塞剩余已写入计划达到 100%。"""
    entries = [
        _entry(plan_times=2, card_num='4', stamina_per_run=80),
        _entry(plan_times=3, card_num='4', stamina_per_run=80, mission_name='未收录关卡'),
        _entry(plan_times=1, card_num='2', stamina_per_run=40),
    ]
    summary = PlanCalculationSummary(charge_plan_entries=entries, total_stamina=160 + 240 + 40)
    # 第 0 条跑完 2/2；第 1 条写入时跳过（written_id=''）；第 2 条写入过但被用户手动删除
    charge_live = [_live(plan_id='c0', run_times=2, plan_times=2, card_num='4')]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=charge_live),
        written_charge_ids=['c0', '', 'c2-removed'],
    )
    assert report.is_tracked
    assert report.skipped_entries == 1
    assert report.missing_entries == 1
    assert report.total_runs == 2
    assert report.executed_runs == 2
    assert report.ratio == 1.0
    assert report.remaining_stamina == 0


def test_inplace_dungeon_retarget_with_same_plan_id_is_not_counted() -> None:
    """回归：用户在 OneDragon 原地修改托管项副本分类/关卡时保留原 plan_id，不得把改刷副本计入进度。"""
    entry = _entry(
        category_name='实战模拟室',
        mission_type_name='基础材料',
        mission_name='赏金专项',
        plan_times=4,
        card_num='4',
        stamina_per_run=80,
    )
    summary = PlanCalculationSummary(charge_plan_entries=[entry], total_stamina=320)
    # 宿主原地改成刷驱动盘，plan_id 不变但 category/mission 已改
    live_altered = [
        _live(
            plan_id='c-ret',
            run_times=4,
            plan_times=4,
            category_name='区域巡防',
            mission_type_name='怪兽二重奏',
            mission_name=None,
            card_num='默认数量',
        )
    ]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=live_altered),
        written_charge_ids=['c-ret'],
    )
    assert not report.is_tracked
    assert not report.charge[0].matched
    assert report.missing_entries == 1
    assert report.executed_runs == 0


def test_lower_cards_higher_runs_stamina_uses_raw_run_times() -> None:
    """回归：4卡×3场（240 电量）改为 2卡×6场并刷满 6/6 时，已耗电量应为 240 而非被截断为 120。"""
    entry = _entry(plan_times=3, card_num='4', stamina_per_run=80)
    summary = PlanCalculationSummary(charge_plan_entries=[entry], total_stamina=240)
    live = [_live(plan_id='c1', run_times=6, plan_times=6, card_num='2')]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=live),
        written_charge_ids=['c1'],
    )
    assert report.charge[0].executed_runs == 3
    assert report.charge[0].raw_run_times == 6
    assert report.executed_stamina == 240
    assert report.remaining_stamina == 0


def test_deep_pursuit_row_sync_and_free_hunt_stamina_deduction() -> None:
    """回归：恶名狩猎与深度追猎双队列在明细行与剩余电量上保持完全一致。"""
    deep_entry = _entry(
        target_plan='charge_plan',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        mission_name=None,
        plan_times=4,
        card_num='默认数量',
        stamina_per_run=60,
        stage_key='agent:1',
    )
    hunt_entry = _entry(
        target_plan='notorious_hunt',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        mission_name=None,
        plan_times=7,
        card_num='默认数量',
        stamina_per_run=0,
        stage_key='agent:1',
    )
    summary = PlanCalculationSummary(
        charge_plan_entries=[deep_entry],
        notorious_hunt_entries=[hunt_entry],
        total_stamina=240,
    )

    # 场景 A：免费 3/7 + 追猎 4/4 → 恶名狩猎行应联动显示 7/7 (100%)
    rep_a = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(
            plan_list=[_live(plan_id='dp1', run_times=4, plan_times=4, category_name='恶名狩猎', mission_type_name='秽息司祭', mission_name=None, card_num='默认数量')]
        ),
        hunt_config=SimpleNamespace(
            plan_list=[_live(plan_id='nh1', run_times=3, plan_times=7, category_name='恶名狩猎', mission_type_name='秽息司祭', mission_name=None, card_num='默认数量')]
        ),
        written_charge_ids=['dp1'],
        written_hunt_ids=['nh1'],
    )
    hunt_ex, hunt_pl, hunt_tr, hunt_tip = rep_a.resolve_row_progress(
        [('notorious_hunt', 0)],
        target_plan='notorious_hunt',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        stage_key='agent:1',
    )
    assert (hunt_ex, hunt_pl, hunt_tr) == (7, 7, True)
    assert '深度追猎 4 场' in hunt_tip
    assert rep_a.remaining_stamina == 0

    # 场景 B：跨周免费刷满 7/7，深度追猎 0/4 → 剩余电量归零，且深度追猎行联动显示无需继续追猎
    rep_b = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(
            plan_list=[_live(plan_id='dp1', run_times=0, plan_times=4, category_name='恶名狩猎', mission_type_name='秽息司祭', mission_name=None, card_num='默认数量')]
        ),
        hunt_config=SimpleNamespace(
            plan_list=[_live(plan_id='nh1', run_times=7, plan_times=7, category_name='恶名狩猎', mission_type_name='秽息司祭', mission_name=None, card_num='默认数量')]
        ),
        written_charge_ids=['dp1'],
        written_hunt_ids=['nh1'],
    )
    assert rep_b.total_runs == 7
    assert rep_b.executed_runs == 7
    assert rep_b.remaining_stamina == 0
    deep_ex, deep_pl, deep_tr, deep_tip = rep_b.resolve_row_progress(
        [('charge_plan', 0)],
        target_plan='charge_plan',
        category_name='恶名狩猎',
        mission_type_name='秽息司祭',
        stage_key='agent:1',
    )
    assert (deep_ex, deep_pl, deep_tr) == (4, 4, True)
    assert '无需继续消耗深度追猎体力' in deep_tip


def test_all_skipped_and_all_removed_reports_are_distinguished() -> None:
    """回归：全部条目被跳过与全部已写条目被手动移除均可被精确区分，不混淆。"""
    entries = [_entry(plan_times=2, mission_name='未收录A'), _entry(plan_times=3, mission_name='未收录B')]
    summary = PlanCalculationSummary(charge_plan_entries=entries, total_stamina=400)

    rep_skipped = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[]),
        written_charge_ids=['', ''],
    )
    assert not rep_skipped.is_tracked
    assert rep_skipped.all_skipped
    assert rep_skipped.skipped_entries == 2
    assert rep_skipped.missing_entries == 0

    rep_removed = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[]),
        written_charge_ids=['id-1', 'id-2'],
    )
    assert not rep_removed.is_tracked
    assert not rep_removed.all_skipped
    assert rep_removed.skipped_entries == 0
    assert rep_removed.missing_entries == 2

def test_same_signature_entries_use_saved_mapping_and_mismatch_never_falls_back() -> None:
    """阶段模式同签名跨阶段条目按写入映射归属；映射长度不一致时全部未匹配，不回退签名猜配。"""
    summary = PlanCalculationSummary(
        charge_plan_entries=[
            _entry(
                plan_times=1,
                card_num='1',
                stamina_per_run=20,
                mission_name='赏金专项',
                stage_key='phase:avatar:agent:1001',
            ),
            _entry(
                plan_times=1,
                card_num='1',
                stamina_per_run=20,
                mission_name='赏金专项',
                stage_key='phase:skill:agent:1001',
            ),
        ],
        total_stamina=40,
    )
    c1 = _live(plan_id='c1', run_times=0, plan_times=1, mission_name='赏金专项', card_num='1')
    c2 = _live(plan_id='c2', run_times=1, plan_times=1, mission_name='赏金专项', card_num='1')
    manual = _live(plan_id='manual', run_times=1, plan_times=1, mission_name='赏金专项', card_num='1')

    # 队列重排并混入同名已执行手动计划：按条目下标 → plan_id 直查，不认领手动计划
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[manual, c2, c1]),
        managed_charge_ids=['c1', 'c2'],
        written_charge_ids=['c1', 'c2'],
    )
    assert [(p.matched, p.plan_id, p.executed_runs, p.planned_runs) for p in report.charge] == [
        (True, 'c1', 0, 1),
        (True, 'c2', 1, 1),
    ]
    assert report.executed_runs == 1
    assert report.executed_stamina == 20
    assert all(p.plan_id != 'manual' for p in report.charge)

    # 映射与条目数不一致（归属不明/映射损坏）：全部未匹配，不回退签名去认领同签名计划
    ambiguous = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[manual, c1, c2]),
        managed_charge_ids=['c1', 'c2'],
        written_charge_ids=['c1'],
    )
    assert [p.matched for p in ambiguous.charge] == [False, False]
    assert ambiguous.tracked_entries == 0
    assert ambiguous.executed_runs == 0

    # 未保存映射（None）时兼容旧签名多趟匹配
    legacy = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=[manual, c1, c2]),
        managed_charge_ids=['c1', 'c2'],
    )
    assert [p.matched for p in legacy.charge] == [True, True]
    assert {p.plan_id for p in legacy.charge} == {'c1', 'c2'}
    assert legacy.executed_runs == 1
