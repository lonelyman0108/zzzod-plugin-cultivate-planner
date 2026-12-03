"""OneDragon 插件契约合标检查 + PySide6 无头 GUI 与交互回归测试。"""

from __future__ import annotations

import ast
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from one_dragon.utils import os_utils
from zzz_od.application.charge_plan.charge_plan_config import ChargePlanConfig
from zzz_od.application.notorious_hunt.notorious_hunt_config import NotoriousHuntConfig
from zzz_od.game_data.compendium import CompendiumService

from cultivate_planner import const
from cultivate_planner.config import CultivatePlannerConfig
from cultivate_planner.core.snapshot import CultivateSnapshot

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / 'cultivate_planner'
USERSCRIPT_PATH = REPO_ROOT / 'userscript' / 'zzz-onedragon-cultivate-exporter.user.js'
README_PATH = REPO_ROOT / 'README.md'


def _build_headless_interface(tmp_path: Path, monkeypatch):
    """创建隔离落盘的 CultivatePlannerInterface 实例与关联配置。"""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    cs = CompendiumService()
    cs.reload()
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path.joinpath(*parts)))

    configs = {
        'charge_plan': ChargePlanConfig(instance_idx=1, group_id='one_dragon'),
        'notorious_hunt': NotoriousHuntConfig(instance_idx=1, group_id='one_dragon'),
        const.APP_ID: CultivatePlannerConfig(instance_idx=1, group_id='one_dragon'),
    }
    ctx = SimpleNamespace(
        current_instance_idx=1,
        compendium_service=cs,
        team_config=SimpleNamespace(team_list=[SimpleNamespace(idx=0, name='测试一队')]),
        run_context=SimpleNamespace(get_config=lambda app_id, instance_idx=1, group_id='one_dragon': configs[app_id]),
        get_plugin_data_dir=lambda app_id: tmp_path / 'plugin_data' / app_id,
    )

    from cultivate_planner.ui.planner_interface import CultivatePlannerInterface

    iface = CultivatePlannerInterface(ctx)
    iface.resize(1200, 760)
    iface.on_interface_shown()
    app.processEvents()
    return app, iface, configs


def _make_large_snapshot(owned_count: int = 36, unowned_count: int = 4) -> CultivateSnapshot:
    """构造含 30+ 已拥有代理人（含 S/A、满级/未满级、已持有/未持有专属音擎）与未拥有代理人的快照。"""
    avatars: list[dict] = []
    avatar_materials: dict[str, dict[str, str]] = {}
    selected_ids: list[int] = []

    for i in range(owned_count):
        aid = 2000 + i
        is_s = (i % 2 == 0)
        is_maxed = (i % 3 == 0)  # 12 位已达标满级，24 位待培养未满级
        rarity = 'S' if is_s else 'A'
        level = 60 if is_maxed else (40 if i % 4 == 1 else 50)
        promotes = 6 if is_maxed else (4 if level == 40 else 5)
        core_lv = 7 if is_maxed else 5
        sk_lv = 11 if is_maxed else 7
        avatars.append(
            {
                'avatar_id': aid,
                'name': f'代理人{i + 1:02d}',
                'rarity': rarity,
                'element_type': 201 if is_s else 202,
                'profession': 1 if is_s else 3,
                'unlocked': True,
                'level': level,
                'promotes': promotes,
                'rank': 0,
                'skills': {0: sk_lv, 1: sk_lv, 2: sk_lv, 3: sk_lv, 6: sk_lv, 5: core_lv},
            }
        )
        avatar_materials[str(aid)] = {
            'expert_name': '高维数据：蚀梦残铁',
            'weekly_name': '浊纹晶质',
        }
        selected_ids.append(aid)

    for j in range(unowned_count):
        aid = 3000 + j
        avatars.append(
            {
                'avatar_id': aid,
                'name': f'未拥有{j + 1:02d}',
                'rarity': 'S',
                'element_type': 205,
                'profession': 6,
                'unlocked': False,
                'is_teaser': (j == 0),
                'level': 0,
                'promotes': 1,
                'rank': 0,
                'skills': {},
            }
        )

    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-02T18:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '示例绳匠', 'level': 60},
            'selected_avatar_ids': selected_ids,
            'avatars': avatars,
            'weapons': [],
            'inventory': {'10': 5_000_000, '300003': 500},
            'inventory_by_name': {'丁尼': 5_000_000, '资深调查员记录': 500},
            'avatar_materials': avatar_materials,
        }
    )


def test_plugin_manifest_and_store_constraints() -> None:
    """严格对齐 OneDragon 官方插件商店校验规则。"""
    manifest = json.loads((PLUGIN_ROOT / 'plugin.json').read_text(encoding='utf-8'))
    assert PLUGIN_ROOT.name == const.APP_ID == manifest['id']
    assert const.APP_NAME == manifest['name']
    assert manifest['versionCode'] >= 1
    assert set(manifest['risk']) == {'clipboard'}
    assert not (const.DEFAULT_GROUP and const.INTERNAL_APP)

    for forbidden in ('requirements.txt', 'pyproject.toml', 'setup.py'):
        assert not (PLUGIN_ROOT / forbidden).exists(), f'插件包内不得包含 {forbidden}'

    banned_top_imports = {'httpx', 'aiohttp', 'pydantic', 'qrcode', 'requests', 'urllib', 'http', 'socket'}
    for py_file in PLUGIN_ROOT.rglob('*.py'):
        tree = ast.parse(py_file.read_text(encoding='utf-8'), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split('.')[0] not in banned_top_imports, f'{py_file} 导入了禁用包 {alias.name}'
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split('.')[0] not in banned_top_imports, f'{py_file} 导入了禁用包 {node.module}'


def test_app_setting_provider_contract() -> None:
    """校验 AppSettingProvider 声明与惰性界面类一致。"""
    from one_dragon_qt.services.app_setting.app_setting_provider import SettingType

    from cultivate_planner.app_setting import CultivatePlannerAppSetting

    assert CultivatePlannerAppSetting.app_id == const.APP_ID
    assert CultivatePlannerAppSetting.setting_type == SettingType.INTERFACE
    cls = CultivatePlannerAppSetting.get_setting_cls()
    assert cls.__name__ == 'CultivatePlannerInterface'


def test_headless_interface_import_snapshot_and_write_plan(tmp_path: Path, monkeypatch) -> None:
    """无头 Qt 测试：导入快照后全量同步代理人（无增删按钮）→ 离线核算 → 写入真实 YAML 计划。"""
    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)

    # 校验旧的添加/删除/批量导入按钮已彻底移除
    for removed_attr in ('add_target_btn', 'batch_import_btn', 'clear_targets_btn'):
        assert not hasattr(iface, removed_attr), f'应移除冗余控件 {removed_attr}'

    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-02T18:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '示例绳匠', 'level': 60},
            'selected_avatar_ids': [1091],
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
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 5},
                },
                {
                    'avatar_id': 1371,
                    'name': '仪玄',
                    'rarity': 'S',
                    'element_type': 205,
                    'profession': 6,
                    'unlocked': False,
                    'level': 0,
                    'promotes': 1,
                    'rank': 0,
                    'skills': {},
                },
            ],
            'weapons': [],
            'inventory': {'10': 5_000_000, '300003': 500},
            'inventory_by_name': {'丁尼': 5_000_000, '资深调查员记录': 500},
            'avatar_materials': {
                '1091': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'}
            },
        }
    )
    iface.import_snapshot(snap)
    app.processEvents()

    # 全量同步全部 2 位代理人（已拥有 1 位默认启用，未拥有 1 位默认不启用），默认视图「已拥有」展示 1 行
    assert len(iface._state.targets) == 2
    assert iface.target_table.rowCount() == 1
    assert iface.write_plan_btn.isEnabled()
    assert iface.plan_table.rowCount() == 3

    # 配置目标弹窗针对已有代理人不展示选人下拉框
    from cultivate_planner.ui.target_edit_dialog import TargetEditDialog

    dlg = TargetEditDialog(
        snap.avatars,
        snap.weapon_catalog,
        existing=iface._state.targets[0],
        mapped_avatar_ids=set(snap.avatar_materials.keys()),
        parent=iface,
    )
    assert dlg.avatar_combo is None
    assert dlg.build_target().avatar_id == 1091
    dlg.close()

    # 写入 OneDragon 真实 YAML 计划
    iface._on_write_plans_clicked()
    assert any(p.mission_name == '异常演练' for p in configs['charge_plan'].plan_list)
    assert any(p.mission_type_name == '秽蚀·狛野真斗' and p.plan_times == 9 for p in configs['charge_plan'].plan_list)
    assert any(p.mission_type_name == '魇缚者·叶释渊' and p.plan_times == 7 for p in configs['notorious_hunt'].plan_list)

    # 材料缺口过滤验证
    iface.only_lack_cb.setChecked(True)
    lack_rows = iface.material_table.rowCount()
    iface.only_lack_cb.setChecked(False)
    all_rows = iface.material_table.rowCount()
    assert all_rows >= lack_rows > 0

    iface.close()
    app.processEvents()


def test_target_table_scroll_position_preserved_on_bottom_toggle(tmp_path: Path, monkeypatch) -> None:
    """回归测试：30+ 代理人滚至底部后取消勾选与重新勾选最后一行，滚动条不得跳回顶部。"""
    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_large_snapshot(owned_count=36, unowned_count=4)
    iface.import_snapshot(snap)
    iface.show()
    app.processEvents()

    assert iface.target_table.rowCount() == 36
    sb = iface.target_table.verticalScrollBar()
    max_scroll = sb.maximum()
    assert max_scroll > 0, '36 行代理人表格应产生可滚动溢出区域'

    # 滚至最底部
    sb.setValue(max_scroll)
    app.processEvents()
    assert sb.value() == max_scroll

    # 找到最后一行的复选框并取消勾选
    last_visual_row = iface.target_table.rowCount() - 1
    last_handle = next(h for h in iface._target_row_handles.values() if h.visual_row == last_visual_row)
    assert last_handle.checkbox.isChecked()
    last_handle.checkbox.setChecked(False)
    app.processEvents()
    app.processEvents()  # 触发 QTimer.singleShot(0, _deferred_restore)

    assert sb.value() == max_scroll, f'取消勾选最后一行后滚动条跳动：{sb.value()} != {max_scroll}'

    # 重新勾选最后一行，同样不得跳回顶部
    last_handle.checkbox.setChecked(True)
    app.processEvents()
    app.processEvents()
    assert sb.value() == max_scroll, f'重新勾选最后一行后滚动条跳动：{sb.value()} != {max_scroll}'

    # 在「已勾选」筛选视图下滚至底部并取消勾选最后一行（会触发行移除与表格重建），仍应保持底部而非跳回 0
    iface._on_target_filter_clicked('enabled')
    app.processEvents()
    assert iface.target_table.rowCount() == 36
    enabled_max = sb.maximum()
    assert enabled_max > 0
    sb.setValue(enabled_max)
    app.processEvents()

    last_enabled_row = iface.target_table.rowCount() - 1
    last_enabled_handle = next(h for h in iface._target_row_handles.values() if h.visual_row == last_enabled_row)
    last_enabled_handle.checkbox.setChecked(False)
    app.processEvents()
    app.processEvents()

    assert iface.target_table.rowCount() == 35
    assert sb.value() > 0, '在已勾选视图取消勾选最后一行后滚动条不应跳回顶部'
    assert sb.value() == sb.maximum()

    iface.close()
    app.processEvents()


def test_target_filter_pills_and_quick_select_buttons(tmp_path: Path, monkeypatch) -> None:
    """校验 7 个视图筛选胶囊与 5 个快捷勾选按钮的准确筛选与勾选语义。"""
    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_large_snapshot(owned_count=36, unowned_count=4)
    iface.import_snapshot(snap)
    app.processEvents()

    # 1. 7 个视图筛选胶囊：已拥有(36) / S 级(18) / A 级(18) / 待培养(24) / 已勾选(36) / 已达标(12) / 未拥有(4)
    expected_counts = {
        'owned': 36,
        'S': 18,
        'A': 18,
        'pending': 24,
        'enabled': 36,
        'fulfilled': 12,
        'unowned': 4,
    }
    assert not iface.target_filter_pills['unowned'].isHidden()

    for key, exp_rows in expected_counts.items():
        iface.target_filter_pills[key].click()
        app.processEvents()
        assert iface.target_table.rowCount() == exp_rows, f'筛选胶囊 {key} 行数不符'
        # 互斥选中态校验
        for other_key, pill in iface.target_filter_pills.items():
            assert pill.isChecked() is (other_key == key)

    # 切回「已拥有」并测试搜索过滤
    iface.target_filter_pills['owned'].click()
    iface.target_search_edit.setText('代理人01')
    app.processEvents()
    assert iface.target_table.rowCount() == 1
    iface.target_search_edit.clear()
    app.processEvents()
    assert iface.target_table.rowCount() == 36

    # 2. 5 个快捷勾选按钮：只选 S 级 / 只选 A 级 / 仅选未满级 / 全选 / 取消全选
    av_map = {a.avatar_id: a for a in snap.avatars}

    iface.quick_select_s_btn.click()
    app.processEvents()
    enabled_s = [t for t in iface._state.targets if t.enabled]
    assert len(enabled_s) == 18
    assert all(av_map[t.avatar_id].unlocked and av_map[t.avatar_id].rarity == 'S' for t in enabled_s)

    iface.quick_select_a_btn.click()
    app.processEvents()
    enabled_a = [t for t in iface._state.targets if t.enabled]
    assert len(enabled_a) == 18
    assert all(av_map[t.avatar_id].unlocked and av_map[t.avatar_id].rarity == 'A' for t in enabled_a)

    iface.quick_select_unmaxed_btn.click()
    app.processEvents()
    enabled_unmax = [t for t in iface._state.targets if t.enabled]
    assert len(enabled_unmax) == 24
    assert all(av_map[t.avatar_id].unlocked and av_map[t.avatar_id].level < 60 for t in enabled_unmax)

    iface.quick_select_all_btn.click()
    app.processEvents()
    enabled_all = [t for t in iface._state.targets if t.enabled]
    assert len(enabled_all) == 36
    assert all(av_map[t.avatar_id].unlocked for t in enabled_all)

    iface.quick_select_none_btn.click()
    app.processEvents()
    assert sum(1 for t in iface._state.targets if t.enabled) == 0
    assert not iface.write_plan_btn.isEnabled()

    iface.close()
    app.processEvents()


def test_plan_table_aggregates_splits_with_shortfall_badges_and_writes_losslessly(tmp_path: Path, monkeypatch) -> None:
    """校验 Tab 2 按副本关卡聚合渲染结构化缺口徽章，且写入 OneDragon 的拆卡条目完整无损。"""
    from cultivate_planner.ui.planner_interface import aggregate_plan_entries
    from cultivate_planner.ui.styles import ShortfallCellWidget

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)

    # 构造 1 位 40 级未突破火强攻代理人（技能全 1 → 11，核心 0 → F），确保产生 5卡+余卡 拆卡 + 专业挑战 + 恶名狩猎
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-02T18:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '示例绳匠', 'level': 60},
            'selected_avatar_ids': [1041],
            'avatars': [
                {
                    'avatar_id': 1041,
                    'name': '「11号」',
                    'rarity': 'S',
                    'element_type': 201,
                    'profession': 1,
                    'unlocked': True,
                    'level': 40,
                    'promotes': 4,
                    'rank': 0,
                    'skills': {0: 1, 1: 1, 2: 1, 3: 1, 6: 1, 5: 1},
                }
            ],
            'weapons': [],
            'inventory': {'10': 5_000_000, '300003': 500},
            'inventory_by_name': {'丁尼': 5_000_000, '资深调查员记录': 500},
            'avatar_materials': {
                '1041': {'expert_name': '高维数据：拟造核心', 'weekly_name': '浊纹晶质'}
            },
        }
    )
    iface.import_snapshot(snap)
    app.processEvents()

    summary = iface._last_summary
    assert summary is not None

    # 升温测试缺 25绿 + 75蓝 + 175紫 引燃芯片 -> 应拆为 5卡 + 余卡 两条 charge_plan_entries
    fire_raw = [e for e in summary.charge_plan_entries if e.mission_name == '升温测试']
    assert len(fire_raw) == 2
    assert {e.card_num for e in fire_raw} >= {'5'}
    assert all(len(e.shortfall_items) == 3 for e in fire_raw)

    # 按副本关卡聚合后，表格行数应小于原始条目数（同一关卡合并为 1 行）
    agg = aggregate_plan_entries(summary)
    total_raw = len(summary.charge_plan_entries) + len(summary.notorious_hunt_entries)
    assert len(agg) < total_raw
    assert iface.plan_table.rowCount() == len(agg)

    # 校验每一行第 4 列均为结构化 ShortfallCellWidget 且包含非空缺口徽章
    for r in range(iface.plan_table.rowCount()):
        cell = iface.plan_table.cellWidget(r, 4)
        assert isinstance(cell, ShortfallCellWidget)
        assert len(cell._pills) >= 1

    # 校验计划类型过滤胶囊
    iface.plan_filter_pills['charge_plan'].click()
    app.processEvents()
    cp_stage_count = sum(1 for row in agg if row.target_plan == 'charge_plan')
    assert iface.plan_table.rowCount() == cp_stage_count

    iface.plan_filter_pills['notorious_hunt'].click()
    app.processEvents()
    nh_stage_count = sum(1 for row in agg if row.target_plan == 'notorious_hunt')
    assert nh_stage_count == 1
    assert iface.plan_table.rowCount() == nh_stage_count

    iface.plan_filter_pills['all'].click()
    app.processEvents()
    assert iface.plan_table.rowCount() == len(agg)

    # 实际写入 OneDragon 时，所有原始拆卡条目必须 100% 完整无损写入
    iface._on_write_plans_clicked()
    written_charge = configs['charge_plan'].plan_list
    written_hunt = configs['notorious_hunt'].plan_list
    assert len(written_charge) == len(summary.charge_plan_entries)
    assert len(written_hunt) == len(summary.notorious_hunt_entries)
    written_fire = [p for p in written_charge if p.mission_name == '升温测试']
    assert [(p.plan_times, p.card_num) for p in written_fire] == [
        (e.plan_times, e.card_num) for e in fire_raw
    ]

    iface.close()
    app.processEvents()


def test_format_sync_timestamp_and_userscript_local_iso(tmp_path: Path, monkeypatch) -> None:
    """校验 UTC Z / 带时区偏移 / 无时区旧串时间转换，以及采集脚本输出本地时区 ISO 8601。"""
    from cultivate_planner.ui.planner_interface import format_sync_timestamp

    utc_raw = '2026-12-03T01:32:00.000Z'
    expected_from_utc = datetime(2026, 12, 3, 1, 32, tzinfo=UTC).astimezone().strftime('%Y-%m-%d %H:%M')
    assert format_sync_timestamp(utc_raw) == expected_from_utc

    offset_raw = '2026-12-03T10:15:42+08:00'
    expected_from_offset = datetime.fromisoformat(offset_raw).astimezone().strftime('%Y-%m-%d %H:%M')
    assert format_sync_timestamp(offset_raw) == expected_from_offset

    # 无时区信息的旧字符串原样展示（T 换为空格）
    assert format_sync_timestamp('2026-12-03T09:45:12') == '2026-12-03 09:45'
    assert format_sync_timestamp('') == ''
    assert format_sync_timestamp('2026-12-03T11:22_invalid') == '2026-12-03 11:22'

    # 采集脚本不得使用 toISOString() 生成 exported_at，必须输出带本地时区偏移的 ISO 8601
    js_text = USERSCRIPT_PATH.read_text(encoding='utf-8')
    assert 'toISOString' not in js_text, '采集脚本不应使用 toISOString()（会丢失本地时区偏移）'
    assert 'formatLocalIsoTimestamp' in js_text
    assert 'getTimezoneOffset' in js_text

    # 在真实界面导入 UTC Z 快照时，顶部状态徽章应显示本机时区时间
    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': utc_raw,
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '时区测试', 'level': 60},
            'selected_avatar_ids': [1091],
            'avatars': [
                {
                    'avatar_id': 1091,
                    'name': '星见雅',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 3,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'rank': 0,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                }
            ],
            'weapons': [],
            'inventory': {'10': 1000},
            'inventory_by_name': {'丁尼': 1000},
        }
    )
    iface.import_snapshot(snap)
    app.processEvents()
    assert expected_from_utc in iface.status_badge.text()

    # 校验 Tab 2 预计电量列宽与 Tab 3 千万级数值列宽（防 6 位电量与千万级丁尼截断）
    assert iface.plan_table.columnWidth(3) >= 110, f'预计电量列宽偏窄：{iface.plan_table.columnWidth(3)}'
    assert iface.material_table.columnWidth(2) >= 120, f'背包持有列宽偏窄：{iface.material_table.columnWidth(2)}'
    assert iface.material_table.columnWidth(3) >= 120, f'总需求列宽偏窄：{iface.material_table.columnWidth(3)}'
    assert iface.material_table.columnWidth(5) >= 140, f'净缺口列宽偏窄：{iface.material_table.columnWidth(5)}'

    iface.close()
    app.processEvents()


def test_global_ui_copywriting_hygiene() -> None:
    """全局文案卫生检查：禁止夸张营销词、口语黑话、感叹号、第二人称「你」、UI 图标 Emoji 及旧版按钮名残留。"""
    forbidden_patterns: list[tuple[str, str]] = [
        (r'0ms', '夸张技术噱头词 0ms'),
        (r'0\s*延迟', '夸张技术噱头词 0 延迟'),
        (r'一键', '夸张营销词 一键'),
        (r'仅拉', '口语/黑话 仅拉'),
        (r'拉满', '口语/黑话 拉满'),
        (r'满配', '口语/黑话 满配'),
        (r'走免费', '口语 走免费'),
        (r'跟当前', '口语 跟当前'),
        (r'宁可多刷', '口语 宁可多刷'),
        (r'紫书', '口语黑话 紫书'),
        (r'[🐉✅❌]', 'UI 图标 Emoji'),
        (r'！', '全角感叹号'),
        (r'你', '第二人称「你」'),
        (r'全量采集并复制 JSON', '已废弃的 v0.3.0 按钮文案'),
        (r'采集库存并复制 JSON', '已废弃的 v0.2.0 按钮文案'),
    ]

    targets: list[Path] = [
        *sorted(PLUGIN_ROOT.rglob('*.py')),
        PLUGIN_ROOT / 'plugin.json',
        USERSCRIPT_PATH,
        README_PATH,
    ]
    violations: list[str] = []
    for file_path in targets:
        text = file_path.read_text(encoding='utf-8')
        rel = file_path.relative_to(REPO_ROOT)
        for lineno, line in enumerate(text.splitlines(), start=1):
            for pattern, reason in forbidden_patterns:
                if re.search(pattern, line):
                    violations.append(f'{rel}:{lineno} [{reason}] {line.strip()}')

    assert violations == [], '发现违规文案：\n' + '\n'.join(violations)
