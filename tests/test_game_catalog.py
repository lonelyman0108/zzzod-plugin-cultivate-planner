"""插件内置静态游戏库（game_catalog.json）、最小覆盖探针与同步脚本单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

from cultivate_planner.core.game_catalog import (
    BUILTIN_CATALOG_PATH,
    CatalogAvatarEntry,
    GameCatalog,
    compute_probe_avatar_ids,
)
from cultivate_planner.core.models import CultivateTarget, PlannerOptions
from cultivate_planner.core.snapshot import CultivateSnapshot, plan_from_snapshot
from scripts.sync_game_catalog import (
    USERSCRIPT_PATH,
    merge_snapshot_into_catalog,
    sync_userscript_catalog_block,
    validate_catalog_file,
)


def test_builtin_catalog_integrity_and_userscript_sync() -> None:
    """内置 game_catalog.json 不含任何敏感字段、探针集 100% 覆盖全部材料家族且与 userscript 严格同步。"""
    assert validate_catalog_file(BUILTIN_CATALOG_PATH, USERSCRIPT_PATH) == []

    raw = json.loads(BUILTIN_CATALOG_PATH.read_text(encoding='utf-8'))
    assert raw['schema'] == 'game_catalog_v1'
    assert raw['avatar_count'] == len(raw['avatars'])
    for forbidden in ('role', 'uid', 'cookie', 'inventory', 'inventory_by_name', 'selected_avatar_ids'):
        assert forbidden not in raw

    catalog = GameCatalog.load_builtin()
    assert len(catalog.avatars) >= 60
    assert catalog.probe_avatar_ids == tuple(compute_probe_avatar_ids(catalog.avatars))
    # 校验每个探针均为非预告角色且探针集 100% 覆盖全库所有属性、特性、高维数据与周本材料
    all_families: set[tuple[str, str]] = set()
    probe_families: set[tuple[str, str]] = set()
    probe_set = set(catalog.probe_avatar_ids)
    for aid, entry in catalog.avatars.items():
        assert entry.name
        assert entry.expert_name and entry.weekly_name, f'{aid} {entry.name} 缺少完整核心映射'
        assert entry.recommended_skills, f'{aid} {entry.name} 缺少推荐技能'
        fams = {
            ('element', str(entry.element_type)),
            ('profession', str(entry.profession)),
            ('expert', entry.expert_name),
            ('weekly', entry.weekly_name),
        }
        all_families |= fams
        if aid in probe_set:
            assert entry.is_teaser is False, f'探针角色 {aid} ({entry.name}) 不应为预告角色'
            probe_families |= fams
    assert probe_families == all_families
    assert sync_userscript_catalog_block(catalog, check_only=True) is True


def test_builtin_catalog_is_deeply_immutable() -> None:
    """全局缓存的静态游戏库与单条目推荐技能表均为只读映射，防止调用方污染缓存。"""
    import pytest

    catalog = GameCatalog.load_builtin()
    with pytest.raises(TypeError):
        catalog.avatars[9999] = CatalogAvatarEntry(avatar_id=9999, name='篡改')  # type: ignore[index]
    first_entry = next(iter(catalog.avatars.values()))
    with pytest.raises(TypeError):
        first_entry.recommended_skills[0] = 1  # type: ignore[index]


def test_corrupted_catalog_file_degrades_safely(tmp_path: Path) -> None:
    """损坏的静态库文件（含非列表 probe_avatar_ids / 非法 schema / 非对象根）安全降级为空目录不崩溃。"""
    cases = [
        {'schema': 'game_catalog_v1', 'probe_avatar_ids': 123, 'avatars': {'1011': {'name': '安比'}}},
        {'schema': 999, 'avatars': {}},
        {'schema': 'game_catalog_v1', 'avatars': ['not-a-dict']},
        ['root-list'],
    ]
    for idx, payload in enumerate(cases):
        p = tmp_path / f'bad_{idx}.json'
        p.write_text(json.dumps(payload), encoding='utf-8')
        loaded = GameCatalog.load_file(p)
        assert loaded.avatars == {}
        assert loaded.probe_avatar_ids == ()


def test_catalog_enrich_snapshot_priority_and_immutability() -> None:
    """严格验证「快照实采 > 插件内置静态库」逐字段优先级（含方案名、核心材料 ID 独立补全）且不修改原快照对象。"""
    catalog = GameCatalog(
        updated_at='2026-12-31T00:00:00Z',
        avatars={
            1091: CatalogAvatarEntry(
                avatar_id=1091,
                name='雅',
                rarity='S',
                element_type=202,
                profession=3,
                signature_weapon_id=14109,
                expert_name='高维数据：游鳞雷动',
                expert_id=110508,
                weekly_name='狂信之塑',
                weekly_id=110005,
                recommended_skills={0: 12, 1: 11, 2: 7, 3: 12, 5: 7, 6: 7},
                recommended_plan_name='内置默认方案',
            ),
            1191: CatalogAvatarEntry(
                avatar_id=1191,
                name='艾莲',
                rarity='S',
                element_type=202,
                profession=1,
                signature_weapon_id=14119,
                expert_name='高维数据：凶刑讣告',
                expert_id=110501,
                weekly_name='腥风之握',
                weekly_id=110001,
                recommended_skills={0: 12, 1: 11, 2: 9, 3: 11, 5: 7, 6: 7},
                recommended_plan_name='内置艾莲方案',
            ),
            1011: CatalogAvatarEntry(
                avatar_id=1011,
                name='安比',
                rarity='A',
                element_type=203,
                profession=2,
                signature_weapon_id=13101,
                expert_name='高维数据：凶刑讣告',
                expert_id=110501,
                weekly_name='腥风之握',
                weekly_id=110001,
                recommended_skills={0: 12, 1: 12, 2: 12, 3: 12, 5: 7, 6: 12},
                recommended_plan_name='内置安比方案',
            ),
            1021: CatalogAvatarEntry(
                avatar_id=1021,
                name='猫又',
                rarity='S',
                element_type=200,
                profession=1,
                signature_weapon_id=14102,
                expert_name='高维数据：凶刑讣告',
                expert_id=110501,
                weekly_name='腥风之握',
                weekly_id=110001,
                recommended_skills={0: 12, 1: 11, 2: 9, 3: 11, 5: 7, 6: 7},
                recommended_plan_name='内置猫又方案',
            ),
        },
        probe_avatar_ids=(1091, 1191, 1011, 1021),
    )

    raw_snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'avatars': [
                {
                    # 1091：实采已有自定义技能与方案名，半映射（高维数据改名覆写，缺周本）
                    'avatar_id': 1091,
                    'name': '雅',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 3,
                    'unlocked': True,
                    'level': 50,
                    'promotes': 5,
                    'recommended_skills': {'0': 11, '1': 12, '5': 7},
                    'recommended_plan_name': '用户自选方案',
                },
                {
                    # 1191：未拥有且无任何映射/专武/推荐，应全部由内置静态库补齐
                    'avatar_id': 1191,
                    'name': '艾莲',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 1,
                    'unlocked': False,
                },
                {
                    # 1011：实采有技能但缺方案名，且核心材料仅有名称、ID 为 0 -> 静态补齐方案名与对应 ID
                    'avatar_id': 1011,
                    'name': '安比',
                    'rarity': 'A',
                    'element_type': 203,
                    'profession': 2,
                    'unlocked': True,
                    'recommended_skills': {'0': 10, '5': 7},
                    'recommended_plan_name': '',
                },
                {
                    # 1021：实采仅有方案名无技能表 -> 保留实采方案名，仅从静态补齐技能表
                    'avatar_id': 1021,
                    'name': '猫又',
                    'rarity': 'S',
                    'element_type': 200,
                    'profession': 1,
                    'unlocked': True,
                    'recommended_plan_name': '实采保留方案名',
                },
            ],
            'avatar_materials': {
                '1091': {'expert_name': '高维数据：实采覆盖', 'expert_id': 0, 'weekly_name': ''},
                '1011': {'expert_name': '高维数据：凶刑讣告', 'expert_id': 0, 'weekly_name': '腥风之握', 'weekly_id': 0},
            },
            'weapons': [
                {
                    'weapon_id': 14119,
                    'name': '深海访客',
                    'rarity': 'S',
                    'profession': 1,
                    'owned': [{'level': 20, 'promotes': 1}],
                },
            ],
        }
    )

    # 直接走真实 JSON 导入路径（CultivateSnapshot.from_dict），验证仅带 recommended_plan_name 时仍保留实采方案名
    enriched = catalog.enrich_snapshot(raw_snap)
    # 原快照不被原地修改
    assert 1191 not in raw_snap.avatar_materials
    assert raw_snap.avatars[1].signature_weapon_id == 0

    av1091, av1191, av1011, av1021 = enriched.avatars
    # 实采方案优先，不被内置覆盖
    assert av1091.recommended_plan_name == '用户自选方案'
    assert av1091.recommended_skills == {0: 11, 1: 12, 5: 7}
    assert av1091.signature_weapon_id == 14109
    # 半映射：高维数据保留实采覆写名且不错误套用旧 Boss ID；缺失的周本名与 ID 由内置补齐
    assert enriched.avatar_materials[1091].expert_name == '高维数据：实采覆盖'
    assert enriched.avatar_materials[1091].expert_id == 0
    assert enriched.avatar_materials[1091].weekly_name == '狂信之塑'
    assert enriched.avatar_materials[1091].weekly_id == 110005
    assert enriched.has_complete_core_mapping(1091) is True

    # 1011：实采有技能无方案名 -> 补入内置方案名；已有完整名称但 ID=0 -> 独立补齐 expert_id / weekly_id
    assert av1011.recommended_skills == {0: 10, 5: 7}
    assert av1011.recommended_plan_name == '内置安比方案'
    assert enriched.avatar_materials[1011].expert_id == 110501
    assert enriched.avatar_materials[1011].weekly_id == 110001

    # 1021：实采仅有方案名无技能 -> 保留实采方案名，技能表由内置补齐
    assert av1021.recommended_plan_name == '实采保留方案名'
    assert av1021.recommended_skills == {0: 12, 1: 11, 2: 9, 3: 11, 5: 7, 6: 7}

    # 未拥有 1191 全量由内置静态库补齐，可直接算出核心材料与仓库专武缺口且 0 告警
    assert av1191.signature_weapon_id == 14119
    assert av1191.recommended_plan_name == '内置艾莲方案'
    assert enriched.has_complete_core_mapping(1191) is True
    summary = plan_from_snapshot(
        raw_snap,
        [CultivateTarget(avatar_id=1191, avatar_name='艾莲', target_level=60, include_weapon=True)],
        options=PlannerOptions(),
        catalog=catalog,
    )
    assert summary.warnings == []
    assert any(e.category_name == '专业挑战室' for e in summary.charge_plan_entries)
    assert any(e.mission_type_name == '初生死路屠夫' for e in summary.notorious_hunt_entries)


def test_probe_selection_excludes_teaser_even_with_signature_weapon() -> None:
    """即使预告角色已带有专武 ID，探针选择仍显式优先已实装（is_teaser=False）角色。"""
    avatars = {
        1001: CatalogAvatarEntry(
            avatar_id=1001,
            name='预告带专武',
            rarity='S',
            element_type=202,
            profession=1,
            signature_weapon_id=14100,
            is_teaser=True,
            expert_name='高维数据：测试',
            weekly_name='周本：测试',
        ),
        1011: CatalogAvatarEntry(
            avatar_id=1011,
            name='正式实装角色',
            rarity='A',
            element_type=202,
            profession=1,
            signature_weapon_id=0,
            is_teaser=False,
            expert_name='高维数据：测试',
            weekly_name='周本：测试',
        ),
    }
    assert compute_probe_avatar_ids(avatars) == [1011]


def test_merge_snapshot_into_catalog_preserves_complete_plan_and_teaser_state() -> None:
    """维护脚本合并快照时：不丢旧完整推荐技能/方案名、显式保存 is_teaser 且彻底剥离个人隐私数据。"""
    base = GameCatalog(
        updated_at='2026-12-30T00:00:00Z',
        avatars={
            1191: CatalogAvatarEntry(
                avatar_id=1191,
                name='艾莲',
                rarity='S',
                element_type=202,
                profession=1,
                signature_weapon_id=14119,
                expert_name='高维数据：凶刑讣告',
                expert_id=110501,
                weekly_name='腥风之握',
                weekly_id=110001,
                recommended_skills={0: 12, 1: 11, 2: 9, 3: 11, 5: 7, 6: 7},
                recommended_plan_name='既有完整方案',
            ),
        },
        probe_avatar_ids=(1191,),
    )
    snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'role': {'uid': '***9999', 'region': 'prod_gf_cn', 'nickname': '私密昵称', 'level': 60},
            'avatars': [
                {
                    # 1191：新快照仅含部分技能且方案名为空 -> 保留旧完整推荐技能与旧方案名
                    'avatar_id': 1191,
                    'name': '艾莲',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 1,
                    'unlocked': False,
                    'signature_weapon_id': 0,
                    'recommended_skills': {'0': 10, '5': 7},
                    'recommended_plan_name': '',
                },
                {
                    # 1651：未拥有预告角色（即使仓库里已有对应专武）-> 保留 is_teaser=True
                    'avatar_id': 1651,
                    'name': '卡芙卡',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 1,
                    'unlocked': False,
                    'is_teaser': True,
                    'recommended_skills': {'0': 12, '1': 12, '2': 12, '3': 12, '5': 7, '6': 12},
                    'recommended_plan_name': '',
                },
            ],
            'weapons': [
                {'weapon_id': 14119, 'name': '深海访客', 'rarity': 'S', 'profession': 1, 'owned': []},
                {'weapon_id': 14165, 'name': '预告专武', 'rarity': 'S', 'profession': 1, 'owned': []},
            ],
            'avatar_materials': {
                '1191': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
                '1651': {'expert_name': '高维数据：凶刑讣告', 'weekly_name': '腥风之握'},
            },
            'inventory': {'10': 999999},
        }
    )
    cat = merge_snapshot_into_catalog(base, snap, updated_at='2026-12-31T00:00:00Z')
    assert cat.avatars[1191].signature_weapon_id == 14119
    assert dict(cat.avatars[1191].recommended_skills) == {0: 12, 1: 11, 2: 9, 3: 11, 5: 7, 6: 7}
    assert cat.avatars[1191].recommended_plan_name == '既有完整方案'
    assert cat.avatars[1651].is_teaser is True
    assert cat.avatars[1651].signature_weapon_id == 14165
    # 探针集排除 is_teaser=True 的 1651，只选已实装的 1191
    assert cat.probe_avatar_ids == (1191,)
    dumped = json.dumps(cat.to_dict(), ensure_ascii=False)
    assert '私密昵称' not in dumped
    assert '999999' not in dumped


def test_validate_catalog_file_catches_tampering_and_duplicate_blocks(tmp_path: Path) -> None:
    """`--check` 严格校验能拦下 avatar_count 错配、缺失/重复/未知探针、缺材料 ID、技能不全、类型错误、隐私残留与重复脚本标记块。"""
    base_raw = json.loads(BUILTIN_CATALOG_PATH.read_text(encoding='utf-8'))

    # 1) 顶层错配 + 嵌套隐私 + 重复脚本标记块
    raw1 = json.loads(json.dumps(base_raw))
    raw1['avatar_count'] = 999
    raw1['avatars']['1011']['nickname'] = '泄露'
    bad_cat1 = tmp_path / 'bad_catalog_1.json'
    bad_cat1.write_text(json.dumps(raw1, ensure_ascii=False), encoding='utf-8')

    us_text = USERSCRIPT_PATH.read_text(encoding='utf-8')
    dup_us = tmp_path / 'dup_userscript.user.js'
    dup_us.write_text(
        us_text + '\n  // @catalog-start (由 scripts/sync_game_catalog.py 自动同步，请勿手工改写)\n  // @catalog-end\n',
        encoding='utf-8',
    )
    joined1 = '\n'.join(validate_catalog_file(bad_cat1, dup_us))
    assert 'avatar_count' in joined1
    assert '隐私' in joined1 or '未允许字段' in joined1
    assert '标记数量必须均为 1' in joined1

    # 2) 仅含 1 项推荐技能、缺少 expert_id、字符串 is_teaser、探针含重复与未知 ID
    raw2 = json.loads(json.dumps(base_raw))
    raw2['probe_avatar_ids'] = [raw2['probe_avatar_ids'][0], raw2['probe_avatar_ids'][0], 99999]
    raw2['avatars']['1011']['recommended_skills'] = {'0': 12}
    raw2['avatars']['1011'].pop('expert_id', None)
    raw2['avatars']['1011']['is_teaser'] = 'true'
    bad_cat2 = tmp_path / 'bad_catalog_2.json'
    bad_cat2.write_text(json.dumps(raw2, ensure_ascii=False), encoding='utf-8')
    joined2 = '\n'.join(validate_catalog_file(bad_cat2, USERSCRIPT_PATH))
    assert '重复代理人编号' in joined2
    assert '未知代理人编号' in joined2
    assert 'expert_id' in joined2
    assert 'is_teaser 必须是布尔值' in joined2
    assert '推荐技能不完整' in joined2

    # 3) 缺失 probe_avatar_ids 键本身
    raw3 = json.loads(json.dumps(base_raw))
    raw3.pop('probe_avatar_ids', None)
    bad_cat3 = tmp_path / 'bad_catalog_3.json'
    bad_cat3.write_text(json.dumps(raw3, ensure_ascii=False), encoding='utf-8')
    joined3 = '\n'.join(validate_catalog_file(bad_cat3, USERSCRIPT_PATH))
    assert 'probe_avatar_ids' in joined3


def test_headless_interface_and_app_enrich_unowned_from_builtin_catalog(
    tmp_path: Path, monkeypatch
) -> None:
    """真实插件界面导入缺失映射的未拥有快照时，自动由内置静态库补齐映射/专武/推荐且磁盘仍保留原始快照。"""
    from cultivate_planner.bridge.state_store import PlannerStateStore
    from tests.test_ui_and_plugin_contract import _build_headless_interface

    app, iface, _configs = _build_headless_interface(tmp_path, monkeypatch)
    minimal_snap = CultivateSnapshot.from_dict(
        {
            'schema': 'cultivate_snapshot_v1',
            'exported_at': '2026-12-31T15:00:00+08:00',
            'server': 'cn',
            'selected_avatar_ids': [1011],
            'avatars': [
                {
                    'avatar_id': 1011,
                    'name': '安比',
                    'rarity': 'A',
                    'element_type': 203,
                    'profession': 2,
                    'unlocked': True,
                    'level': 60,
                    'promotes': 6,
                    'skills': {0: 11, 1: 11, 2: 11, 3: 11, 6: 11, 5: 7},
                },
                {
                    'avatar_id': 1091,
                    'name': '雅',
                    'rarity': 'S',
                    'element_type': 202,
                    'profession': 3,
                    'unlocked': False,
                },
            ],
            'weapons': [],
            'avatar_materials': {},
            'inventory': {'10': 100_000},
            'inventory_by_name': {'丁尼': 100_000},
        }
    )

    iface.import_snapshot(minimal_snap)
    app.processEvents()
    assert iface._snapshot is not None
    # 运行时已自动补齐 1011 与未拥有 1091 的完整核心映射、专武 ID 与官网推荐技能
    assert iface._snapshot.has_complete_core_mapping(1011) is True
    assert iface._snapshot.has_complete_core_mapping(1091) is True
    av1091 = next(a for a in iface._snapshot.avatars if a.avatar_id == 1091)
    assert av1091.signature_weapon_id == 14109
    assert bool(av1091.recommended_skills) is True

    # 磁盘持久化保留原始未污染快照（便于未来升级内置静态库自动生效）
    store = PlannerStateStore(tmp_path / 'plugin_data' / 'cultivate_planner')
    raw_on_disk = store.load_snapshot(1)
    assert raw_on_disk is not None
    assert raw_on_disk.avatar_materials == {}

    iface.close()
    app.processEvents()
