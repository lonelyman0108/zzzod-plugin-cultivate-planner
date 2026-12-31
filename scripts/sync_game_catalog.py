"""维护者发版工具：从全量实采快照同步插件内置静态游戏库，并更新采集脚本的最小探针清单。

用法示例：
    # 1. 从一次全量采集快照合并更新 cultivate_planner/data/game_catalog.json 并同步 userscript
    python scripts/sync_game_catalog.py --from-snapshot path/to/full_sweep.json --sync-userscript

    # 2. 仅重算最小覆盖探针并校验 userscript 与 game_catalog.json 是否同步（CI / 测试可用）
    python scripts/sync_game_catalog.py --check
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cultivate_planner.core.game_catalog import (
    BUILTIN_CATALOG_PATH,
    CATALOG_SCHEMA,
    CatalogAvatarEntry,
    GameCatalog,
    compute_probe_avatar_ids,
)
from cultivate_planner.core.snapshot import CultivateSnapshot

USERSCRIPT_PATH = REPO_ROOT / 'userscript' / 'zzz-onedragon-cultivate-exporter.user.js'
CATALOG_START_MARKER = '  // @catalog-start (由 scripts/sync_game_catalog.py 自动同步，请勿手工改写)'
CATALOG_END_MARKER = '  // @catalog-end'

STANDARD_RECOMMENDED_SKILL_TYPES = frozenset({0, 1, 2, 3, 5, 6})
ALLOWED_TOP_KEYS = frozenset({'schema', 'updated_at', 'avatar_count', 'probe_avatar_ids', 'avatars'})
ALLOWED_ENTRY_KEYS = frozenset({
    'name',
    'rarity',
    'element_type',
    'profession',
    'signature_weapon_id',
    'is_teaser',
    'expert_name',
    'expert_id',
    'weekly_name',
    'weekly_id',
    'recommended_skills',
    'recommended_plan_name',
})
FORBIDDEN_PERSONAL_KEYS = frozenset({
    'role',
    'uid',
    'game_uid',
    'role_id',
    'nickname',
    'region',
    'cookie',
    'inventory',
    'inventory_by_name',
    'selected_avatar_ids',
    'user_owns_materials',
    'equipped_weapon',
    'unlocked',
    'skills',
    'level',
    'promotes',
    'rank',
})


def _is_complete_recommended_skills(skills: Mapping[int, int]) -> bool:
    return STANDARD_RECOMMENDED_SKILL_TYPES.issubset(skills.keys())


def _infer_signature_weapon_id(
    av_id: int,
    rarity: str,
    profession: int,
    weapon_catalog: dict,
) -> int:
    """按绝区零官方编号规则（S=14xxx, A=13xxx）并严格校验稀有度与特性一致，补齐未拥有角色专武 ID。"""
    norm_rarity = rarity.upper()
    if norm_rarity not in ('S', 'A') or av_id <= 0 or profession <= 0:
        return 0
    prefix = 14000 if norm_rarity == 'S' else 13000
    cand_wid = prefix + (av_id // 10)
    entry = weapon_catalog.get(cand_wid)
    if not entry:
        return 0
    winfo = entry[0]
    if winfo.rarity.upper() == norm_rarity and winfo.profession == profession:
        return cand_wid
    return 0


def merge_snapshot_into_catalog(
    base: GameCatalog,
    snapshot: CultivateSnapshot,
    *,
    updated_at: str = '',
) -> GameCatalog:
    """将全量实采快照中的公开静态游戏字段增量合并到静态库中（严禁写入任何个人练度/库存/UID）。"""
    merged: dict[int, CatalogAvatarEntry] = dict(base.avatars)

    for av in snapshot.avatars:
        prev = merged.get(av.avatar_id)
        bm = snapshot.avatar_materials.get(av.avatar_id)
        rarity = (av.rarity or (prev.rarity if prev else '')).upper()
        profession = av.profession or (prev.profession if prev else 0)
        sig_id = (
            av.signature_weapon_id
            or (prev.signature_weapon_id if prev else 0)
            or _infer_signature_weapon_id(av.avatar_id, rarity, profession, snapshot.weapon_catalog)
        )

        prev_rec = dict(prev.recommended_skills) if prev and prev.recommended_skills else {}
        new_rec = dict(av.recommended_skills) if av.recommended_skills else {}
        if new_rec:
            prev_complete = _is_complete_recommended_skills(prev_rec)
            new_complete = _is_complete_recommended_skills(new_rec)
            if not new_complete and (prev_complete or (prev_rec and len(new_rec) < len(prev_rec))):
                rec_skills = prev_rec
                adopted_new_rec = False
            else:
                rec_skills = new_rec
                adopted_new_rec = True
        else:
            rec_skills = prev_rec
            adopted_new_rec = False

        prev_plan = prev.recommended_plan_name if prev else ''
        if adopted_new_rec:
            rec_plan = av.recommended_plan_name or prev_plan
        else:
            rec_plan = prev_plan or av.recommended_plan_name

        expert_name = (bm.expert_name if bm and bm.expert_name else '') or (prev.expert_name if prev else '')
        expert_id = (
            (bm.expert_id if bm and bm.expert_id > 0 and bm.expert_name == expert_name else 0)
            or (prev.expert_id if prev and prev.expert_name == expert_name else 0)
        )
        weekly_name = (bm.weekly_name if bm and bm.weekly_name else '') or (prev.weekly_name if prev else '')
        weekly_id = (
            (bm.weekly_id if bm and bm.weekly_id > 0 and bm.weekly_name == weekly_name else 0)
            or (prev.weekly_id if prev and prev.weekly_name == weekly_name else 0)
        )

        merged[av.avatar_id] = CatalogAvatarEntry(
            avatar_id=av.avatar_id,
            name=av.name or (prev.name if prev else f'代理人#{av.avatar_id}'),
            rarity=rarity,
            element_type=av.element_type or (prev.element_type if prev else 0),
            profession=profession,
            signature_weapon_id=sig_id,
            is_teaser=bool(av.is_teaser),
            expert_name=expert_name,
            expert_id=expert_id,
            weekly_name=weekly_name,
            weekly_id=weekly_id,
            recommended_skills=rec_skills,
            recommended_plan_name=rec_plan,
        )

    probes = tuple(compute_probe_avatar_ids(merged))
    ts = updated_at or datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
    return GameCatalog(updated_at=ts, avatars=merged, probe_avatar_ids=probes)


def render_userscript_catalog_block(catalog: GameCatalog) -> str:
    """生成嵌入油猴脚本的紧凑覆盖探针 ID 与已收录代理人 ID 常量块。"""
    probes = list(catalog.probe_avatar_ids) or compute_probe_avatar_ids(catalog.avatars)
    known = sorted(catalog.avatars.keys())
    probe_lines = json.dumps(probes, separators=(', ', ':'))
    known_lines = json.dumps(known, separators=(', ', ':'))
    return '\n'.join([
        CATALOG_START_MARKER,
        f'  const CATALOG_PROBE_IDS = {probe_lines};',
        f'  const CATALOG_KNOWN_IDS = new Set({known_lines});',
        CATALOG_END_MARKER,
    ])


def sync_userscript_catalog_block(
    catalog: GameCatalog,
    userscript_path: Path = USERSCRIPT_PATH,
    *,
    check_only: bool = False,
) -> bool:
    """更新或校验油猴脚本中的内置探针常量块（要求有且仅有一个起止标记块）。"""
    text = userscript_path.read_text(encoding='utf-8')
    start_count = text.count(CATALOG_START_MARKER)
    end_count = text.count(CATALOG_END_MARKER)
    if start_count != 1 or end_count != 1:
        raise ValueError(
            f'{userscript_path} 中的 @catalog-start ({start_count}) / @catalog-end ({end_count}) 标记数量必须均为 1'
        )
    pattern = re.compile(
        re.escape(CATALOG_START_MARKER) + r'.*?' + re.escape(CATALOG_END_MARKER),
        re.DOTALL,
    )
    matches = pattern.findall(text)
    if len(matches) != 1:
        raise ValueError(f'在 {userscript_path} 中未找到唯一匹配的 @catalog-start / @catalog-end 标记块')
    expected_block = render_userscript_catalog_block(catalog)
    updated_text = pattern.sub(expected_block, text, count=1)
    if check_only:
        return updated_text == text
    if updated_text != text:
        userscript_path.write_text(updated_text, encoding='utf-8')
    return True


def _find_forbidden_keys(node: Any, path: str = '$') -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            key_str = str(k)
            child_path = f'{path}.{key_str}'
            if key_str.lower() in FORBIDDEN_PERSONAL_KEYS:
                hits.append(child_path)
            hits.extend(_find_forbidden_keys(v, child_path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(_find_forbidden_keys(item, f'{path}[{idx}]'))
    return hits


def _is_strict_positive_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val > 0


def validate_catalog_file(
    catalog_path: Path = BUILTIN_CATALOG_PATH,
    userscript_path: Path = USERSCRIPT_PATH,
) -> list[str]:
    """严格校验静态游戏库 JSON 完整性、字段类型、白名单/隐私边界、探针列表合法性与油猴脚本同步状态。"""
    errors: list[str] = []
    if not catalog_path.exists():
        return [f'静态游戏库文件不存在：{catalog_path}']
    try:
        raw = json.loads(catalog_path.read_text(encoding='utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        return [f'静态游戏库 JSON 解析失败：{exc}']
    if not isinstance(raw, dict):
        return ['静态游戏库 JSON 根节点必须是对象']

    extra_top = set(raw.keys()) - ALLOWED_TOP_KEYS
    if extra_top:
        errors.append(f'顶层存在未允许字段：{sorted(extra_top)}')
    if raw.get('schema') != CATALOG_SCHEMA:
        errors.append(f'schema 字段异常：{raw.get("schema")!r}')

    forbidden_hits = _find_forbidden_keys(raw)
    if forbidden_hits:
        errors.append(f'检测到隐私/个人字段残留：{forbidden_hits[:5]}')

    raw_avatars = raw.get('avatars')
    if not isinstance(raw_avatars, dict) or not raw_avatars:
        errors.append('avatars 字段为空或非对象')
        return errors

    raw_count = raw.get('avatar_count')
    if not _is_strict_positive_int(raw_count) or raw_count != len(raw_avatars):
        errors.append(f'avatar_count ({raw_count!r}) 与 avatars 实际条数 ({len(raw_avatars)}) 不一致')

    raw_probes = raw.get('probe_avatar_ids')
    if not isinstance(raw_probes, list) or not raw_probes:
        errors.append('缺少有效的 probe_avatar_ids 列表')
    else:
        seen_raw_probes: set[int] = set()
        for pid in raw_probes:
            if not _is_strict_positive_int(pid):
                errors.append(f'probe_avatar_ids 含非法编号：{pid!r}')
                continue
            if str(pid) not in raw_avatars:
                errors.append(f'probe_avatar_ids 含未知代理人编号：{pid}')
            if pid in seen_raw_probes:
                errors.append(f'probe_avatar_ids 含重复代理人编号：{pid}')
            seen_raw_probes.add(pid)

    for raw_aid, raw_entry in raw_avatars.items():
        if not isinstance(raw_entry, dict):
            errors.append(f'代理人 {raw_aid} 条目非对象')
            continue
        extra_entry = set(raw_entry.keys()) - ALLOWED_ENTRY_KEYS
        if extra_entry:
            errors.append(f'代理人 {raw_aid} 存在未允许字段：{sorted(extra_entry)}')
        if not isinstance(raw_entry.get('name'), str) or not raw_entry['name'].strip():
            errors.append(f'代理人 {raw_aid} 的 name 字段缺失或非字符串')
        if not isinstance(raw_entry.get('rarity'), str) or raw_entry['rarity'].upper() not in ('S', 'A'):
            errors.append(f'代理人 {raw_aid} 的 rarity 字段非法：{raw_entry.get("rarity")!r}')
        for int_key in ('element_type', 'profession', 'expert_id', 'weekly_id'):
            if not _is_strict_positive_int(raw_entry.get(int_key)):
                errors.append(f'代理人 {raw_aid} 缺少有效正整数 {int_key}：{raw_entry.get(int_key)!r}')
        if 'signature_weapon_id' in raw_entry and not _is_strict_positive_int(raw_entry['signature_weapon_id']):
            errors.append(f'代理人 {raw_aid} 的 signature_weapon_id 字段非法：{raw_entry["signature_weapon_id"]!r}')
        if 'is_teaser' in raw_entry and not isinstance(raw_entry['is_teaser'], bool):
            errors.append(f'代理人 {raw_aid} 的 is_teaser 必须是布尔值：{raw_entry["is_teaser"]!r}')
        if 'recommended_plan_name' in raw_entry and not isinstance(raw_entry['recommended_plan_name'], str):
            errors.append(f'代理人 {raw_aid} 的 recommended_plan_name 必须是字符串')
        raw_rec = raw_entry.get('recommended_skills')
        if not isinstance(raw_rec, dict) or not raw_rec:
            errors.append(f'代理人 {raw_aid} 的 recommended_skills 必须是非空对象')

    try:
        catalog = GameCatalog.from_dict(raw)
    except (ValueError, TypeError) as exc:
        errors.append(f'GameCatalog 解析失败：{exc}')
        return errors

    if len(catalog.avatars) != len(raw_avatars):
        errors.append(f'存在非法代理人编号：原始 {len(raw_avatars)} 条，有效 {len(catalog.avatars)} 条')

    all_families: set[tuple[str, str]] = set()
    probe_families: set[tuple[str, str]] = set()
    probe_set = set(catalog.probe_avatar_ids)
    for aid, entry in catalog.avatars.items():
        if not entry.name:
            errors.append(f'代理人 {aid} 缺少名称')
        if entry.element_type <= 0 or entry.profession <= 0:
            errors.append(f'代理人 {aid} ({entry.name}) 缺少属性或特性字段')
        if not entry.expert_name or entry.expert_id <= 0 or not entry.weekly_name or entry.weekly_id <= 0:
            errors.append(f'代理人 {aid} ({entry.name}) 核心材料映射或材料 ID 不完整')
        if not _is_complete_recommended_skills(entry.recommended_skills):
            errors.append(
                f'代理人 {aid} ({entry.name}) 推荐技能不完整（缺少标准 6 项：{sorted(STANDARD_RECOMMENDED_SKILL_TYPES - set(entry.recommended_skills.keys()))}）'
            )
        fams = {
            ('element', str(entry.element_type)),
            ('profession', str(entry.profession)),
            ('expert', entry.expert_name),
            ('weekly', entry.weekly_name),
        }
        all_families |= fams
        if aid in probe_set:
            if entry.is_teaser:
                errors.append(f'探针代理人 {aid} ({entry.name}) 不应为预告角色')
            probe_families |= fams

    expected_probes = tuple(compute_probe_avatar_ids(catalog.avatars))
    if catalog.probe_avatar_ids != expected_probes:
        errors.append('game_catalog.json 的 probe_avatar_ids 与计算结果不一致')
    if probe_families != all_families:
        errors.append(f'探针集未覆盖全部材料家族，缺失：{sorted(all_families - probe_families)}')

    try:
        if not sync_userscript_catalog_block(catalog, userscript_path=userscript_path, check_only=True):
            errors.append('userscript 中的 CATALOG_PROBE_IDS / CATALOG_KNOWN_IDS 未与 game_catalog.json 同步')
    except (OSError, ValueError) as exc:
        errors.append(f'userscript 探针块校验失败：{exc}')

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='同步插件内置静态游戏库与采集脚本探针清单')
    parser.add_argument(
        '--from-snapshot',
        action='append',
        default=[],
        help='输入全量实采快照 JSON 文件路径（可多次传入累加合并）',
    )
    parser.add_argument(
        '--catalog',
        default=str(BUILTIN_CATALOG_PATH),
        help='目标静态游戏库 JSON 路径',
    )
    parser.add_argument(
        '--sync-userscript',
        action='store_true',
        help='同步更新油猴脚本中的 CATALOG_PROBE_IDS 与 CATALOG_KNOWN_IDS',
    )
    parser.add_argument(
        '--check',
        action='store_true',
        help='仅严格校验 game_catalog.json 与 userscript 探针清单是否完整且一致',
    )
    args = parser.parse_args(argv)
    catalog_path = Path(args.catalog)

    if args.check:
        errors = validate_catalog_file(catalog_path, USERSCRIPT_PATH)
        if errors:
            for msg in errors:
                print(f'错误：{msg}', file=sys.stderr)
            return 1
        catalog = GameCatalog.load_file(catalog_path)
        print(f'校验通过：{len(catalog.avatars)} 位代理人，紧凑探针集 {len(catalog.probe_avatar_ids)} 位')
        return 0

    catalog = GameCatalog.load_file(catalog_path)
    for snap_arg in args.from_snapshot:
        snap_path = Path(snap_arg)
        snap = CultivateSnapshot.from_json_text(snap_path.read_text(encoding='utf-8-sig'))
        catalog = merge_snapshot_into_catalog(catalog, snap)

    if not catalog.avatars:
        print('静态游戏库为空，请通过 --from-snapshot 提供至少一份快照 JSON。', file=sys.stderr)
        return 1

    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(
        json.dumps(catalog.to_dict(), ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    complete_cnt = sum(1 for a in catalog.avatars.values() if a.expert_name and a.weekly_name)
    sig_cnt = sum(1 for a in catalog.avatars.values() if a.signature_weapon_id > 0)
    teaser_cnt = sum(1 for a in catalog.avatars.values() if a.is_teaser)
    rec_cnt = sum(1 for a in catalog.avatars.values() if a.recommended_skills)
    print(
        f'已更新 {catalog_path}：共 {len(catalog.avatars)} 位代理人'
        f'（核心映射完整 {complete_cnt}、专武 ID {sig_cnt}、预告 {teaser_cnt}、推荐技能 {rec_cnt}），'
        f'紧凑覆盖探针 {len(catalog.probe_avatar_ids)} 位：{list(catalog.probe_avatar_ids)}'
    )

    if args.sync_userscript:
        sync_userscript_catalog_block(catalog)
        print(f'已同步更新 {USERSCRIPT_PATH}')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
