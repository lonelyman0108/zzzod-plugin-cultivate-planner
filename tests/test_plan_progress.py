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
