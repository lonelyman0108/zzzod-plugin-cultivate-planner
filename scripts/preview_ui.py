#!/usr/bin/env python3
"""Mac / Windows 独立 UI 预览脚本（无需启动 OneDragon 主窗口或游戏）。

用法：
  # 演示模式：预载示例快照（含已装专武 / 仓库未装专武 / 未持有专武示例）
  ./.venv/bin/python scripts/preview_ui.py --demo

  # 实机快照模式：直接加载 .poc_cache/live_snapshot.json
  ./.venv/bin/python scripts/preview_ui.py --live

  # 无头渲染截图模式：导出 4 个分页截图供布局自检（支持 --theme light|dark）
  QT_QPA_PLATFORM=offscreen ./.venv/bin/python scripts/preview_ui.py --live --theme light --screenshot /tmp/od_preview
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cultivate_planner.core.snapshot import CultivateSnapshot

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for _candidate in (
    ROOT.parent / 'ZenlessZoneZero-OneDragon' / 'src',
    ROOT.parent / 'temp' / 'ZenlessZoneZero-OneDragon' / 'src',
):
    if _candidate.exists():
        sys.path.insert(0, str(_candidate))
        break


def build_fake_ctx(work_dir: Path) -> SimpleNamespace:
    from one_dragon.utils import os_utils
    from zzz_od.application.charge_plan.charge_plan_config import ChargePlanConfig
    from zzz_od.application.notorious_hunt.notorious_hunt_config import (
        NotoriousHuntConfig,
    )
    from zzz_od.game_data.compendium import CompendiumService

    from cultivate_planner import const
    from cultivate_planner.config import CultivatePlannerConfig

    cs = CompendiumService()
    cs.reload()

    work_dir.mkdir(parents=True, exist_ok=True)
    os_utils.get_path_under_work_dir = lambda *parts: str(work_dir.joinpath(*parts))  # type: ignore[assignment]

    configs = {
        'charge_plan': ChargePlanConfig(instance_idx=1, group_id='one_dragon'),
        'notorious_hunt': NotoriousHuntConfig(instance_idx=1, group_id='one_dragon'),
        const.APP_ID: CultivatePlannerConfig(instance_idx=1, group_id='one_dragon'),
    }

    def get_config(app_id: str, instance_idx: int = 1, group_id: str = 'one_dragon'):
        return configs[app_id]

    fake_teams = SimpleNamespace(
        team_list=[
            SimpleNamespace(idx=0, name='雅狼苍冰队'),
            SimpleNamespace(idx=1, name='仪玄命破队'),
        ]
    )

    return SimpleNamespace(
        current_instance_idx=1,
        compendium_service=cs,
        team_config=fake_teams,
        run_context=SimpleNamespace(get_config=get_config),
        get_plugin_data_dir=lambda app_id: work_dir / 'plugin_data' / app_id,
    )


def build_demo_snapshot() -> CultivateSnapshot:
    from cultivate_planner.core.snapshot import CultivateSnapshot

    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-02T19:30:00+08:00',
            'server': 'cn',
            'weapon_policy': 'signature_only',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '演示绳匠', 'level': 60},
            'selected_avatar_ids': [1091, 1371, 1021],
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
                    'skills': {0: 9, 1: 9, 2: 7, 3: 9, 6: 7, 5: 5},
                    'recommended_skills': {0: 12, 1: 11, 2: 7, 3: 12, 6: 7, 5: 7},
                    'recommended_plan_name': '官方推荐方案',
                    'signature_weapon_id': 14109,
                    'equipped_weapon': {
                        'weapon_id': 14109,
                        'name': '霰落星殿',
                        'rarity': 'S',
                        'profession': 3,
                        'level': 50,
                    },
                },
                {
                    'avatar_id': 1371,
                    'name': '仪玄',
                    'rarity': 'S',
                    'element_type': 205,
                    'profession': 6,
                    'unlocked': True,
                    'level': 40,
                    'promotes': 5,
                    'rank': 0,
                    'skills': {0: 7, 1: 7, 2: 5, 3: 7, 6: 5, 5: 4},
                    'recommended_skills': {0: 11, 1: 12, 2: 7, 3: 12, 6: 9, 5: 7},
                    'recommended_plan_name': '官方推荐方案',
                    'signature_weapon_id': 14137,
                    # 未装备专武，但仓库中已持有 Lv.20 专武！
                    'equipped_weapon': None,
                },
                {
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
                    'recommended_skills': {0: 11, 1: 11, 2: 9, 3: 11, 6: 7, 5: 7},
                    'recommended_plan_name': '官方推荐方案',
                    'signature_weapon_id': 14102,
                    # 装备了非专武且未持有专武
                    'equipped_weapon': {
                        'weapon_id': 13004,
                        'name': '星徽引擎',
                        'rarity': 'A',
                        'profession': 1,
                        'level': 40,
                    },
                },
            ],
            'weapons': [
                {
                    'weapon_id': 14109,
                    'name': '霰落星殿',
                    'rarity': 'S',
                    'profession': 3,
                    'owned': [{'level': 50, 'promotes': 4}],
                },
                {
                    'weapon_id': 14137,
                    'name': '青溟鸟笼',
                    'rarity': 'S',
                    'profession': 6,
                    'owned': [{'level': 20, 'promotes': 1}],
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
                    'owned': [{'level': 40, 'promotes': 3}],
                },
            ],
            'inventory': {'10': 500_000, '300003': 80, '301003': 40, '100941': 2},
            'inventory_by_name': {
                '丁尼': 500_000,
                '资深调查员记录': 80,
                '音擎能源模块': 40,
                '「仓鼠笼」访问器': 2,
                '掌控者认证章': 5,
                '高阶异常认证章': 18,
                '特化冰结芯片': 12,
                '高维数据：蚀梦残铁': 10,
                '浊纹晶质': 2,
            },
            'avatar_materials': {
                '1091': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
                '1371': {'expert_name': '高维数据：淬刺蚀芯', 'weekly_name': '塑炼遗蜕'},
                '1021': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
            },
        }
    )


def main() -> int:
    parser = argparse.ArgumentParser(description='养成材料规划插件 PySide6 独立预览')
    parser.add_argument('--demo', action='store_true', help='预载示例快照')
    parser.add_argument('--live', action='store_true', help='加载 .poc_cache/live_snapshot.json 实机快照')
    parser.add_argument(
        '--theme',
        choices=('light', 'dark'),
        default='light',
        help='预览主题（light / dark）',
    )
    parser.add_argument(
        '--schedule',
        choices=('aggregate', 'sequential', 'phase'),
        default='aggregate',
        help='排程策略（aggregate=合并总算 / sequential=按代理人顺位 / phase=按养成阶段）',
    )
    parser.add_argument(
        '--simulate-progress',
        action='store_true',
        help='写入演示计划并模拟一条龙部分执行，用于预览刷本计划页执行进度',
    )
    parser.add_argument('--width', type=int, default=1200, help='预览窗口宽度（如 1008 模拟宿主 1140 默认内容区）')
    parser.add_argument('--height', type=int, default=840, help='预览窗口高度（如 680 模拟宿主 760 默认内容区）')
    parser.add_argument('--screenshot', type=str, default='', help='无头渲染各分页截图至指定目录后退出')
    args = parser.parse_args()

    from PySide6.QtWidgets import QApplication, QMainWindow
    from qfluentwidgets import Theme, setTheme

    from cultivate_planner.core.models import PlanScheduleMode
    from cultivate_planner.core.snapshot import CultivateSnapshot
    from cultivate_planner.ui.planner_interface import CultivatePlannerInterface

    app = QApplication(sys.argv)
    is_dark = args.theme == 'dark'
    setTheme(Theme.DARK if is_dark else Theme.LIGHT)

    work_dir = ROOT / '.poc_cache' / ('preview_shot_workdir' if args.screenshot else 'preview_workdir')
    ctx = build_fake_ctx(work_dir)

    win = QMainWindow()
    win.setWindowTitle(f'养成材料规划 - 独立预览 ({args.theme} / {args.schedule})')
    win.setStyleSheet(
        'QMainWindow { background-color: #202020; }'
        if is_dark
        else 'QMainWindow { background-color: #f3f3f3; }'
    )
    win.resize(max(800, args.width), max(560, args.height))

    iface = CultivatePlannerInterface(ctx, parent=win)
    win.setCentralWidget(iface)
    iface.on_interface_shown()

    if args.live:
        live_file = ROOT / '.poc_cache' / 'live_snapshot.json'
        if not live_file.exists():
            print(f'未找到实机快照文件：{live_file}', file=sys.stderr)
            return 1
        snap = CultivateSnapshot.from_json_text(live_file.read_text(encoding='utf-8'))
        # 独立截图时先清空旧持久化目标与顺位，避免叠加干扰
        if args.screenshot:
            iface._state.targets.clear()
            iface._state.priority_avatar_ids.clear()
        iface.import_snapshot(snap)
    elif args.demo:
        if args.screenshot:
            iface._state.targets.clear()
            iface._state.priority_avatar_ids.clear()
        iface.import_snapshot(build_demo_snapshot())

    if args.schedule == 'sequential':
        target_sched = PlanScheduleMode.SEQUENTIAL_AGENT.value
    elif args.schedule == 'phase':
        target_sched = PlanScheduleMode.PHASE.value
    else:
        target_sched = PlanScheduleMode.AGGREGATE.value
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, target_sched)

    if args.simulate_progress:
        from cultivate_planner.ui.planner_interface import aggregate_plan_entries

        iface._on_write_plans_clicked()
        charge_cfg = ctx.run_context.get_config(app_id='charge_plan')
        hunt_cfg = ctx.run_context.get_config(app_id='notorious_hunt')
        charge_by_id = {
            str(getattr(item, 'plan_id', '') or ''): item
            for item in getattr(charge_cfg, 'plan_list', []) or []
        }
        hunt_by_id = {
            str(getattr(item, 'plan_id', '') or ''): item
            for item in getattr(hunt_cfg, 'plan_list', []) or []
        }
        written_charge = iface._state.written_charge_plan_ids
        written_hunt = iface._state.written_notorious_hunt_ids
        agg_rows = aggregate_plan_entries(iface._last_summary) if iface._last_summary is not None else []
        charge_rows = [r for r in agg_rows if r.target_plan == 'charge_plan']
        for charge_idx, row in enumerate(charge_rows):
            for target_plan, entry_idx in row.entry_refs:
                if target_plan != 'charge_plan' or entry_idx >= len(written_charge):
                    continue
                item = charge_by_id.get(written_charge[entry_idx])
                if item is None:
                    continue
                if charge_idx == 0:
                    item.run_times = item.plan_times
                elif charge_idx <= 2 and item.plan_times > 1:
                    item.run_times = max(1, item.plan_times // 2)
        for pid in written_hunt:
            hunt_item = hunt_by_id.get(pid)
            if hunt_item is not None and hunt_item.plan_times > 1:
                hunt_item.run_times = 1
                break
        iface._refresh_live_progress(force=True)

    win.show()
    app.processEvents()

    if args.screenshot:
        from PySide6.QtCore import QEventLoop, QTimer

        def _flush(ms: int = 240) -> None:
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()
            app.processEvents()

        # 截图前关闭瞬态导入成功 InfoBar，避免遮挡表格底行，便于完整审阅表格布局
        from qfluentwidgets import InfoBar

        for bar in win.findChildren(InfoBar):
            bar.close()
        _flush(120)

        out_dir = Path(args.screenshot)
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, key in enumerate(('targets', 'plans', 'materials', 'settings')):
            iface.pivot.setCurrentItem(key)
            iface.stack.setCurrentIndex(idx)
            _flush(260)
            pix = win.grab()
            out_path = out_dir / f'{idx + 1}_{key}.png'
            pix.save(str(out_path))
            print(f'已导出截图：{out_path}')

            if key == 'targets' and args.schedule in ('sequential', 'phase'):
                iface._on_target_filter_clicked('enabled')
                _flush(260)
                pq_path = out_dir / '1b_priority_queue.png'
                win.grab().save(str(pq_path))
                print(f'已导出截图：{pq_path}')
                iface._on_target_filter_clicked('owned')
                _flush(120)
        return 0

    print(f'预览窗口已启动，写入的临时 YAML 位于：{work_dir / "config" / "01" / "one_dragon"}')
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
