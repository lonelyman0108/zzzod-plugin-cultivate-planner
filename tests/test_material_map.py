"""材料→副本映射表与 OneDragon CompendiumService 一致性校验测试。"""

from __future__ import annotations

import json
from pathlib import Path

from zzz_od.game_data.compendium import CompendiumService

from cultivate_planner.core.material_map import MaterialDungeonRegistry


def test_all_material_routes_exist_in_onedragon_compendium() -> None:
    """映射表中每一条副本坐标都必须在 OneDragon compendium_data.yml 中真实存在。"""
    cs = CompendiumService()
    cs.reload()
    reg = MaterialDungeonRegistry()
    coords = reg.all_dungeon_targets()
    assert len(coords) >= 50

    for cat, mtype, mname in coords:
        mt = cs.get_mission_type_data('训练', cat, mtype)
        assert mt is not None, f'无效分类或类型：{cat} / {mtype}'
        if cat == '实战模拟室':
            m = cs.get_mission_data('训练', cat, mtype, mname)
            assert m is not None, f'无效实战模拟室关卡：{cat} / {mtype} / {mname}'
        else:
            assert mname is None


def test_latest_3x_materials_resolve_correctly() -> None:
    """核验 3.x 新特性（命破/锋御）、新属性（风/流明）与新 BOSS 材料均能正确解析。"""
    reg = MaterialDungeonRegistry()
    cases = [
        ('执锋者认证章', '实战模拟室', '代理人晋升', '锋御演练'),
        ('特化型锋御组件', '实战模拟室', '音擎改装', '锋御耦合试验'),
        ('特化风蚀芯片', '实战模拟室', '代理人技能', '风切测试'),
        ('特化流明芯片', '实战模拟室', '代理人技能', '琢光测试'),
        ('高维数据：拟造核心', '专业挑战室', '「征服者」', None),
        ('高维数据:深蚀回路', '专业挑战室', '空域戒戍者', None),  # 半角冒号容错
        ('高维数据：劣梦残纱', '专业挑战室', '复写体·僭越者', None),
        ('赝造离核', '恶名狩猎', '库萨里库', None),
        ('刻命残蜕', '恶名狩猎', '基塔布鲁', None),
        ('劫日凶刃', '恶名狩猎', '新生之结·无名容盏', None),
    ]
    for name, cat, mtype, mname in cases:
        route = reg.resolve(0, name)
        assert route is not None, f'未解析材料: {name}'
        assert route.dungeon_category == cat
        assert route.mission_type_name == mtype
        assert route.mission_name == mname


def test_custom_override_file_extends_registry(tmp_path: Path) -> None:
    """支持通过 plugin_data/custom_material_map.json 零改代码补充新版本材料。"""
    override = tmp_path / 'custom_material_map.json'
    override.write_text(
        json.dumps(
            {
                'notorious_hunt_materials': {'测试新周本材料': '测试新周本BOSS'},
                'expert_challenge_materials': {'高维数据：测试新精英': '测试新精英BOSS'},
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    reg = MaterialDungeonRegistry(custom_override_file=override)
    r1 = reg.resolve(999999, '测试新周本材料')
    assert r1 is not None and r1.mission_type_name == '测试新周本BOSS'
    r2 = reg.resolve(999998, '高维数据：测试新精英')
    assert r2 is not None and r2.mission_type_name == '测试新精英BOSS'
