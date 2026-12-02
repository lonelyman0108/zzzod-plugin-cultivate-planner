"""OneDragon 插件契约合标检查 + PySide6 无头 GUI 冒烟测试。"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from types import SimpleNamespace

from one_dragon.utils import os_utils
from zzz_od.application.charge_plan.charge_plan_config import ChargePlanConfig
from zzz_od.application.notorious_hunt.notorious_hunt_config import NotoriousHuntConfig
from zzz_od.game_data.compendium import CompendiumService

from cultivate_planner import const
from cultivate_planner.config import CultivatePlannerConfig
from cultivate_planner.core.snapshot import CultivateSnapshot

PLUGIN_ROOT = Path(__file__).resolve().parent.parent / 'cultivate_planner'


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
    """无头 Qt 测试：导入快照 JSON → 自动预填目标 & 0ms 离线核算 → 一键写入真实 YAML 计划。"""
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
    iface.on_interface_shown()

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
                }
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

    # 自动预填星见雅并完成离线核算：缺 20 紫异常认证章 + 45 高维数据(9场) + 7 周本(7场)
    assert iface.target_table.rowCount() == 1
    assert iface.write_plan_btn.isEnabled()
    assert iface.plan_table.rowCount() >= 3

    iface._on_write_plans_clicked()
    assert any(p.mission_name == '异常演练' for p in configs['charge_plan'].plan_list)
    assert any(p.mission_type_name == '秽蚀·狛野真斗' and p.plan_times == 9 for p in configs['charge_plan'].plan_list)
    assert any(p.mission_type_name == '魇缚者·叶释渊' and p.plan_times == 7 for p in configs['notorious_hunt'].plan_list)

    # 批量导入、过滤与材料缺口筛选验证
    iface._batch_import_avatars('S')
    assert iface.target_table.rowCount() == 1
    iface.only_lack_cb.setChecked(True)
    lack_rows = iface.material_table.rowCount()
    iface.only_lack_cb.setChecked(False)
    all_rows = iface.material_table.rowCount()
    assert all_rows >= lack_rows > 0

    app.processEvents()
