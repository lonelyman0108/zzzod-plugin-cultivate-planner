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
    assert set(manifest['risk']) == {'clipboard', 'filesystem'}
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

    # 构造 1 位 40 级未突破火强攻代理人（技能全 1 → 11，核心 0 → F），确保产生 4卡+余卡 拆卡 + 专业挑战 + 恶名狩猎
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

    # 升温测试缺 25绿 + 75蓝 + 175紫 引燃芯片（111 卡）-> 默认每日 240 电量拆为 27×4卡 + 1×3卡 两条 charge_plan_entries
    fire_raw = [e for e in summary.charge_plan_entries if e.mission_name == '升温测试']
    assert len(fire_raw) == 2
    assert {e.card_num for e in fire_raw} == {'4', '3'}
    assert all(len(e.shortfall_items) == 3 for e in fire_raw)

    # 按副本关卡聚合后，表格行数应小于原始条目数（同一关卡合并为 1 行）
    agg = aggregate_plan_entries(summary)
    total_raw = len(summary.charge_plan_entries) + len(summary.notorious_hunt_entries)
    assert len(agg) < total_raw
    assert iface.plan_table.rowCount() == len(agg)

    # 校验每一行第 6 列均为结构化 ShortfallCellWidget 且包含非空缺口徽章
    for r in range(iface.plan_table.rowCount()):
        cell = iface.plan_table.cellWidget(r, 5)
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
    assert iface.plan_table.isColumnHidden(4), '未写入计划时应隐藏执行进度列以保留缺口列宽度'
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


def _make_three_agent_shared_dungeon_snapshot(
    *,
    exported_at: str = '2026-12-03T10:00:00+08:00',
    denny: int = 200_000,
    agent_a_level: int = 40,
    agent_b_core: int = 7,
) -> CultivateSnapshot:
    """构造 3 位代理人快照（A/B 同为火强攻共享副本，C 为冰异常，便于验证顺位与防误合并）。"""
    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': exported_at,
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '顺位测试', 'level': 60},
            'selected_avatar_ids': [1041, 1101, 1091],
            'avatars': [
                {
                    'avatar_id': 1041,
                    'name': '「11号」',
                    'rarity': 'S',
                    'element_type': 201,
                    'profession': 1,
                    'unlocked': True,
                    'level': agent_a_level,
                    'promotes': 4 if agent_a_level <= 40 else 5,
                    'rank': 0,
                    'skills': {0: 5, 1: 5, 2: 5, 3: 5, 6: 5, 5: 2},
                },
                {
                    'avatar_id': 1101,
                    'name': '伊芙琳',
                    'rarity': 'S',
                    'element_type': 201,
                    'profession': 1,
                    'unlocked': True,
                    'level': 40,
                    'promotes': 4,
                    'rank': 0,
                    'skills': {0: 5, 1: 5, 2: 5, 3: 5, 6: 5, 5: agent_b_core},
                },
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
                    'skills': {0: 9, 1: 9, 2: 9, 3: 9, 6: 9, 5: 4},
                },
            ],
            'weapons': [],
            'inventory': {'10': denny, '300003': 30},
            'inventory_by_name': {'丁尼': denny, '资深调查员记录': 30},
            'avatar_materials': {
                '1041': {'expert_name': '高维数据：拟造核心', 'weekly_name': '浊纹晶质'},
                '1101': {'expert_name': '高维数据：拟造核心', 'weekly_name': '塑炼遗蜕'},
                '1091': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '腥风之握'},
            },
        }
    )


def test_sequential_schedule_sync_and_priority_workbench_reorder_persistence(tmp_path: Path, monkeypatch) -> None:
    """校验排程策略 Tab1/Tab4 双向同步、顺位工作台置顶/上下移/拖拽回调、取消勾选恢复原顺位与重导快照保序。"""
    from cultivate_planner.core.models import PlanScheduleMode

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.import_snapshot(snap)
    app.processEvents()

    # 默认合并总算模式：顺位摘要条隐藏、通用资源沉底置灰、「已勾选」仍停留在表格视图
    assert iface._current_schedule_mode() == PlanScheduleMode.AGGREGATE
    assert iface.priority_summary_strip.isHidden()
    assert not iface.common_priority_combo.isEnabled()
    iface._on_target_filter_clicked('enabled')
    app.processEvents()
    assert iface.target_view_stack.currentIndex() == 0

    # 切回「已拥有」，在 Tab 1 切换为「按代理人顺位」，校验 Tab 4 双向同步
    iface._on_target_filter_clicked('owned')
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    assert iface.schedule_mode_combo.currentData() == PlanScheduleMode.SEQUENTIAL_AGENT.value
    assert configs[const.APP_ID].schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT.value
    assert iface.common_priority_combo.isEnabled()
    assert not iface.priority_summary_strip.isHidden()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1041, 1101, 1091]

    # Tab 4 切回合并再切回顺位，校验反向同步
    iface._set_combo_by_data(iface.schedule_mode_combo, PlanScheduleMode.AGGREGATE.value)
    app.processEvents()
    assert iface.schedule_mode_quick_combo.currentData() == PlanScheduleMode.AGGREGATE.value
    assert iface.priority_summary_strip.isHidden()
    iface._set_combo_by_data(iface.schedule_mode_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    assert iface.schedule_mode_quick_combo.currentData() == PlanScheduleMode.SEQUENTIAL_AGENT.value

    # 点击「调整顺位」切入顺位工作台（DraggableList）
    iface.priority_summary_strip.adjust_btn.click()
    app.processEvents()
    assert iface.target_view_stack.currentIndex() == 1
    assert len(iface._priority_cards) == 3
    assert [c.avatar_id for c in iface._priority_cards] == [1041, 1101, 1091]

    # 1) 置顶第 3 位（1091） -> [1091, 1041, 1101]
    iface._priority_cards[2].top_btn.click()
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1091, 1041, 1101]
    assert [c.avatar_id for c in iface._priority_cards] == [1091, 1041, 1101]

    # 2) 下移第 1 位（1091） -> [1041, 1091, 1101]
    iface._priority_cards[0].down_btn.click()
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1041, 1091, 1101]

    # 3) 上移第 3 位（1101） -> [1041, 1101, 1091]
    iface._priority_cards[2].up_btn.click()
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1041, 1101, 1091]

    # 4) 模拟 DraggableList 拖拽：将第 3 位（1091）拖至首位 -> [1091, 1041, 1101]
    assert iface.priority_drag_list is not None
    iface.priority_drag_list._swap_items(2, 0)
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1091, 1041, 1101]
    assert [c.avatar_id for c in iface._priority_cards] == [1091, 1041, 1101]
    assert [c.rank_badge.text() for c in iface._priority_cards] == ['#1', '#2', '#3']

    # 5) 取消勾选排第 2 位的 1041，再重新勾选，必须恢复原顺位 #2
    iface.exit_priority_btn.click()
    app.processEvents()
    assert iface.target_view_stack.currentIndex() == 0
    idx_1041 = next(i for i, t in enumerate(iface._state.targets) if t.avatar_id == 1041)
    iface._on_toggle_target_enabled(idx_1041, False)
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1091, 1101]

    iface._on_toggle_target_enabled(idx_1041, True)
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1091, 1041, 1101]

    # 6) 重新导入更新练度的新快照 + 重新切入页面（on_interface_shown），已排顺位不得被打乱
    snap2 = _make_three_agent_shared_dungeon_snapshot(
        exported_at='2026-12-04T10:00:00+08:00',
        agent_a_level=55,
    )
    iface.import_snapshot(snap2)
    iface.on_interface_shown()
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [1091, 1041, 1101]

    # 7) 重置默认顺位
    iface._on_target_filter_clicked('enabled')
    app.processEvents()
    iface.reset_priority_btn.click()
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == [t.avatar_id for t in iface._state.targets]

    iface.close()
    app.processEvents()


def test_plan_table_sequential_stage_headers_no_cross_agent_merge_and_filter_hides_empty(
    tmp_path: Path, monkeypatch
) -> None:
    """校验顺位模式下 Tab 2 分组头跨列渲染、同名副本不跨角色误合并、丁尼沉底提示与筛选隐藏空分组头。"""
    from cultivate_planner.core.models import PlanScheduleMode
    from cultivate_planner.ui.planner_interface import aggregate_plan_entries
    from cultivate_planner.ui.styles import PlanStageHeaderWidget

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    # 1041(火强攻，需周本) 与 1101(火强攻，核心已 F 无周本) 共享升温测试 / 强攻演练 / 拟造核心
    snap = _make_three_agent_shared_dungeon_snapshot(denny=100_000, agent_b_core=7)
    iface.import_snapshot(snap)
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()

    summary = iface._last_summary
    assert summary is not None
    assert summary.schedule_mode == PlanScheduleMode.SEQUENTIAL_AGENT

    # 聚合结果中，1041 与 1101 的「升温测试」必须各自保留一条（绝不跨角色误合并）
    agg = aggregate_plan_entries(summary)
    fire_chip_rows = [r for r in agg if r.mission_name == '升温测试']
    assert len(fire_chip_rows) == 2
    assert {r.stage_key for r in fire_chip_rows} == {'agent:1041', 'agent:1101'}
    assert any(r.stage_key == 'deferred_common' and r.mission_name == '赏金专项' for r in agg)

    # Tab 2 应包含 3 位代理人 + 全局沉底共 4 个跨列分组头
    headers: list[PlanStageHeaderWidget] = []
    for r in range(iface.plan_table.rowCount()):
        w = iface.plan_table.cellWidget(r, 0)
        if isinstance(w, PlanStageHeaderWidget):
            assert iface.plan_table.columnSpan(r, 0) == 6
            headers.append(w)
    assert len(headers) == 4
    assert headers[0].lead_badge.text() == '#1'
    assert headers[0].status_badge is not None
    assert '丁尼' in headers[0].status_badge.text() and '已沉底' in headers[0].status_badge.text()
    assert headers[-1].lead_badge.text() == '全局沉底'

    # 切换「恶名狩猎」筛选胶囊：1101 核心已 F 无周本缺口、全局沉底无周本，两者分组头均须自动隐藏
    iface.plan_filter_pills['notorious_hunt'].click()
    app.processEvents()
    hunt_headers = [
        iface.plan_table.cellWidget(r, 0)
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
    ]
    assert len(hunt_headers) == 2
    assert [h.title_label.text() for h in hunt_headers] == ['「11号」', '星见雅']

    # 切回合并总算：分组头与跨列全部清空，同类「升温测试」重新合并为单行
    iface.plan_filter_pills['all'].click()
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.AGGREGATE.value)
    app.processEvents()
    agg_merged = aggregate_plan_entries(iface._last_summary)
    assert len([r for r in agg_merged if r.mission_name == '升温测试']) == 1
    assert iface.plan_table.rowCount() == len(agg_merged)
    assert all(
        not isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
        for r in range(iface.plan_table.rowCount())
    )

    iface.close()
    app.processEvents()


def test_sequential_over_30_charge_entries_shows_mild_notice(tmp_path: Path, monkeypatch) -> None:
    """校验体力计划待写入条目超过 30 条时，横幅展示温和专业提示。"""
    from cultivate_planner.core.models import PlanScheduleMode

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_large_snapshot(owned_count=18, unowned_count=0)
    iface.import_snapshot(snap)
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()

    assert iface._last_summary is not None
    assert len(iface._last_summary.charge_plan_entries) > 30
    assert not iface.notice_banner.isHidden()
    notice_txt = iface.notice_banner.body_label.text()
    assert '30 条' in notice_txt
    assert '丁尼与经验全局沉底' in notice_txt
    assert '取消勾选不会丢失已排顺位' in notice_txt

    iface.close()
    app.processEvents()


def test_deep_pursuit_three_state_combo_and_aggregate_fallback(tmp_path: Path, monkeypatch) -> None:
    """校验深度追猎三态下拉框在顺位与合并模式间的选项联动及安全降级。"""
    from cultivate_planner.core.models import DeepPursuitScope, PlanScheduleMode

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot(agent_b_core=2)
    iface.import_snapshot(snap)

    # 合并模式下仅提供「关闭 / 全部已勾选代理人」两项
    agg_values = [iface.deep_pursuit_combo.itemData(i) for i in range(iface.deep_pursuit_combo.count())]
    assert agg_values == [DeepPursuitScope.DISABLED.value, DeepPursuitScope.ALL_AGENTS.value]

    # 切换至顺位模式后解锁三态，选择「仅首位待培养代理人」仅对 #1（1041）生成深度追猎条目
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    seq_values = [iface.deep_pursuit_combo.itemData(i) for i in range(iface.deep_pursuit_combo.count())]
    assert seq_values == [
        DeepPursuitScope.DISABLED.value,
        DeepPursuitScope.FIRST_AGENT.value,
        DeepPursuitScope.ALL_AGENTS.value,
    ]
    iface._set_combo_by_data(iface.deep_pursuit_combo, DeepPursuitScope.FIRST_AGENT.value)
    app.processEvents()
    assert configs[const.APP_ID].deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value
    deep_entries = [
        e for e in iface._last_summary.charge_plan_entries if e.category_name == '恶名狩猎'
    ]
    assert len(deep_entries) == 1
    assert deep_entries[0].avatar_id == 1041

    # 切回合并总算：自动安全降级为「关闭」，防止越权消耗电量
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.AGGREGATE.value)
    app.processEvents()
    assert iface.deep_pursuit_combo.currentData() == DeepPursuitScope.DISABLED.value
    assert configs[const.APP_ID].deep_pursuit_scope == DeepPursuitScope.DISABLED.value
    assert not any(e.category_name == '恶名狩猎' for e in iface._last_summary.charge_plan_entries)

    iface.close()
    app.processEvents()


def test_write_plan_guardrails_overwrite_confirm_and_daily_reset_warning(tmp_path: Path, monkeypatch) -> None:
    """校验未更新快照且旧托管条目已有运行进度时的二次确认防护，以及每日重置只读提醒。"""
    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap1 = _make_three_agent_shared_dungeon_snapshot(exported_at='2026-12-03T10:00:00+08:00')
    iface.import_snapshot(snap1)
    app.processEvents()

    confirm_calls: list[tuple[int, int]] = []
    confirm_result = {'allow': False}

    def _fake_confirm(charge_runs: int, hunt_runs: int) -> bool:
        confirm_calls.append((charge_runs, hunt_runs))
        return confirm_result['allow']

    monkeypatch.setattr(iface, '_confirm_overwrite_running_plans', _fake_confirm)

    # 1) 首次写入无历史进度，直接写入并记录 last_written_snapshot_at
    iface._on_write_plans_clicked()
    assert confirm_calls == []
    assert iface._state.last_written_snapshot_at == '2026-12-03T10:00:00+08:00'
    assert len(configs['charge_plan'].plan_list) > 0

    # 2) 模拟 OneDragon 已跑 2 场体力计划与 1 场恶名狩猎，未更新快照直接再点写入 -> 弹窗拦截且取消不覆盖
    configs['charge_plan'].plan_list[0].run_times = 2
    configs['notorious_hunt'].plan_list[0].run_times = 1
    iface._on_write_plans_clicked()
    assert confirm_calls == [(2, 1)]
    assert configs['charge_plan'].plan_list[0].run_times == 2
    assert configs['notorious_hunt'].plan_list[0].run_times == 1

    # 3) 用户确认覆盖写入 -> 正常替换并清零已运行次数
    confirm_result['allow'] = True
    iface._on_write_plans_clicked()
    assert confirm_calls == [(2, 1), (2, 1)]
    assert configs['charge_plan'].plan_list[0].run_times == 0

    # 4) 重新导入新快照后，即便旧托管条目有运行进度也不再误拦截
    configs['charge_plan'].plan_list[0].run_times = 3
    snap2 = _make_three_agent_shared_dungeon_snapshot(exported_at='2026-12-04T10:00:00+08:00')
    iface.import_snapshot(snap2)
    confirm_calls.clear()
    iface._on_write_plans_clicked()
    assert confirm_calls == []
    assert iface._state.last_written_snapshot_at == '2026-12-04T10:00:00+08:00'

    # 5) OneDragon 开启「每日重置」时，横幅与写入提醒均应给出温和提示
    warnings_caught: list[str] = []
    monkeypatch.setattr(iface, '_notify_warning', lambda msg: warnings_caught.append(msg))
    configs['charge_plan'].daily_reset_plan_times = True
    iface.recalculate_from_snapshot()
    assert '每日重置' in iface.notice_banner.body_label.text()
    iface._on_write_plans_clicked()
    assert any('每日重置' in w for w in warnings_caught)

    iface.close()
    app.processEvents()


def test_card_split_strategy_ui_sync_status_badge_and_write(tmp_path: Path, monkeypatch) -> None:
    """校验拆卡策略在 Tab 2 快捷下拉、Tab 4 设置项、每日电量联动及状态徽章与写入全链路同步。"""
    from cultivate_planner.core.models import CardSplitStrategy

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot(denny=0)
    iface.import_snapshot(snap)
    app.processEvents()

    # 1) 默认每日 240 电量 + 自动匹配 -> 4 卡/场（80 电量，3 场零余留，绿色徽章）
    assert iface.card_split_combo.currentData() == CardSplitStrategy.AUTO_DAILY.value
    assert iface.card_split_quick_combo.currentData() == CardSplitStrategy.AUTO_DAILY.value
    assert '4 卡/场' in iface.card_split_status_badge.text()
    assert '零余留' in iface.card_split_status_badge.text()
    assert iface.card_split_status_badge._tone == 'green'
    sim_240 = [e for e in iface._last_summary.charge_plan_entries if e.category_name == '实战模拟室']
    assert sim_240 and all(int(e.card_num) <= 4 for e in sim_240)
    assert any(e.card_num == '4' for e in sim_240)

    # 2) 将每日估算电量调为 300（含浓缩咖啡+60）-> 自动切换为 5 卡/场（100 电量，3 场零余留）
    iface.daily_stamina_spin.setValue(300)
    app.processEvents()
    assert '5 卡/场' in iface.card_split_status_badge.text()
    assert '零余留' in iface.card_split_status_badge.text()
    assert iface.card_split_status_badge._tone == 'green'
    sim_300 = [e for e in iface._last_summary.charge_plan_entries if e.category_name == '实战模拟室']
    assert any(e.card_num == '5' for e in sim_300)

    # 3) 调回 240 并在 Tab 2 快捷下拉手动固定 5 卡 -> 同步至 Tab 4 与配置，徽章转为琥珀提示每日余留 40 电量
    iface.daily_stamina_spin.setValue(240)
    app.processEvents()
    iface._set_combo_by_data(iface.card_split_quick_combo, CardSplitStrategy.FIXED_5.value)
    app.processEvents()
    assert iface.card_split_combo.currentData() == CardSplitStrategy.FIXED_5.value
    assert configs[const.APP_ID].card_split_strategy == CardSplitStrategy.FIXED_5.value
    assert '5 卡/场' in iface.card_split_status_badge.text()
    assert '余留 40 电量' in iface.card_split_status_badge.text()
    assert iface.card_split_status_badge._tone == 'amber'
    assert '每日余 40' in iface.plan_meta_label.text()

    # 4) 在 Tab 4 切换为固定 1 卡 -> 同步回 Tab 2，全部实战模拟室条目均变为单卡 20 电量并完整写入 OneDragon
    iface._set_combo_by_data(iface.card_split_combo, CardSplitStrategy.FIXED_1.value)
    app.processEvents()
    assert iface.card_split_quick_combo.currentData() == CardSplitStrategy.FIXED_1.value
    assert configs[const.APP_ID].card_split_strategy == CardSplitStrategy.FIXED_1.value
    assert '1 卡/场' in iface.card_split_status_badge.text()
    assert iface.card_split_status_badge._tone == 'green'
    sim_1 = [e for e in iface._last_summary.charge_plan_entries if e.category_name == '实战模拟室']
    assert sim_1 and all(e.card_num == '1' for e in sim_1)

    iface._on_write_plans_clicked()
    written_sim = [p for p in configs['charge_plan'].plan_list if p.category_name == '实战模拟室']
    assert written_sim and all(p.card_num == '1' for p in written_sim)

    iface.close()
    app.processEvents()


def test_reopen_and_restart_auto_loads_last_imported_snapshot(tmp_path: Path, monkeypatch) -> None:
    """校验导入一次快照后，重开同实例、重启新建界面、showEvent 兜底及导入弹窗回看均自动保留上次内容。"""
    from cultivate_planner.ui.planner_interface import CultivatePlannerInterface
    from cultivate_planner.ui.snapshot_import_dialog import SnapshotImportDialog

    app, iface1, _configs = _build_headless_interface(tmp_path, monkeypatch)
    ctx = iface1.ctx

    snap = _make_three_agent_shared_dungeon_snapshot(exported_at='2026-12-10T08:05:00+08:00', denny=150_000)
    iface1.import_snapshot(snap)
    app.processEvents()
    assert '顺位测试' in iface1.status_badge.text()
    assert iface1.target_table.rowCount() == 3
    assert iface1.plan_table.rowCount() > 0
    expected_stamina = iface1._last_summary.total_stamina

    # 取消勾选第 2 位代理人并持久化，确认重开后保留勾选状态
    iface1._on_toggle_target_enabled(1, False)
    app.processEvents()
    expected_after_toggle = iface1._last_summary.total_stamina
    assert expected_after_toggle < expected_stamina

    # 1) 同一缓存实例再次触发 on_interface_shown（模拟从 PageStackWrapper 返回后再进入）
    iface1.on_interface_shown()
    app.processEvents()
    assert '顺位测试' in iface1.status_badge.text()
    assert iface1._last_summary.total_stamina == expected_after_toggle
    assert sum(1 for t in iface1._state.targets if t.enabled) == 2

    # 2) 全新 CultivatePlannerInterface 实例（模拟重启 OneDragon 或另一页面入口首次打开）
    iface2 = CultivatePlannerInterface(ctx)
    iface2.resize(1200, 760)
    iface2.on_interface_shown()
    app.processEvents()
    assert iface2._snapshot is not None
    assert '顺位测试' in iface2.status_badge.text()
    assert iface2.target_table.rowCount() == 3
    assert sum(1 for t in iface2._state.targets if t.enabled) == 2
    assert iface2._last_summary.total_stamina == expected_after_toggle

    # 3) 未显式调用 on_interface_shown，仅通过 show() 显示时，showEvent 兜底自动加载上次快照
    iface3 = CultivatePlannerInterface(ctx)
    iface3.resize(1200, 760)
    iface3.show()
    app.processEvents()
    assert iface3._snapshot is not None
    assert '顺位测试' in iface3.status_badge.text()
    assert iface3._last_summary.total_stamina == expected_after_toggle

    # 4) 导入弹窗支持一键回看/载入上次已保存快照
    raw_saved = iface2._get_store().load_snapshot_raw_text(ctx.current_instance_idx)
    dlg = SnapshotImportDialog(parent=iface2, last_json=raw_saved, last_summary=iface2.status_badge.text())
    assert not dlg.load_last_btn.isHidden()
    dlg.load_last_btn.click()
    app.processEvents()
    assert dlg.parsed_snapshot is not None
    assert len(dlg.parsed_snapshot.avatars) == 3
    dlg.close()

    # 5) 若磁盘快照损坏，重新打开时应在横幅清晰提示而非静默无提示
    snap_path = iface2._get_store().snapshot_file(ctx.current_instance_idx)
    snap_path.write_text('{corrupted', encoding='utf-8')
    iface4 = CultivatePlannerInterface(ctx)
    iface4.on_interface_shown()
    app.processEvents()
    assert iface4._snapshot is None
    assert 'snapshot_01.json' in iface4.notice_banner.body_label.text()

    for w in (iface1, iface2, iface3, iface4):
        w.close()
    app.processEvents()


def test_plan_execution_progress_strip_rows_and_stage_headers(tmp_path: Path, monkeypatch) -> None:
    """校验刷本计划页读取一条龙实时 run_times：未写入提示、总进度条、行内进度与分组头进度。"""
    from cultivate_planner.core.models import PlanScheduleMode
    from cultivate_planner.ui.planner_interface import aggregate_plan_entries
    from cultivate_planner.ui.styles import PlanProgressCell, PlanStageHeaderWidget

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.import_snapshot(snap)
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    assert iface._last_summary is not None

    # 1) 写入前：总览条提示尚未写入且隐藏空进度条，表格隐藏「执行进度」列以保持缺口列宽裕
    assert iface.plan_progress_strip._state == 'empty'
    assert '尚未写入计划' in iface.plan_progress_strip.detail_label.text()
    assert iface.plan_progress_strip.percent_label.isHidden()
    assert iface.plan_progress_strip.progress_bar.isHidden()
    assert iface.plan_table.isColumnHidden(4)

    # 2) 写入计划后：展开「执行进度」列，总览条进入待执行状态 0%
    iface._on_write_plans_clicked()
    app.processEvents()
    strip = iface.plan_progress_strip
    assert not hasattr(iface, '_progress_timer')  # 已移除定时轮询，改为打开/切页/手动刷新
    assert iface._progress_report.is_tracked
    assert not iface.plan_table.isColumnHidden(4)
    assert iface.plan_table.columnWidth(4) >= 100, f'执行进度列宽偏窄：{iface.plan_table.columnWidth(4)}'
    assert strip._state == 'pending'
    assert strip.percent_label.text() == '0%'
    assert '尚未开始执行' in strip.detail_label.text()
    assert all(
        iface.plan_table.cellWidget(r, 4)._status == 'pending'
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 4), PlanProgressCell)
    )

    # 3) 模拟一条龙执行：按 written_charge_plan_ids 查表完成首个聚合行，并让另一个多场条目推进 1 场
    charge_cfg = configs['charge_plan']
    hunt_cfg = configs['notorious_hunt']
    charge_by_id = {str(p.plan_id): p for p in charge_cfg.plan_list}
    hunt_by_id = {str(p.plan_id): p for p in hunt_cfg.plan_list}
    written_charge = iface._state.written_charge_plan_ids
    agg = aggregate_plan_entries(iface._last_summary)
    first_charge_row = next(r for r in agg if r.target_plan == 'charge_plan')
    for target_plan, idx in first_charge_row.entry_refs:
        if target_plan == 'charge_plan' and idx < len(written_charge):
            item = charge_by_id.get(written_charge[idx])
            if item is not None:
                item.run_times = item.plan_times
    partial_row = next(
        (
            r
            for r in agg
            if r is not first_charge_row
            and r.total_runs > 1
            and r.target_plan == 'charge_plan'
        ),
        None,
    )
    if partial_row is not None:
        for target_plan, idx in partial_row.entry_refs[:1]:
            if target_plan == 'charge_plan' and idx < len(written_charge):
                item = charge_by_id.get(written_charge[idx])
                if item is not None:
                    item.run_times = 1
    for pid in iface._state.written_notorious_hunt_ids:
        hunt_item = hunt_by_id.get(pid)
        if hunt_item is not None:
            hunt_item.run_times = 1
            break

    # 仅切回「刷本计划」分页即自动触发一次进度读取（无需额外点击刷新按钮）
    iface.pivot.setCurrentItem('plans')
    iface.stack.setCurrentIndex(1)
    app.processEvents()

    report = iface._progress_report
    assert report.executed_runs > 0
    assert strip._state == 'running'
    assert strip.percent_label.text().endswith('%') and strip.percent_label.text() != '0%'
    assert 0 < strip.progress_bar.value() < 1000
    assert '已执行' in strip.detail_label.text()
    assert '剩余电量' in strip.detail_label.text()

    progress_cells = [
        iface.plan_table.cellWidget(r, 4)
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 4), PlanProgressCell)
    ]
    statuses = {c._status for c in progress_cells}
    assert 'done' in statuses
    if partial_row is not None:
        assert 'running' in statuses
    done_cell = next(c for c in progress_cells if c._status == 'done')
    assert done_cell._bar is not None and done_cell._bar.value() == 1000
    assert done_cell._executed == done_cell._planned

    # 4) 顺位模式分组头展示精简进度徽章（不再重复「本段」前缀，0 场不挂徽章）
    headers = [
        iface.plan_table.cellWidget(r, 0)
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
    ]
    assert headers
    header_badges = [h.progress_badge for h in headers if h.progress_badge is not None]
    assert header_badges
    assert all(not b.text().startswith('本段') for b in header_badges)
    assert any(b.text() == '已完成' or b.text().endswith(' 场') for b in header_badges)

    # 5) 切换深色主题后再切回浅色，确保新进度组件刷新无异常
    from qfluentwidgets import Theme, setTheme

    setTheme(Theme.DARK)
    iface._on_theme_changed()
    app.processEvents()
    setTheme(Theme.LIGHT)
    iface._on_theme_changed()
    app.processEvents()

    # 6) 模拟全部完成：总览条切换为 100% 绿色完成态
    for item in [*charge_cfg.plan_list, *hunt_cfg.plan_list]:
        item.run_times = item.plan_times
    iface.plan_progress_strip.refresh_btn.click()
    app.processEvents()
    assert strip._state == 'done'
    assert strip.percent_label.text() == '100%'
    assert strip.progress_bar.value() == 1000
    assert '全部完成' in strip.detail_label.text()

    # 7) 改动核算方案但尚未重新写入：隐藏进度列并提示先写入新方案
    from cultivate_planner.core.models import CardSplitStrategy

    iface._set_combo_by_data(iface.card_split_quick_combo, CardSplitStrategy.FIXED_1.value)
    app.processEvents()
    assert not iface._progress_report.is_tracked
    assert strip._state == 'empty'
    assert strip.percent_label.isHidden()
    assert '已变更' in strip.detail_label.text()
    assert iface.plan_table.isColumnHidden(4)

    iface.close()
    app.processEvents()


def test_background_app_write_prevents_stale_overwrite_and_orphans(tmp_path: Path, monkeypatch) -> None:
    """回归：后台真实 CultivatePlannerApp 写入后，常驻 UI 刷新、改目标保存及重新写入均不反写覆盖或产生孤儿计划。"""
    import importlib
    import sys
    import types
    from dataclasses import dataclass

    from cultivate_planner.core.models import PlanWriteMode

    @dataclass
    class _FakeOpResult:
        is_success: bool
        status: str = ''

    class _FakeZApplication:
        def __init__(self, ctx, **_kwargs) -> None:
            self.ctx = ctx

        def round_success(self, status: str = '') -> _FakeOpResult:
            return _FakeOpResult(True, status)

        def round_fail(self, status: str = '') -> _FakeOpResult:
            return _FakeOpResult(False, status)

    fake_node = types.ModuleType('one_dragon.base.operation.operation_node')
    fake_node.operation_node = lambda **_kw: (lambda fn: fn)  # type: ignore[attr-defined]
    fake_rr = types.ModuleType('one_dragon.base.operation.operation_round_result')
    fake_rr.OperationRoundResult = _FakeOpResult  # type: ignore[attr-defined]
    fake_zapp = types.ModuleType('zzz_od.application.zzz_application')
    fake_zapp.ZApplication = _FakeZApplication  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, 'one_dragon.base.operation.operation_node', fake_node)
    monkeypatch.setitem(sys.modules, 'one_dragon.base.operation.operation_round_result', fake_rr)
    monkeypatch.setitem(sys.modules, 'zzz_od.application.zzz_application', fake_zapp)
    sys.modules.pop('cultivate_planner.app', None)
    app_mod = importlib.import_module('cultivate_planner.app')
    CultivatePlannerApp = app_mod.CultivatePlannerApp

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.import_snapshot(snap)
    iface._on_write_plans_clicked()
    app.processEvents()
    old_ids = list(iface._state.written_charge_plan_ids)
    assert old_ids
    expected_count = len(configs['charge_plan'].plan_list)

    # 开启 auto_write_on_run 并直接执行真实后台应用 sync_and_update_plans()（无需伪造 mtime 拨快）
    planner_cfg = configs[const.APP_ID]
    planner_cfg.auto_write_on_run = True
    planner_cfg.write_mode = PlanWriteMode.MANAGED_REPLACE.value
    bg_app = CultivatePlannerApp(iface.ctx, instance_idx=1)
    bg_res = bg_app.sync_and_update_plans()
    assert bg_res.is_success

    store = iface._get_store()
    bg_state = store.load(1)
    bg_written_ids = list(bg_state.written_charge_plan_ids)
    assert bg_written_ids and bg_written_ids != old_ids
    assert len(configs['charge_plan'].plan_list) == expected_count

    # 1) 用户在旧常驻页面未刷新时直接保存 UI 改动（如勾选/修改状态），不应覆盖磁盘上后台刚写入的托管 ID
    iface._state.strip_mindscape_bonus = False
    iface._save_state()
    after_ui_save = store.load(1)
    assert after_ui_save.written_charge_plan_ids == bg_written_ids
    assert after_ui_save.managed_charge_plan_ids == bg_state.managed_charge_plan_ids

    # 2) 后台再次写入一批新 ID 后，界面未先点刷新而直接点「写入计划」，也应先合并最新托管 ID 替换干净（零孤儿）
    bg_res2 = bg_app.sync_and_update_plans()
    assert bg_res2.is_success
    bg_written_ids2 = list(store.load(1).written_charge_plan_ids)
    assert bg_written_ids2 != bg_written_ids
    iface._on_write_plans_clicked()
    app.processEvents()
    assert len(configs['charge_plan'].plan_list) == expected_count

    # 3) 后台第三次写入并推进首项 1 场，界面点击刷新自动重载新批次并显示正确进度
    bg_res3 = bg_app.sync_and_update_plans()
    assert bg_res3.is_success
    bg_written_ids3 = list(store.load(1).written_charge_plan_ids)
    configs['charge_plan'].plan_list[0].run_times = 1
    iface.plan_progress_strip.refresh_btn.click()
    app.processEvents()
    assert iface._state.written_charge_plan_ids == bg_written_ids3
    assert iface._progress_report.is_tracked
    assert iface._progress_report.executed_runs >= 1

    iface.close()
    app.processEvents()


def test_new_snapshot_same_fingerprint_and_legacy_empty_hash_do_not_reuse_old_progress(
    tmp_path: Path, monkeypatch
) -> None:
    """回归：导入新快照即使核算指纹碰巧相同，以及老状态无方案指纹时，均不得误沿用旧快照进度。"""
    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap1 = _make_three_agent_shared_dungeon_snapshot()
    snap1.exported_at = '2026-12-26T10:00:00+08:00'
    iface.import_snapshot(snap1)
    iface._on_write_plans_clicked()
    app.processEvents()

    # 将旧快照的全部托管计划置为 100% 完成
    for item in [*configs['charge_plan'].plan_list, *configs['notorious_hunt'].plan_list]:
        item.run_times = item.plan_times
    iface._refresh_live_progress(force=True)
    assert iface._progress_report.ratio == 1.0

    # 1) 导入一份时间戳不同但缺口完全一致的新快照（指纹相同）→ 未重新写入前必须判定不同步，不得显示 100%
    snap2 = _make_three_agent_shared_dungeon_snapshot()
    snap2.exported_at = '2026-12-27T10:00:00+08:00'
    iface.import_snapshot(snap2)
    app.processEvents()
    assert not iface._progress_report.is_tracked
    assert iface.plan_progress_strip._state == 'empty'
    assert iface.plan_table.isColumnHidden(4)
    assert '已变更' in iface.plan_progress_strip.detail_label.text()

    # 2) 老版本升级状态（无 last_written_plan_hash，即使同时间戳）也不应盲目放行
    iface._on_write_plans_clicked()
    iface._state.last_written_plan_hash = ''
    iface._refresh_live_progress(force=True)
    assert not iface._progress_report.is_tracked
    assert iface.plan_table.isColumnHidden(4)

    iface.close()
    app.processEvents()


def test_host_default_window_populated_layout_zero_overflow(tmp_path: Path, monkeypatch) -> None:
    """回归：在宿主默认窗口等价内容区（1008×680）下，有大额库存、6 字技能芯片与单位说明时零裁切零溢出。"""
    from PySide6.QtWidgets import QMainWindow

    from cultivate_planner.ui.styles import (
        PlanProgressCell,
        ShortfallBadgeItem,
        ShortfallCellWidget,
    )

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    win = QMainWindow()
    win.resize(1008, 680)
    win.setCentralWidget(iface)
    try:
        win.show()
        snap = _make_three_agent_shared_dungeon_snapshot()
        snap.inventory_by_name['丁尼'] = 18_543_210
        snap.inventory_by_name['资深调查员记录'] = 1_240
        snap.inventory_by_name['音擎能源模块'] = 1_050
        snap.inventory_by_name['「仓鼠笼」访问器'] = 18
        iface.import_snapshot(snap)
        iface.pivot.setCurrentItem('plans')
        iface.stack.setCurrentIndex(1)
        iface._on_write_plans_clicked()
        app.processEvents()

        # 1) 有大额库存数据时，库存信息条 + 右侧「养成页与脚本」下拉按钮不得超出容器宽度
        assert iface.inventory_strip.minimumSizeHint().width() <= iface.inventory_strip.width()

        # 2) 展开「执行进度」列后，第 4 列进度格与第 5 列缺口格均不超出所在列宽
        col4_w = iface.plan_table.columnWidth(4)
        col5_w = iface.plan_table.columnWidth(5)
        assert not iface.plan_table.isColumnHidden(4)
        assert col4_w >= 104
        for r in range(iface.plan_table.rowCount()):
            w4 = iface.plan_table.cellWidget(r, 4)
            if isinstance(w4, PlanProgressCell):
                assert w4.minimumSizeHint().width() <= col4_w
            w5 = iface.plan_table.cellWidget(r, 5)
            if isinstance(w5, ShortfallCellWidget):
                assert w5.minimumSizeHint().width() <= col5_w

        # 3) 显式校验 6 字技能芯片三阶组合与带长单位说明的经验书行均不超出第 5 列实测宽度
        chip_cell = ShortfallCellWidget(
            items=[
                ShortfallBadgeItem(name='基础电击芯片', lack=18, tier=1),
                ShortfallBadgeItem(name='进阶电击芯片', lack=45, tier=2),
                ShortfallBadgeItem(name='特化电击芯片', lack=165, tier=3),
            ],
            category_name='实战模拟室',
        )
        exp_cell = ShortfallCellWidget(
            items=[
                ShortfallBadgeItem(
                    name='资深调查员记录',
                    lack=250,
                    tier=3,
                    unit='（折合 750,000 经验）',
                ),
            ],
            category_name='实战模拟室',
        )
        assert chip_cell.minimumSizeHint().width() <= col5_w
        assert exp_cell.minimumSizeHint().width() <= col5_w

        # 4) 开启宿主循环模式时，总览条 tooltip 包含循环清零提示
        configs['charge_plan'].loop = True
        iface._refresh_live_progress(force=True)
        assert '循环' in iface.plan_progress_strip.toolTip()

        # 5) 全部写入条目因未收录被跳过时，总览条给出跳过说明且表格展示「已跳过」徽章而非误报未找到
        assert iface._last_summary is not None
        iface._state.written_charge_plan_ids = [''] * len(iface._last_summary.charge_plan_entries)
        iface._state.written_notorious_hunt_ids = [''] * len(iface._last_summary.notorious_hunt_entries)
        iface._refresh_live_progress(force=True)
        assert iface._progress_report.all_skipped
        assert '暂未在 OneDragon 副本库收录' in iface.plan_progress_strip.detail_label.text()
        assert not iface.plan_table.isColumnHidden(4)
        skipped_cells = [
            iface.plan_table.cellWidget(r, 4)
            for r in range(iface.plan_table.rowCount())
            if isinstance(iface.plan_table.cellWidget(r, 4), PlanProgressCell)
        ]
        assert skipped_cells and all(c._badge is not None and c._badge.text() == '已跳过' for c in skipped_cells)
    finally:
        win.close()
        app.processEvents()


def test_aggregate_plan_entries_refs_and_progress_sum_not_duplicated() -> None:
    """回归：同聚合行的首个条目曾被重复计入 entry_refs，导致进度分子分母翻倍。"""
    from types import SimpleNamespace

    from cultivate_planner.bridge.plan_progress import build_plan_progress
    from cultivate_planner.core.models import DungeonFarmEntry, PlanCalculationSummary
    from cultivate_planner.ui.planner_interface import aggregate_plan_entries

    def make_entry(card_num: str, plan_times: int) -> DungeonFarmEntry:
        return DungeonFarmEntry(
            target_plan='charge_plan',
            category_name='实战模拟室',
            mission_type_name='代理人技能',
            mission_name='以太',
            plan_times=plan_times,
            card_num=card_num,
            stamina_per_run=80,
            total_stamina=80 * plan_times,
            stage_key='agent:1',
        )

    summary = PlanCalculationSummary(
        charge_plan_entries=[make_entry('4', 22), make_entry('2', 1)],
        total_stamina=80 * 23,
    )
    rows = aggregate_plan_entries(summary)
    assert len(rows) == 1
    row = rows[0]
    assert row.entry_refs == [('charge_plan', 0), ('charge_plan', 1)]
    assert len(row.splits) == 2
    assert row.total_runs == 23

    live = [
        SimpleNamespace(
            plan_id='c1', run_times=13, plan_times=22, card_num='4',
            category_name='实战模拟室', mission_type_name='代理人技能', mission_name='以太',
        ),
        SimpleNamespace(
            plan_id='c2', run_times=0, plan_times=1, card_num='2',
            category_name='实战模拟室', mission_type_name='代理人技能', mission_name='以太',
        ),
    ]
    report = build_plan_progress(
        summary,
        charge_config=SimpleNamespace(plan_list=live),
        managed_charge_ids=['c1', 'c2'],
    )
    assert report.sum_refs(row.entry_refs) == (13, 23, True)
    assert report.executed_runs == 13
    assert report.total_runs == 23
    assert round(report.ratio * 100) == 57

def test_header_has_official_guide_links(tmp_path: Path, monkeypatch) -> None:
    """校验头部以紧凑下拉按钮提供国服 / 国际服官方养成页与脚本配置入口且不撑爆宿主 1140×760 默认宽度。"""
    app, iface, _ = _build_headless_interface(tmp_path, monkeypatch)
    try:
        assert iface.official_guide_btn.text() == '养成页与脚本'
        assert '国服' in iface.official_cn_action.text()
        assert iface.official_cn_action.data() == (
            'https://act.mihoyo.com/zzz/gt/character-builder-h/index.html'
        )
        assert '国际服' in iface.official_global_action.text()
        assert iface.official_global_action.data() == (
            'https://act.hoyolab.com/zzz/gt/character-builder-h/index.html'
        )
        assert '采集脚本' in iface.install_userscript_action.text()
        assert iface.official_guide_btn.menu() is not None
        assert iface.inventory_strip.minimumSizeHint().width() <= 960
    finally:
        iface.close()
        app.processEvents()


def test_userscript_guide_dialog_and_import_dialog_entry(tmp_path: Path, monkeypatch) -> None:
    """校验三步采集脚本配置引导弹窗的按钮、复制安装链与导入弹窗入口。"""
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication

    from cultivate_planner.ui.snapshot_import_dialog import SnapshotImportDialog
    from cultivate_planner.ui.userscript_guide_dialog import UserscriptGuideDialog

    app, iface, _ = _build_headless_interface(tmp_path, monkeypatch)
    opened_urls: list[str] = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: (opened_urls.append(url.toString()), True)[1])

    guide_dlg = UserscriptGuideDialog(parent=iface)
    import_dlg = SnapshotImportDialog(parent=iface, on_open_guide=lambda: opened_urls.append('guide_called'))
    try:
        # 1) 三个步骤按钮均能正确指向对应官方/镜像地址
        guide_dlg.scriptcat_btn.click()
        guide_dlg.tampermonkey_btn.click()
        guide_dlg.install_jsdelivr_btn.click()
        guide_dlg.install_github_btn.click()
        guide_dlg.open_cn_btn.click()
        guide_dlg.open_global_btn.click()
        assert opened_urls == [
            const.SCRIPTCAT_HOME_URL,
            const.TAMPERMONKEY_HOME_URL,
            const.USERSCRIPT_JSDELIVR_URL,
            const.USERSCRIPT_GITHUB_RAW_URL,
            const.OFFICIAL_GUIDE_CN_URL,
            const.OFFICIAL_GUIDE_GLOBAL_URL,
        ]

        # 2) 复制安装链接写入剪贴板并即时更新状态反馈
        guide_dlg.copy_link_btn.click()
        cb = QApplication.clipboard()
        assert cb is not None and cb.text() == const.USERSCRIPT_JSDELIVR_URL
        assert '已复制脚本安装链接' in guide_dlg.status_label.text()

        # 3) 导入快照弹窗内提供「安装采集脚本」快捷按钮
        assert import_dlg.guide_btn.text() == '安装采集脚本'
        import_dlg.guide_btn.click()
        assert opened_urls[-1] == 'guide_called'

        # 4) 浏览器拉起失败时给出警告提示而非误报成功；支持主题热切换且隐藏取消按钮
        monkeypatch.setattr(QDesktopServices, 'openUrl', lambda _url: False)
        guide_dlg.scriptcat_btn.click()
        assert '未能自动拉起默认浏览器' in guide_dlg.status_label.text()
        assert guide_dlg.cancelButton.isHidden()

        from qfluentwidgets import Theme, setTheme

        setTheme(Theme.DARK)
        guide_dlg.refresh_theme()
        setTheme(Theme.LIGHT)
        guide_dlg.refresh_theme()
    finally:
        guide_dlg.close()
        import_dlg.close()
        iface.close()
        app.processEvents()


# ─── 按养成阶段：界面入口/选项同步/重启恢复(A09)与状态进度展示(A07/A11) ────


def test_phase_schedule_ui_controls_strip_headers_and_restart(tmp_path: Path, monkeypatch) -> None:
    """A07/A09：阶段模式入口与选项双向同步、摘要条与分组头、重启恢复阶段偏好且不丢顺位/追猎设置。"""
    from cultivate_planner.core.models import (
        CommonResourcePriority,
        DeepPursuitScope,
        PhaseDennyPriority,
        PhaseOrder,
        PlanScheduleMode,
    )
    from cultivate_planner.ui.planner_interface import (
        DEEP_PURSUIT_OPTIONS_AGGREGATE,
        CultivatePlannerInterface,
    )
    from cultivate_planner.ui.styles import PlanStageHeaderWidget

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    cfg = configs[const.APP_ID]
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.import_snapshot(snap)
    app.processEvents()

    # 默认合并总算：阶段快捷行隐藏、设置页阶段控件禁用、阶段摘要条隐藏
    assert iface._current_schedule_mode() == PlanScheduleMode.AGGREGATE
    assert iface.phase_quick_row.isHidden()
    assert not iface.phase_order_editor.isEnabled()
    assert not iface.phase_order_quick_editor.isEnabled()
    assert not iface.phase_denny_combo.isEnabled()
    assert iface.plan_phase_strip.isHidden()

    # 先在顺位模式下配置通用资源跟随、深度追猎仅首位、并调整顺位，再切到阶段模式
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    iface._set_combo_by_data(iface.common_priority_combo, CommonResourcePriority.FOLLOW_AGENT.value)
    iface._set_combo_by_data(iface.deep_pursuit_combo, DeepPursuitScope.FIRST_AGENT.value)
    iface._on_target_filter_clicked('enabled')
    app.processEvents()
    iface.priority_summary_strip.adjust_btn.click()
    app.processEvents()
    iface._priority_cards[2].top_btn.click()
    app.processEvents()
    ordered_before = [t.avatar_id for t in iface._state.ordered_enabled_targets()]
    assert ordered_before == [1091, 1041, 1101]
    assert cfg.common_resource_priority == CommonResourcePriority.FOLLOW_AGENT.value
    assert cfg.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value

    # 切到「按养成阶段（全体等级优先）」：快捷与设置页下拉同步，配置落盘
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.PHASE.value)
    app.processEvents()
    assert iface._current_schedule_mode() == PlanScheduleMode.PHASE
    assert iface.schedule_mode_combo.currentData() == PlanScheduleMode.PHASE.value
    assert cfg.schedule_mode == PlanScheduleMode.PHASE.value
    assert not iface.phase_quick_row.isHidden()
    assert iface.phase_order_editor.isEnabled()
    assert iface.phase_order_quick_editor.isEnabled()
    assert iface.phase_denny_combo.isEnabled()
    assert not iface.common_priority_combo.isEnabled()
    assert not iface.priority_summary_strip.isHidden()  # 阶段模式复用「培养顺位」摘要条
    assert iface.target_view_stack.currentIndex() == 0

    # 阶段模式不提供 FIRST_AGENT 选项且按 DISABLED 生效，但顺位模式的偏好值不被覆盖
    deep_items = [
        iface.deep_pursuit_combo.itemData(i) for i in range(iface.deep_pursuit_combo.count())
    ]
    assert deep_items == [val for _, val in DEEP_PURSUIT_OPTIONS_AGGREGATE]
    assert DeepPursuitScope.FIRST_AGENT.value not in deep_items
    assert iface.deep_pursuit_combo.currentData() == DeepPursuitScope.DISABLED.value
    assert iface._current_deep_pursuit_scope() == DeepPursuitScope.DISABLED
    assert cfg.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value
    assert cfg.common_resource_priority == CommonResourcePriority.FOLLOW_AGENT.value

    summary = iface._last_summary
    assert summary is not None and summary.schedule_mode == PlanScheduleMode.PHASE
    assert [s.stage_key for s in summary.agent_stages] == [
        'phase:avatar', 'phase:skill', 'phase:weapon',
    ]
    assert all(s.avatar_id == 0 for s in summary.agent_stages)
    assert '按养成阶段' in iface.plan_meta_label.text()
    assert '丁尼跟随阶段' in iface.plan_meta_label.text()
    assert '阶段内按角色顺位' in iface.plan_meta_label.text()

    # 阶段摘要总览条：① ② ③ 三行 + 人数/电量/状态 + 合计行
    strip = iface.plan_phase_strip
    assert not strip.isHidden()
    assert len(strip._row_widgets) == 3
    assert [row[1].text() for row in strip._row_widgets] == ['①', '②', '③']
    assert [row[2].text() for row in strip._row_widgets] == ['角色等级与突破', '技能与核心', '音擎']
    assert [row[3].text() for row in strip._row_widgets] == ['3 位', '3 位', '0 位']
    assert [row[5].text() for row in strip._row_widgets] == ['待刷取', '待刷取', '无需培养']
    assert '合计' in strip.total_label.text() and '电量' in strip.total_label.text()

    # 表格按「阶段 → 阶段内角色顺位」两级分组：始终保留三个阶段头（音擎无需求也保留），
    # 每个有计划的阶段内再按培养顺位展示角色段头 #1/#2/#3。
    header_rows = [
        (r, iface.plan_table.cellWidget(r, 0))
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
    ]
    assert all(iface.plan_table.columnSpan(r, 0) == 6 for r, _ in header_rows)
    headers = [w for _, w in header_rows]
    phase_headers = [h for h in headers if h.lead_badge.text().startswith('阶段')]
    role_headers = [h for h in headers if h.lead_badge.text().startswith('#')]
    assert [h.lead_badge.text() for h in phase_headers] == ['阶段1', '阶段2', '阶段3']
    assert [h.title_label.text() for h in phase_headers] == ['角色等级与突破', '技能与核心', '音擎']
    assert phase_headers[0].subtitle_label is not None and '3 位代理人' in phase_headers[0].subtitle_label.text()
    assert phase_headers[2].subtitle_label is not None and '0 位代理人' in phase_headers[2].subtitle_label.text()
    assert phase_headers[2].status_badge is not None and phase_headers[2].status_badge.text() == '无需培养'
    assert phase_headers[0].status_badge is None and phase_headers[0].progress_badge is None
    # 前序已在顺位模式把顺位调整为 [1091, 1041, 1101]；等级/技能两阶段按该顺位各分三段
    assert [h.lead_badge.text() for h in role_headers] == ['#1', '#2', '#3', '#1', '#2', '#3']
    assert [h.title_label.text() for h in role_headers] == [
        '星见雅', '「11号」', '伊芙琳', '星见雅', '「11号」', '伊芙琳',
    ]
    assert all(
        h.subtitle_label is not None and '培养顺位第' in h.subtitle_label.text()
        for h in role_headers
    )
    # 层级顺序：阶段头后紧跟该阶段的角色段头（如 阶段1 → #1/#2/#3 → 阶段2 → #1/#2/#3 → 阶段3）
    badge_seq = [h.lead_badge.text() for h in headers]
    assert badge_seq == [
        '阶段1', '#1', '#2', '#3', '阶段2', '#1', '#2', '#3', '阶段3',
    ]

    def current_headers() -> list:
        return [
            iface.plan_table.cellWidget(r, 0)
            for r in range(iface.plan_table.rowCount())
            if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
        ]

    def current_phase_headers() -> list:
        return [
            h for h in current_headers() if h.lead_badge.text().startswith('阶段')
        ]

    def current_role_headers() -> list:
        return [
            h for h in current_headers() if h.lead_badge.text().startswith('#')
        ]

    # 阶段顺序编辑器（三张阶段卡片，点选两张交换位置，非下拉）：两处同步、即时重排、配置落盘
    quick_editor = iface.phase_order_quick_editor
    settings_editor = iface.phase_order_editor
    default_keys = ['phase:avatar', 'phase:skill', 'phase:weapon']
    assert quick_editor.order() == default_keys
    assert settings_editor.order() == default_keys
    quick_chips = quick_editor._chips
    assert quick_editor.selected_key() is None
    assert [quick_chips[k].order_label.text() for k in quick_editor.order()] == ['①', '②', '③']
    assert '交换' in quick_editor.hint_label.text()
    assert not quick_editor.hint_label.isHidden()

    # 选中同一张卡片再点一次 → 取消选中，顺序不变
    quick_editor.click_chip('phase:skill')
    assert quick_editor.selected_key() == 'phase:skill'
    assert quick_chips['phase:skill'].property('selected') == 'true'
    assert quick_chips['phase:avatar'].property('selected') == 'false'
    quick_editor.click_chip('phase:skill')
    assert quick_editor.selected_key() is None
    assert quick_chips['phase:skill'].property('selected') == 'false'
    assert quick_editor.order() == default_keys and cfg.phase_order == PhaseOrder.AVATAR_SKILL_WEAPON.value

    # 点选技能卡片，再点等级卡片 → 两者交换 → 技能优先（技能→等级→音擎），设置页卡片同步
    quick_editor.click_chip('phase:skill')
    quick_editor.click_chip('phase:avatar')
    app.processEvents()
    assert quick_editor.selected_key() is None
    assert quick_chips['phase:avatar'].property('selected') == 'false'
    assert quick_editor.order() == ['phase:skill', 'phase:avatar', 'phase:weapon']
    assert settings_editor.order() == ['phase:skill', 'phase:avatar', 'phase:weapon']
    assert [quick_chips[k].order_label.text() for k in quick_editor.order()] == ['①', '②', '③']
    assert cfg.phase_order == PhaseOrder.SKILL_AVATAR_WEAPON.value
    assert [s.stage_key for s in iface._last_summary.agent_stages] == [
        'phase:skill', 'phase:avatar', 'phase:weapon',
    ]
    assert [row[2].text() for row in strip._row_widgets] == ['技能与核心', '角色等级与突破', '音擎']
    assert [h.title_label.text() for h in current_phase_headers()] == ['技能与核心', '角色等级与突破', '音擎']
    assert [h.lead_badge.text() for h in current_phase_headers()] == ['阶段1', '阶段2', '阶段3']
    assert [h.title_label.text() for h in current_role_headers()][:3] == ['星见雅', '「11号」', '伊芙琳']
    assert [h.lead_badge.text() for h in current_role_headers()] == ['#1', '#2', '#3', '#1', '#2', '#3']
    assert '技能核心→等级→音擎' in iface.plan_meta_label.text()

    # 在设置页点选音擎卡片、再点技能卡片 → 音擎优先（音擎→等级→技能）
    settings_editor.click_chip('phase:weapon')
    assert settings_editor.selected_key() == 'phase:weapon'
    assert settings_editor._chips['phase:weapon'].property('selected') == 'true'
    settings_editor.click_chip('phase:skill')
    app.processEvents()
    assert quick_editor.order() == ['phase:weapon', 'phase:avatar', 'phase:skill']
    assert settings_editor.order() == ['phase:weapon', 'phase:avatar', 'phase:skill']
    assert cfg.phase_order == PhaseOrder.WEAPON_AVATAR_SKILL.value
    assert [s.stage_key for s in iface._last_summary.agent_stages] == [
        'phase:weapon', 'phase:avatar', 'phase:skill',
    ]
    # 音擎阶段的材料仍全部留在音擎阶段（不再有音擎经验提前合并）
    assert not any(
        e.stage_key.startswith(('phase:avatar', 'phase:skill'))
        and (
            '音擎' in (e.material_label or '')
            or '音擎' in (e.mission_type_name or '')
        )
        for e in iface._last_summary.charge_plan_entries
    )

    # 再交换一次得到 等级→音擎→技能，快捷行同步
    settings_editor.click_chip('phase:weapon')
    settings_editor.click_chip('phase:avatar')
    app.processEvents()
    assert quick_editor.order() == ['phase:avatar', 'phase:weapon', 'phase:skill']
    assert settings_editor.order() == ['phase:avatar', 'phase:weapon', 'phase:skill']
    assert cfg.phase_order == PhaseOrder.AVATAR_WEAPON_SKILL.value
    assert [s.stage_key for s in iface._last_summary.agent_stages] == [
        'phase:avatar', 'phase:weapon', 'phase:skill',
    ]
    assert [row[2].text() for row in strip._row_widgets] == ['角色等级与突破', '音擎', '技能与核心']
    assert [h.title_label.text() for h in current_phase_headers()] == ['角色等级与突破', '音擎', '技能与核心']
    assert '等级→音擎→技能' in iface.plan_meta_label.text()

    # 设置 → 快捷：仅丁尼全局沉底，追加全局沉底分组头（摘要条仍只列三阶段）
    iface._set_combo_by_data(iface.phase_denny_combo, PhaseDennyPriority.DENNY_GLOBAL_LAST.value)
    app.processEvents()
    assert iface.phase_denny_quick_combo.currentData() == PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    assert cfg.phase_denny_priority == PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    assert any(e.stage_key == 'deferred_common' for e in iface._last_summary.charge_plan_entries)
    assert len(strip._row_widgets) == 3
    all_header_texts = [
        iface.plan_table.cellWidget(r, 0).lead_badge.text()
        for r in range(iface.plan_table.rowCount())
        if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
    ]
    assert '全局沉底' in all_header_texts
    assert '仅丁尼全局沉底' in iface.plan_meta_label.text()

    # 音擎经验选项已移除：快捷行与设置页不再提供相关控件
    assert not hasattr(iface, 'merge_weapon_exp_combo')
    assert not hasattr(iface, 'merge_weapon_exp_quick_combo')
    assert '音擎经验' not in iface.plan_meta_label.text()

    # 模拟重启：全新界面从配置恢复阶段模式及三个阶段选项，原顺位/资源/追猎设置保留
    iface.close()
    app.processEvents()
    iface2 = CultivatePlannerInterface(iface.ctx)
    iface2.resize(1200, 760)
    iface2.on_interface_shown()
    app.processEvents()
    assert iface2._current_schedule_mode() == PlanScheduleMode.PHASE
    assert iface2.schedule_mode_combo.currentData() == PlanScheduleMode.PHASE.value
    assert iface2.schedule_mode_quick_combo.currentData() == PlanScheduleMode.PHASE.value
    assert iface2.phase_order_quick_editor.order() == ['phase:avatar', 'phase:weapon', 'phase:skill']
    assert iface2.phase_order_editor.order() == ['phase:avatar', 'phase:weapon', 'phase:skill']
    assert iface2.phase_denny_quick_combo.currentData() == PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    assert iface2.phase_denny_combo.currentData() == PhaseDennyPriority.DENNY_GLOBAL_LAST.value
    assert iface2._last_summary is not None
    assert iface2._last_summary.schedule_mode == PlanScheduleMode.PHASE
    assert [s.stage_key for s in iface2._last_summary.agent_stages] == [
        'phase:avatar', 'phase:weapon', 'phase:skill',
    ]
    assert any(e.stage_key == 'deferred_common' for e in iface2._last_summary.charge_plan_entries)
    assert [t.avatar_id for t in iface2._state.ordered_enabled_targets()] == ordered_before
    assert cfg.deep_pursuit_scope == DeepPursuitScope.FIRST_AGENT.value
    assert cfg.common_resource_priority == CommonResourcePriority.FOLLOW_AGENT.value

    # 切回顺位模式：FIRST_AGENT 偏好与通用资源策略恢复
    iface2._set_combo_by_data(iface2.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    assert iface2.deep_pursuit_combo.currentData() == DeepPursuitScope.FIRST_AGENT.value
    assert iface2._current_deep_pursuit_scope() == DeepPursuitScope.FIRST_AGENT
    assert iface2.common_priority_combo.currentData() == CommonResourcePriority.FOLLOW_AGENT.value
    assert [t.avatar_id for t in iface2._state.ordered_enabled_targets()] == ordered_before
    iface2.close()
    app.processEvents()


def _make_phase_weapon_skill_snapshot() -> CultivateSnapshot:
    """妮可 60 级仅核心技 6→7 且专属音擎未满级：技能、音擎两个阶段均有实际条目，便于验证换序。"""
    return CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-03T10:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0002', 'region': 'prod_gf_cn', 'nickname': '阶段进度', 'level': 60},
            'selected_avatar_ids': [1031],
            'avatars': [
                {
                    'avatar_id': 1031,
                    'name': '妮可',
                    'rarity': 'A',
                    'element_type': 205,
                    'profession': 4,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'rank': 6,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 6},
                    'signature_weapon_id': 13103,
                    'equipped_weapon': {
                        'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4,
                        'level': 20, 'promotes': 1,
                    },
                }
            ],
            'weapons': [
                {
                    'weapon_id': 13103, 'name': '聚宝箱', 'rarity': 'A', 'profession': 4,
                    'owned': [{'level': 20, 'promotes': 1}],
                }
            ],
            'inventory': {'10': 100_000},
            'inventory_by_name': {'丁尼': 100_000},
            'avatar_materials': {
                '1031': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
            },
        }
    )


def _strip_status_by_title(strip, title: str) -> str:
    for row in strip._row_widgets:
        if row[2].text() == title:
            return row[5].text()
    raise AssertionError(f'摘要条缺少阶段：{title}')


def test_phase_schedule_strip_progress_status_and_option_change_invalidation(
    tmp_path: Path, monkeypatch
) -> None:
    """A07/A11：阶段进度（已执行 X/Y 场）、状态区分、换序后旧进度失效与空状态不写零场次。"""
    from cultivate_planner.core.models import (
        AgentPlanStage,
        PhaseDennyPriority,
        PlanCalculationSummary,
        PlanScheduleMode,
    )
    from cultivate_planner.ui.planner_interface import aggregate_plan_entries
    from cultivate_planner.ui.styles import PlanStageHeaderWidget

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_phase_weapon_skill_snapshot()
    iface.import_snapshot(snap)
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.PHASE.value)
    app.processEvents()
    assert iface._last_summary is not None
    strip = iface.plan_phase_strip
    assert [row[2].text() for row in strip._row_widgets] == ['角色等级与突破', '技能与核心', '音擎']

    # 写入前：总进度条提示尚未写入；等级无需培养、技能/音擎待刷取
    assert iface.plan_progress_strip._state == 'empty'
    assert '尚未写入计划' in iface.plan_progress_strip.detail_label.text()
    assert _strip_status_by_title(strip, '角色等级与突破') == '无需培养'
    assert _strip_status_by_title(strip, '技能与核心') == '待刷取'
    assert _strip_status_by_title(strip, '音擎') == '待刷取'

    # 写入计划：三阶段条目写入托管队列、进度可追踪、0/N 场
    iface._on_write_plans_clicked()
    app.processEvents()
    report = iface._progress_report
    assert report.is_tracked
    assert report.tracked_entries == report.total_entries and report.total_entries > 0
    assert _strip_status_by_title(strip, '角色等级与突破') == '无需培养'
    assert _strip_status_by_title(strip, '技能与核心').startswith('待刷取（0/')
    assert _strip_status_by_title(strip, '音擎').startswith('待刷取（0/')

    # 执行首条体力计划（属于技能阶段）：技能阶段显示“已执行 X/Y 场”，分组头进度徽章同步
    charge_cfg = configs['charge_plan']
    first_item = charge_cfg.plan_list[0]
    first_item.run_times = first_item.plan_times
    iface.pivot.setCurrentItem('plans')
    iface.stack.setCurrentIndex(1)
    iface._refresh_live_progress(force=True)
    app.processEvents()
    assert iface._progress_report.executed_runs > 0
    assert iface.plan_progress_strip._state in ('running', 'done')
    skill_status = _strip_status_by_title(strip, '技能与核心')
    assert '已执行' in skill_status or skill_status == '已完成'
    assert _strip_status_by_title(strip, '音擎').startswith('待刷取（0/')
    header_progress = [
        w.progress_badge.text()
        for r in range(iface.plan_table.rowCount())
        if isinstance((w := iface.plan_table.cellWidget(r, 0)), PlanStageHeaderWidget)
        and w.progress_badge is not None
    ]
    assert header_progress
    assert any(t == '已完成' or t.endswith('场') for t in header_progress)

    # 切换阶段顺序：点选音擎与技能两张卡片交换位置（后两段对调），条目实际换序，计划指纹变化，旧进度不再冒充新方案
    iface.phase_order_quick_editor.click_chip('phase:weapon')
    iface.phase_order_quick_editor.click_chip('phase:skill')
    app.processEvents()
    assert not iface._progress_report.is_tracked
    assert '已变更' in iface.plan_progress_strip.detail_label.text()
    assert [row[2].text() for row in strip._row_widgets] == ['角色等级与突破', '音擎', '技能与核心']
    assert _strip_status_by_title(strip, '技能与核心') == '待刷取'
    assert _strip_status_by_title(strip, '音擎') == '待刷取'

    # 状态区分（总览条与分组头一致）：无需培养 / 材料已齐 / 数据不完整 / 部分未纳入 / 丁尼已排至末尾
    empty_rows: list = []
    stage_none = AgentPlanStage(order=1, stage_key='phase:weapon', avatar_id=0, agent_count=0)
    assert iface._phase_overview_status(stage_none, empty_rows) == ('无需培养', 'muted')
    stage_ready = AgentPlanStage(order=2, stage_key='phase:skill', avatar_id=0, agent_count=2)
    assert iface._phase_overview_status(stage_ready, empty_rows) == ('材料已齐', 'green')
    assert iface._phase_stage_status_badge(stage_ready, empty_rows) == ('材料已齐', 'green')
    stage_missing = AgentPlanStage(
        order=2, stage_key='phase:skill', avatar_id=0, agent_count=2, missing_agents=['甲'],
    )
    assert iface._phase_overview_status(stage_missing, empty_rows) == ('数据不完整', 'amber')
    assert iface._phase_stage_status_badge(stage_missing, empty_rows) == ('数据不完整', 'amber')
    stage_unplanned = AgentPlanStage(
        order=2, stage_key='phase:skill', avatar_id=0, agent_count=2,
        unplanned_note='含未映射副本的新材料，未纳入计划',
    )
    assert iface._phase_overview_status(stage_unplanned, empty_rows) == ('部分资源未纳入', 'amber')
    assert iface._phase_stage_status_badge(stage_unplanned, empty_rows) == (
        '含未映射副本的新材料，未纳入计划', 'amber',
    )

    # 仅剩沉底丁尼：设置页切到“仅丁尼全局沉底”后，该阶段显示“丁尼已排至末尾”
    iface._set_combo_by_data(iface.phase_denny_combo, PhaseDennyPriority.DENNY_GLOBAL_LAST.value)
    app.processEvents()
    stage_deferred = AgentPlanStage(
        order=2, stage_key='phase:skill', avatar_id=0, agent_count=1, deferred_denny_lack=50_000,
    )
    assert iface._phase_overview_status(stage_deferred, empty_rows) == ('丁尼已排至末尾', 'amber')

    # 仅免费周本：无电量但展示“免费周本 N 场”，摘要行状态仍为待刷取（非已完成/已齐）
    fake_summary = PlanCalculationSummary(
        schedule_mode=PlanScheduleMode.PHASE,
        agent_stages=[AgentPlanStage(
            order=2, stage_key='phase:skill', phase_key='phase:skill',
            stage_label='技能与核心', avatar_id=0, agent_count=2, total_stamina=0,
        )],
        total_stamina=0,
    )
    fake_row = SimpleNamespace(
        stage_key='phase:skill', target_plan='notorious_hunt', total_runs=3, entry_refs=[],
    )
    iface._refresh_phase_strip(fake_summary, [fake_row])
    app.processEvents()
    assert len(strip._row_widgets) == 1
    assert strip._row_widgets[0][4].text() == '免费周本 3 场'
    assert strip._row_widgets[0][5].text() == '待刷取'
    assert '合计 0 电量' in strip.total_label.text()

    # 恢复当前快照的展示，再验证完全无目标：空态、不展示三阶段摘要、写入按钮禁用、无零场次计划
    iface.recalculate_from_snapshot()
    app.processEvents()
    while any(t.enabled for t in iface._state.targets):
        idx = next(i for i, t in enumerate(iface._state.targets) if t.enabled)
        iface._on_toggle_target_enabled(idx, False)
        app.processEvents()
    summary = iface._last_summary
    assert summary is not None
    assert summary.agent_stages == []
    assert summary.charge_plan_entries == [] and summary.notorious_hunt_entries == []
    assert strip.isHidden()
    assert iface.plan_table.rowCount() == 0
    assert not iface.write_plan_btn.isEnabled()
    assert not iface.plan_write_mirror_btn.isEnabled()
    assert aggregate_plan_entries(summary) == []
    iface.close()
    app.processEvents()


def test_phase_progress_counts_deep_pursuit_once(tmp_path: Path, monkeypatch) -> None:
    from cultivate_planner.core.models import DeepPursuitScope, PlanScheduleMode
    from cultivate_planner.ui.styles import PlanStageHeaderWidget

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)
    try:
        snap = _make_phase_weapon_skill_snapshot()
        snap.inventory_by_name.update({'高维数据：蚀梦残铁': 30, '特化以太芯片': 175})
        iface.import_snapshot(snap)
        iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.PHASE.value)
        iface.inc_denny_cb.setChecked(False)
        iface._set_combo_by_data(iface.deep_pursuit_combo, DeepPursuitScope.ALL_AGENTS.value)
        assert iface.kpi_hunt.sub_label.text() == '共需 4 场 · 含追猎 1 场'
        iface._on_write_plans_clicked()
        hunt = configs['notorious_hunt'].plan_list[0]
        deep = next(item for item in configs['charge_plan'].plan_list if item.category_name == '恶名狩猎')
        hunt.run_times = 3
        iface._refresh_live_progress(force=True)
        strip = iface.plan_phase_strip
        assert _strip_status_by_title(strip, '技能与核心') == '已执行 3/4 场'
        assert not iface._last_summary.warnings
        for filter_key in ('charge_plan', 'notorious_hunt', 'all'):
            iface._on_plan_filter_clicked(filter_key)
            headers = [
                widget for index in range(iface.plan_table.rowCount())
                if isinstance((widget := iface.plan_table.cellWidget(index, 0)), PlanStageHeaderWidget)
                and widget.progress_badge is not None
            ]
            assert [header.progress_badge.text() for header in headers] == ['3/4 场', '3/4 场']
        deep.run_times = 1
        iface._refresh_live_progress(force=True)
        assert _strip_status_by_title(strip, '技能与核心') == '已完成'
        hunt.mission_type_name = '已改配关卡'
        iface._refresh_live_progress(force=True)
        assert _strip_status_by_title(strip, '技能与核心') == '进度未匹配'
    finally:
        iface.close()
        app.processEvents()


def test_layout_no_horizontal_overflow_at_common_window_sizes_all_modes(
    tmp_path: Path, monkeypatch
) -> None:
    """A12：1140×760 与 1008×680 下三种排程模式的四个页面无横向溢出、阶段控件不重叠、关键按钮可用。"""
    from PySide6.QtWidgets import QScrollArea

    from cultivate_planner.core.models import PlanScheduleMode

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.show()
    app.processEvents()
    iface.import_snapshot(snap)
    app.processEvents()

    def outer_scroll_for(page) -> QScrollArea | None:
        for sa in iface.findChildren(QScrollArea):
            widget = sa.widget()
            if widget is not None and (widget is page or widget.isAncestorOf(page)):
                return sa
        return None

    for width, height in ((1140, 760), (1008, 680)):
        iface.resize(width, height)
        app.processEvents()
        app.processEvents()
        for mode in (
            PlanScheduleMode.AGGREGATE,
            PlanScheduleMode.SEQUENTIAL_AGENT,
            PlanScheduleMode.PHASE,
        ):
            iface._set_combo_by_data(iface.schedule_mode_quick_combo, mode.value)
            app.processEvents()
            app.processEvents()
            assert iface._last_summary is not None
            for tab_name, idx in (('targets', 0), ('plans', 1), ('materials', 2), ('settings', 3)):
                iface.pivot.setCurrentItem(tab_name)
                iface.stack.setCurrentIndex(idx)
                app.processEvents()
                app.processEvents()
                page = iface.stack.widget(idx)
                outer = outer_scroll_for(page)
                assert outer is not None, f'{width}x{height} {mode.value} {tab_name} 找不到外层滚动区'
                assert outer.horizontalScrollBar().maximum() == 0, (
                    f'{width}x{height} {mode.value} {tab_name} 出现横向溢出'
                )
                assert page.minimumSizeHint().width() <= outer.viewport().width(), (
                    f'{width}x{height} {mode.value} {tab_name} 最小宽度超过可视宽度'
                )
                if tab_name == 'plans':
                    assert iface.plan_table.width() <= page.width()
                    if mode == PlanScheduleMode.PHASE:
                        strip = iface.plan_phase_strip
                        assert not strip.isHidden()
                        assert strip.height() > 0 and strip.width() <= page.width()
                    else:
                        assert iface.plan_phase_strip.isHidden()
                    assert iface.recalc_btn.isVisible() and iface.plan_write_mirror_btn.isVisible()
                    assert iface.plan_write_mirror_btn.isEnabled()
                elif tab_name == 'settings':
                    order_geo = iface.phase_order_editor.geometry()
                    denny_geo = iface.phase_denny_combo.geometry()
                    assert order_geo.right() < denny_geo.left(), (
                        f'{width}x{height} 阶段顺序与阶段丁尼控件重叠'
                    )
                    assert denny_geo.right() <= page.width()
                elif tab_name == 'targets' and mode == PlanScheduleMode.PHASE:
                    row = iface.phase_quick_row
                    assert not row.isHidden()
                    assert row.width() <= page.width()
                    for child in (
                        iface.phase_order_quick_editor,
                        iface.phase_denny_quick_combo,
                    ):
                        assert child.isVisible()
                        assert child.geometry().right() <= row.width()
                        assert child.geometry().left() >= 0
            # 计划页关键操作按钮在两种尺寸下均可见可用
            iface.pivot.setCurrentItem('plans')
            iface.stack.setCurrentIndex(1)
            app.processEvents()
            app.processEvents()
            assert iface.recalc_btn.isVisible()
            assert iface.plan_write_mirror_btn.isVisible() and iface.plan_write_mirror_btn.isEnabled()
            assert iface.plan_progress_strip.refresh_btn.isVisible()
            assert iface.write_plan_btn.isVisible() and iface.write_plan_btn.isEnabled()

    iface.close()
    app.processEvents()

def test_phase_schedule_priority_workbench_reorders_role_segments_and_persists(
    tmp_path: Path, monkeypatch
) -> None:
    """阶段模式复用「培养顺位」：摘要条可见、可进工作台调整顺位，角色段顺序与核算随顺位变化并持久化。"""
    from cultivate_planner.core.models import PlanScheduleMode
    from cultivate_planner.ui.planner_interface import CultivatePlannerInterface
    from cultivate_planner.ui.styles import PlanStageHeaderWidget

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    snap = _make_three_agent_shared_dungeon_snapshot()
    iface.import_snapshot(snap)
    app.processEvents()
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.PHASE.value)
    app.processEvents()

    # 阶段模式显示顺位摘要条（复用同一份培养顺位），meta 注明阶段内按角色顺位
    assert not iface.priority_summary_strip.isHidden()
    assert '阶段内按角色顺位' in iface.plan_meta_label.text()
    default_order = [t.avatar_id for t in iface._state.ordered_enabled_targets()]
    assert len(default_order) == 3
    assert sorted(
        handle.agent_cell._rank_badge.text()
        for handle in iface._target_row_handles.values()
        if not handle.agent_cell._rank_badge.isHidden()
    ) == ['#1', '#2', '#3']

    def role_headers() -> list:
        return [
            iface.plan_table.cellWidget(r, 0)
            for r in range(iface.plan_table.rowCount())
            if isinstance(iface.plan_table.cellWidget(r, 0), PlanStageHeaderWidget)
            and iface.plan_table.cellWidget(r, 0).lead_badge.text().startswith('#')
        ]

    avatars = {a.avatar_id: a.name for a in snap.avatars}
    first_phase_role_names = [avatars[aid] for aid in default_order]
    assert [h.title_label.text() for h in role_headers()][:3] == first_phase_role_names
    assert iface.target_view_stack.currentIndex() == 0

    # 点击「调整顺位」进入工作台（阶段模式同样可用），把末尾卡片置顶
    iface.priority_summary_strip.adjust_btn.click()
    app.processEvents()
    assert iface._is_priority_workbench_active()
    assert iface.target_view_stack.currentIndex() == 1
    moved_id = iface._priority_cards[-1].avatar_id
    iface._priority_cards[-1].top_btn.click()
    app.processEvents()
    new_order = [t.avatar_id for t in iface._state.ordered_enabled_targets()]
    assert new_order[0] == moved_id
    assert sorted(new_order) == sorted(default_order)

    # 阶段内角色段顺序与分组头随顺位重排，且阶段汇总与全局缺口不变
    summary = iface._last_summary
    assert summary is not None
    avatar_segs = [s for s in summary.phase_avatar_stages if s.phase_key == 'phase:avatar']
    assert [s.avatar_id for s in avatar_segs] == new_order
    assert [h.title_label.text() for h in role_headers()][:3] == [avatars[aid] for aid in new_order]
    assert [s.stage_key for s in summary.agent_stages] == [
        'phase:avatar', 'phase:skill', 'phase:weapon',
    ]
    assert [s.agent_count for s in summary.agent_stages] == [3, 3, 0]

    # 退出工作台回到目标列表；切到顺位模式共享同一顺位（复用同一份 priority_avatar_ids）
    iface.exit_priority_btn.click()
    app.processEvents()
    assert iface.target_view_stack.currentIndex() == 0
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.SEQUENTIAL_AGENT.value)
    app.processEvents()
    assert [t.avatar_id for t in iface._state.ordered_enabled_targets()] == new_order
    iface._set_combo_by_data(iface.schedule_mode_quick_combo, PlanScheduleMode.PHASE.value)
    app.processEvents()
    assert [s.avatar_id for s in iface._last_summary.phase_avatar_stages if s.phase_key == 'phase:avatar'] == new_order

    # 重启后仍按新顺位生成阶段内角色段
    iface.close()
    app.processEvents()
    iface2 = CultivatePlannerInterface(iface.ctx)
    iface2.resize(1200, 760)
    iface2.on_interface_shown()
    app.processEvents()
    assert iface2._current_schedule_mode() == PlanScheduleMode.PHASE
    assert [t.avatar_id for t in iface2._state.ordered_enabled_targets()] == new_order
    assert iface2._last_summary is not None
    assert [
        s.avatar_id for s in iface2._last_summary.phase_avatar_stages if s.phase_key == 'phase:avatar'
    ] == new_order

    # 阶段顺序编辑器禁用态：选中后切出阶段模式应清除高亮并忽略点击，切主题无异常
    iface2.phase_order_editor.click_chip('phase:skill')
    assert iface2.phase_order_editor.selected_key() == 'phase:skill'
    iface2._set_combo_by_data(iface2.schedule_mode_quick_combo, PlanScheduleMode.AGGREGATE.value)
    app.processEvents()
    assert not iface2.phase_order_editor.isEnabled()
    assert iface2.phase_order_editor.selected_key() is None
    before_order = iface2.phase_order_editor.order()
    iface2.phase_order_editor.click_chip('phase:weapon')
    assert iface2.phase_order_editor.selected_key() is None
    assert iface2.phase_order_editor.order() == before_order
    assert not iface2.phase_denny_quick_combo.isEnabled()

    from qfluentwidgets import Theme, setTheme

    setTheme(Theme.DARK)
    iface2._on_theme_changed()
    app.processEvents()
    setTheme(Theme.LIGHT)
    iface2._on_theme_changed()
    app.processEvents()

    iface2.close()
    app.processEvents()


def test_official_recommended_preset_batch_dialog_and_default_sync(
    tmp_path: Path, monkeypatch
) -> None:
    """官网推荐技能目标：批量套用、单人弹窗、以及新角色默认策略（不覆盖已手改目标）。"""
    from cultivate_planner.core.models import DefaultTargetPreset, SkillType
    from cultivate_planner.ui.target_edit_dialog import TargetEditDialog

    app, iface, configs = _build_headless_interface(tmp_path, monkeypatch)

    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-31T10:00:00+08:00',
            'server': 'cn',
            'role': {'uid': '***0001', 'region': 'prod_gf_cn', 'nickname': '测试绳匠', 'level': 60},
            'selected_avatar_ids': [1091, 9991],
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
                    'skills': {0: 10, 1: 8, 2: 5, 3: 8, 6: 5, 5: 5},
                    'recommended_skills': {'0': 9, '1': 12, '2': 7, '3': 12, '6': 7, '5': 7},
                    'recommended_plan_name': '官方推荐方案',
                },
                {
                    'avatar_id': 9991,
                    'name': '未收录测试',
                    'rarity': 'S',
                    'element_type': 200,
                    'profession': 1,
                    'unlocked': True,
                    'level': 50,
                    'promotes': 5,
                    'rank': 0,
                    'skills': {0: 7, 1: 7, 2: 7, 3: 7, 6: 7, 5: 5},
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
                    'recommended_skills': {'0': 11, '1': 12, '3': 12, '6': 9, '5': 7},
                    'recommended_plan_name': '官方命破方案',
                },
            ],
            'weapons': [],
            'inventory': {'10': 500_000},
            'inventory_by_name': {'丁尼': 500_000},
            'avatar_materials': {
                '1091': {'expert_name': '高维数据：蚀梦残铁', 'weekly_name': '浊纹晶质'},
                '9991': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
            },
        }
    )

    # 1) 默认 fixed_11 导入，再通过批量菜单套用官网推荐方案
    iface.import_snapshot(snap)
    app.processEvents()
    by_id = {t.avatar_id: t for t in iface._state.targets}
    assert by_id[1091].target_skills[SkillType.SPECIAL.value] == 11
    assert by_id[9991].target_skills[SkillType.SPECIAL.value] == 11
    assert by_id[1371].enabled is False

    iface._batch_apply_official_recommended()
    app.processEvents()
    by_id = {t.avatar_id: t for t in iface._state.targets}
    # 1091 已勾选且有推荐数据：普攻现 10 高于推荐 9 须保留 10，其余按推荐更新
    assert by_id[1091].target_skills == {0: 10, 1: 12, 2: 7, 3: 12, 6: 7, 5: 7}
    # 9991 无推荐数据（且不在内置静态库）：保留原目标 11
    assert by_id[9991].target_skills == {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7}
    # 1371 未勾选：不受批量预设影响
    assert by_id[1371].target_skills == {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7}

    # 2) 单人编辑弹窗：有推荐数据的代理人可点「官网推荐」且可继续微调；无推荐数据的禁用按钮
    dlg_yes = TargetEditDialog(
        snap.avatars,
        snap.weapon_catalog,
        existing=by_id[1371],
        mapped_avatar_ids=snap.complete_mapped_avatar_ids,
        strip_mindscape_bonus=True,
        parent=iface,
    )
    assert dlg_yes.official_preset_btn.isEnabled() is True
    assert '官方命破方案' in dlg_yes.recommended_info_label.text()
    dlg_yes.official_preset_btn.click()
    app.processEvents()
    dlg_yes.skill_spins[SkillType.DODGE.value].setValue(8)  # 套用后仍可微调
    built = dlg_yes.build_target()
    assert built.target_skills == {0: 11, 1: 12, 2: 8, 3: 12, 6: 9, 5: 7}
    dlg_yes.close()

    dlg_no = TargetEditDialog(
        snap.avatars,
        snap.weapon_catalog,
        existing=by_id[9991],
        mapped_avatar_ids=snap.complete_mapped_avatar_ids,
        strip_mindscape_bonus=True,
        parent=iface,
    )
    assert dlg_no.official_preset_btn.isEnabled() is False
    assert dlg_no.recommended_info_label.isVisible() is False
    dlg_no.close()

    # 3) 配置新角色默认目标为「优先官网推荐」：新增角色自动采用推荐目标，已有手改目标绝不被覆盖
    iface._set_combo_by_data(
        iface.default_target_preset_combo, DefaultTargetPreset.OFFICIAL_RECOMMENDED.value
    )
    app.processEvents()
    assert configs[const.APP_ID].default_target_preset == DefaultTargetPreset.OFFICIAL_RECOMMENDED.value

    # 手改 1091 的普攻目标为 12，再导入包含新角色 1401（带推荐）的快照
    by_id[1091].target_skills[SkillType.BASIC.value] = 12
    iface._save_state()
    snap_dict = snap.to_dict()
    snap_dict['avatars'].append(
        {
            'avatar_id': 1401,
            'name': '爱丽丝',
            'rarity': 'S',
            'element_type': 200,
            'profession': 3,
            'unlocked': True,
            'level': 1,
            'promotes': 1,
            'rank': 0,
            'skills': {0: 1, 1: 1, 2: 1, 3: 1, 6: 1, 5: 1},
            'recommended_skills': {'0': 11, '1': 12, '3': 11, '5': 7},
            'recommended_plan_name': '官方异常方案',
        }
    )
    iface.import_snapshot(CultivateSnapshot.from_dict(snap_dict))
    app.processEvents()
    by_id_after = {t.avatar_id: t for t in iface._state.targets}
    assert by_id_after[1091].target_skills[SkillType.BASIC.value] == 12  # 手改不覆盖
    assert by_id_after[1401].target_skills == {0: 11, 1: 12, 2: 1, 3: 11, 6: 1, 5: 7}

    # 非法配置值自动回退 fixed_11
    configs[const.APP_ID].update('default_target_preset', 'invalid_mode')
    assert configs[const.APP_ID].default_target_preset == DefaultTargetPreset.FIXED_11.value

    iface.close()
    app.processEvents()


def test_inventory_strip_no_ghost_overlap_and_priority_workbench_card_heights(
    tmp_path: Path, monkeypatch
) -> None:
    """回归：1) 顶部库存条零叠影；2) 36 人顺位工作台卡片完整高度；3) 1008×680 窄窗长状态三步阶段卡无溢出；4) 弹窗实时主题切换。"""
    from PySide6.QtWidgets import QLabel, QMainWindow
    from qfluentwidgets import Theme, setTheme

    from cultivate_planner.core.models import PlanScheduleMode
    from cultivate_planner.ui.snapshot_import_dialog import SnapshotImportDialog
    from cultivate_planner.ui.styles import DARK_PALETTE, LIGHT_PALETTE
    from cultivate_planner.ui.target_edit_dialog import TargetEditDialog

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    win = QMainWindow()
    win.resize(1008, 680)
    win.setCentralWidget(iface)
    try:
        win.show()
        app.processEvents()

        # 空态下仅存在 1 个空态提示标签，无重叠残影
        empty_labels = [
            lbl for lbl in iface.inventory_strip._content_host.findChildren(QLabel) if lbl.isVisible()
        ]
        assert len(empty_labels) == 1

        # 导入 36 位已拥有代理人快照后，旧的空态提示标签必须立即隐藏并卸载，彻底杜绝叠字
        snap = _make_large_snapshot(owned_count=36, unowned_count=4)
        iface.import_snapshot(snap)
        app.processEvents()

        live_labels = [
            lbl for lbl in iface.inventory_strip._content_host.findChildren(QLabel) if lbl.isVisible()
        ]
        assert all('尚未导入养成快照' not in lbl.text() for lbl in live_labels)
        assert len(live_labels) >= 6

        # 切到按养成阶段并进入顺位工作台：全部 36 张可拖拽卡片均保持完整高度（>= 50px），不被 QScrollArea 压扁
        idx_phase = iface.schedule_mode_quick_combo.findData(PlanScheduleMode.PHASE.value)
        iface.schedule_mode_quick_combo.setCurrentIndex(idx_phase)
        app.processEvents()
        iface._on_toggle_priority_workbench()
        app.processEvents()

        assert iface.priority_drag_list is not None
        assert len(iface._priority_cards) == 36
        assert iface.priority_drag_list.height() >= 36 * 56
        assert all(card.height() >= 50 for card in iface._priority_cards)

        # 1008×680 窄窗下验证横向三步阶段总览条 + 超长状态文本无横向溢出且每张卡完整显示
        iface.pivot.setCurrentItem('plans')
        iface.stack.setCurrentIndex(1)
        app.processEvents()
        strip = iface.plan_phase_strip
        assert not strip.isHidden()
        strip.set_phases(
            [
                ('①', '角色等级与突破', '12 位', '20,400 电量', '已执行 12/24 场 · 数据不完整', 'amber'),
                ('②', '技能与核心', '22 位', '68,400 电量', '已执行 18/36 场 · 部分未纳入', 'amber'),
                ('③', '音擎', '11 位', '10,200 电量', '待刷取（0/18 场）', 'blue'),
            ],
            '合计 99,000 电量 · 按每日 240 电量估算约 412.5 天',
        )
        app.processEvents()
        assert len(strip._row_widgets) == 3
        assert strip.height() <= 105
        assert strip.minimumSizeHint().width() <= strip.width()
        for card, _badge, _title, _agents, _stamina, status_badge in strip._row_widgets:
            assert card.width() >= 220
            assert status_badge.width() <= card.width()

        # 弹窗运行期切换暗/亮主题，自定义 QSS 背景色应实时更新且关闭后干净断开信号
        setTheme(Theme.DARK)
        app.processEvents()
        dlg = TargetEditDialog(
            avatars=snap.avatars,
            weapons=snap.weapon_catalog,
            existing=iface._state.targets[0],
            mapped_avatar_ids=snap.complete_mapped_avatar_ids,
            parent=iface,
        )
        idlg = SnapshotImportDialog(parent=iface)
        assert DARK_PALETTE.subtle_bg in dlg._summary_card.styleSheet()
        assert DARK_PALETTE.subtle_bg in idlg._status_box.styleSheet()

        setTheme(Theme.LIGHT)
        app.processEvents()
        assert LIGHT_PALETTE.subtle_bg in dlg._summary_card.styleSheet()
        assert LIGHT_PALETTE.subtle_bg in idlg._status_box.styleSheet()

        dlg.close()
        idlg.close()
        assert dlg._theme_connected is False
        assert idlg._theme_connected is False
        setTheme(Theme.DARK)
        app.processEvents()
    finally:
        win.close()
        app.processEvents()


def test_narrow_window_preserves_full_status_and_header_actions(tmp_path: Path, monkeypatch) -> None:
    """超长昵称与拆卡状态徽章在 1008×680 窄窗下仅压缩自身显示，不挤出同排操作按钮且保留完整 tooltip。"""
    from PySide6.QtWidgets import QLabel, QScrollArea

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    try:
        iface.resize(1008, 680)
        iface.show()
        app.processEvents()
        snap = _make_three_agent_shared_dungeon_snapshot()
        assert snap.role is not None
        snap.role.nickname = '长昵称测试' * 20
        iface.import_snapshot(snap)
        app.processEvents()
        assert snap.role.nickname in iface.status_badge.text()
        assert not any(w.isVisible() for w in iface.inventory_strip.findChildren(QLabel, 'plannerInvHint'))
        outer = next(
            area for area in iface.findChildren(QScrollArea)
            if area.widget() and area.widget().isAncestorOf(iface.status_badge)
        )
        assert outer.horizontalScrollBar().maximum() == 0
        assert iface.status_badge.width() < iface.status_badge.sizeHint().width()
        assert iface.status_badge.toolTip() == iface.status_badge.text()
        for btn in (iface.paste_import_btn, iface.manual_import_btn, iface.write_plan_btn):
            assert btn.isVisible() and btn.width() >= btn.minimumSizeHint().width()
            assert btn.geometry().right() < btn.parentWidget().width()

        iface.pivot.setCurrentItem('settings')
        iface.stack.setCurrentIndex(3)
        badge = iface.card_split_status_badge
        full_text = badge.text() * 6
        badge.setText(full_text)
        app.processEvents()
        assert badge.isVisible() and 0 < badge.width() < badge.sizeHint().width()
        assert badge.text() == badge.toolTip() == full_text
        assert outer.horizontalScrollBar().maximum() == 0
    finally:
        iface.close()
        app.processEvents()
