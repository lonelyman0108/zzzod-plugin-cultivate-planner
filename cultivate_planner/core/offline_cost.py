"""绝区零精确离线逐级养成消耗引擎（数据核验自游戏解包表 zzz-nanoka-data-0delay）。

用于在导入浏览器采集快照后，完全离线调整每个代理人的目标等级、5 项普通技、
核心技 A~F 及目标音擎等级并实时重算所需材料。

核验口径：
- 代理人 S/A 级消耗完全一致：1→60 需 900,000 EXP（喂经验书 0 丁尼）、突破 1→6 需 800,000 丁尼 + 4绿/32蓝/30紫认证章；
- 普通技 1→12：每项需 500,000 丁尼 + 5绿/15蓝/50紫芯片 + 1「仓鼠笼」访问器；
- 核心技 0→F（等级 1→7）：需 405,000 丁尼 + 60 高维数据 + 9 周本核心材料；
- 音擎 1→60 按稀有度 S/A/B 严格分三档（600k/480k/360k EXP；400k/320k/240k 丁尼）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .material_map import normalize_material_name
from .models import (
    CORE_SKILL_LABELS,
    NORMAL_SKILL_TYPES,
    PHASE_AVATAR_KEY,
    PHASE_SKILL_KEY,
    PHASE_WEAPON_KEY,
    AvatarCalcResponse,
    AvatarDetail,
    CostIssue,
    CultivateTarget,
    MaterialItem,
    ResolvedWeaponState,
    SkillType,
    WeaponInfo,
    WeaponPlanPolicy,
)


def adjust_mindscape_skill_level(
    raw_level: int,
    skill_type: int,
    rank: int,
    strip_mindscape_bonus: bool = True,
) -> int:
    """将详情页技能等级校正为计算器基础等级（1~12）。

    绝区零 3 影画使 5 项普通技 +2，5 影画再 +2（共 +4，上限 16）；
    基础养成消耗按未含影画加成的基础等级（1~12）计算。
    核心技（skill_type=5）不受影画加成，范围为 1~7。
    """
    if skill_type == SkillType.CORE.value:
        return max(1, min(7, raw_level))
    if not strip_mindscape_bonus:
        return max(1, min(12, raw_level))
    bonus = 0
    if rank >= 5:
        bonus = 4
    elif rank >= 3:
        bonus = 2
    return max(1, min(12, raw_level - bonus))

# ─── 精确逐级经验表（索引 lv-1 表示从 lv 升至 lv+1 所需 EXP）────────────────────

AGENT_LEVEL_EXP: tuple[int, ...] = (
    50, 150, 250, 400, 600, 800, 1000, 1250, 1500, 1800,
    1935, 2065, 2200, 2335, 2465, 2600, 2735, 2865, 3000, 4680,
    4975, 5265, 5560, 5855, 6145, 6440, 6735, 7025, 7320, 10800,
    11400, 12000, 12600, 13200, 13800, 14400, 15000, 15600, 16200, 17100,
    18300, 19500, 20700, 21900, 23100, 24300, 25500, 26700, 27900, 34200,
    36600, 39000, 41400, 43800, 46200, 48600, 51000, 53400, 55800, 0,
)

# 代理人突破（键 1..5 分别表示 10/20/30/40/50 级突破，promotes 从 k 升至 k+1）
# 值: (denny, tier_1_based, cert_count)
AGENT_PROMOTE_COSTS: dict[int, tuple[int, int, int]] = {
    1: (24_000, 1, 4),
    2: (56_000, 2, 12),
    3: (120_000, 2, 20),
    4: (200_000, 3, 10),
    5: (400_000, 3, 20),
}

# 普通技升级（键 1..11 表示从 lv 升至 lv+1）
# 值: (denny, tier_1_based, chip_count, hamster_cage_count)
NORMAL_SKILL_COSTS: dict[int, tuple[int, int, int, int]] = {
    1: (2_000, 1, 2, 0),
    2: (3_000, 1, 3, 0),
    3: (6_000, 2, 2, 0),
    4: (9_000, 2, 3, 0),
    5: (12_000, 2, 4, 0),
    6: (18_000, 2, 6, 0),
    7: (45_000, 3, 5, 0),
    8: (67_500, 3, 8, 0),
    9: (90_000, 3, 10, 0),
    10: (112_500, 3, 12, 0),
    11: (135_000, 3, 15, 1),
}

# 核心技升级（键 1..6 表示从 0→A, A→B, B→C, C→D, D→E, E→F）
# 值: (denny, expert_count, weekly_count)
CORE_SKILL_COSTS: dict[int, tuple[int, int, int]] = {
    1: (5_000, 0, 0),
    2: (12_000, 2, 0),
    3: (28_000, 4, 0),
    4: (60_000, 9, 2),
    5: (100_000, 15, 3),
    6: (200_000, 30, 4),
}

# 音擎逐级经验表（索引 0..59，sum: S=600,000 / A=480,000 / B=360,000）
WEAPON_LEVEL_EXP: dict[str, tuple[int, ...]] = {
    'S': (
        50, 100, 150, 200, 300, 400, 500, 600, 750, 950,
        1200, 1290, 1380, 1465, 1555, 1640, 1735, 1825, 1910, 2000,
        3120, 3315, 3510, 3705, 3900, 4100, 4295, 4490, 4685, 4880,
        7200, 7600, 8000, 8400, 8800, 9200, 9600, 10000, 10400, 10800,
        11400, 12200, 13000, 13800, 14600, 15400, 16200, 17000, 17800, 18600,
        22800, 24400, 26000, 27600, 29200, 30800, 32400, 34000, 35600, 37200,
    ),
    'A': (
        40, 80, 120, 160, 240, 320, 400, 480, 600, 760,
        960, 1030, 1105, 1170, 1245, 1310, 1390, 1460, 1530, 1600,
        2495, 2650, 2810, 2965, 3120, 3280, 3435, 3590, 3750, 3905,
        5760, 6080, 6400, 6720, 7040, 7360, 7680, 8000, 8320, 8640,
        9120, 9760, 10400, 11040, 11680, 12320, 12960, 13600, 14240, 14880,
        18240, 19520, 20800, 22080, 23360, 24640, 25920, 27200, 28480, 29760,
    ),
    'B': (
        30, 60, 90, 120, 180, 240, 300, 360, 450, 570,
        720, 770, 830, 880, 935, 985, 1040, 1095, 1145, 1200,
        1870, 1990, 2105, 2225, 2340, 2460, 2575, 2695, 2810, 2930,
        4320, 4560, 4800, 5040, 5280, 5520, 5760, 6000, 6240, 6480,
        6840, 7320, 7800, 8280, 8760, 9240, 9720, 10200, 10680, 11160,
        13680, 14640, 15600, 16560, 17520, 18480, 19440, 20400, 21360, 22320,
    ),
}

# 音擎改装（索引 0..4 对应 10/20/30/40/50 级改装，promotes 从 p 升至 p+1）
# 值: (denny, tier_1_based, component_count)
WEAPON_PROMOTE_COSTS: dict[str, tuple[tuple[int, int, int], ...]] = {
    'S': (
        (12_000, 1, 4),
        (28_000, 2, 12),
        (60_000, 2, 20),
        (100_000, 3, 10),
        (200_000, 3, 20),
    ),
    'A': (
        (9_600, 1, 3),
        (22_400, 2, 10),
        (48_000, 2, 16),
        (80_000, 3, 8),
        (160_000, 3, 16),
    ),
    'B': (
        (7_200, 1, 2),
        (16_800, 2, 7),
        (36_000, 2, 12),
        (60_000, 3, 6),
        (120_000, 3, 12),
    ),
}

# ─── 特性 / 属性编号 → 材料名映射（覆盖 1.0~3.2 全部 7 特性与 7 属性）─────────────

PROFESSION_CERT_NAMES: dict[int, tuple[str, str, str]] = {
    1: ('初阶强攻认证章', '高阶强攻认证章', '先行者认证章'),
    2: ('初阶击破认证章', '高阶击破认证章', '破阵者认证章'),
    3: ('初阶异常认证章', '高阶异常认证章', '掌控者认证章'),
    4: ('初阶支援认证章', '高阶支援认证章', '统御者认证章'),
    5: ('初阶防护认证章', '高阶防护认证章', '捍卫者认证章'),
    6: ('初阶命破认证章', '高阶命破认证章', '裁决者认证章'),
    7: ('初阶锋御认证章', '高阶锋御认证章', '执锋者认证章'),
}

PROFESSION_WEAPON_MOD_NAMES: dict[int, tuple[str, str, str]] = {
    1: ('强攻组件', '增强型强攻组件', '特化型强攻组件'),
    2: ('击破组件', '增强型击破组件', '特化型击破组件'),
    3: ('异常组件', '增强型异常组件', '特化型异常组件'),
    4: ('支援组件', '增强型支援组件', '特化型支援组件'),
    5: ('防护组件', '增强型防护组件', '特化型防护组件'),
    6: ('命破组件', '增强型命破组件', '特化型命破组件'),
    7: ('锋御组件', '增强型锋御组件', '特化型锋御组件'),
}

ELEMENT_CHIP_NAMES: dict[int, tuple[str, str, str]] = {
    200: ('基础物理芯片', '进阶物理芯片', '特化物理芯片'),
    201: ('基础引燃芯片', '进阶引燃芯片', '特化引燃芯片'),
    202: ('基础冰结芯片', '进阶冰结芯片', '特化冰结芯片'),
    203: ('基础电击芯片', '进阶电击芯片', '特化电击芯片'),
    204: ('基础风蚀芯片', '进阶风蚀芯片', '特化风蚀芯片'),
    205: ('基础以太芯片', '进阶以太芯片', '特化以太芯片'),
    300: ('基础流明芯片', '进阶流明芯片', '特化流明芯片'),
}

DENNY_ID = 10
SENIOR_LOG_ID = 300003
WEAPON_MODULE_ID = 301003
HAMSTER_CAGE_ID = 100941


@dataclass
class AvatarBossMaterials:
    """单个代理人核心技所需的高维数据与周本材料名（可由快照中官方计算结果自动提取）。"""

    expert_name: str = ''
    expert_id: int = 0
    weekly_name: str = ''
    weekly_id: int = 0
    cert_names: tuple[str, str, str] | None = None
    chip_names: tuple[str, str, str] | None = None

    @property
    def is_complete(self) -> bool:
        """高维数据与周本核心材料名称是否均已采集完整。"""
        return bool(self.expert_name and self.weekly_name)


def _synthetic_id(name: str, known_name_to_id: dict[str, int]) -> int:
    norm = normalize_material_name(name)
    if norm in known_name_to_id:
        return known_name_to_id[norm]
    # 稳定正整数占位 ID（900_000_000 段），避免与官方 ID 冲突，计算器会同时按名称匹配库存与路由
    h = 0
    for ch in norm:
        h = (h * 131 + ord(ch)) & 0x0FFFFFFF
    return 900_000_000 + h


def required_avatar_promotes(level: int) -> int:
    """达到目标代理人等级所需的最低突破阶段（1~6）。"""
    lv = max(1, min(60, int(level)))
    return (lv - 1) // 10 + 1


def avatar_level_cap(promotes: int) -> int:
    """由突破阶段（1~6）推算代理人当前等级上限（10~60）。"""
    return min(60, max(1, int(promotes)) * 10)


def required_weapon_promotes(level: int) -> int:
    """达到目标音擎等级所需的最低改装阶段（0~5）。"""
    lv = max(0, min(60, int(level)))
    if lv <= 10:
        return 0
    return (lv - 1) // 10


def weapon_level_cap(promotes: int) -> int:
    """由改装阶段（0~5）推算音擎当前等级上限（10~60）。"""
    return min(60, (max(0, int(promotes)) + 1) * 10)


def get_agent_base_skills(
    detail: AvatarDetail,
    strip_mindscape_bonus: bool = True,
) -> dict[int, int]:
    """返回代理人剥离 3/5 影画加成后的 5 项普通技基础等级。"""
    out: dict[int, int] = {}
    for st in NORMAL_SKILL_TYPES:
        raw = detail.skills.get(st, 1) if detail.unlocked else 1
        out[st] = adjust_mindscape_skill_level(
            raw, st, detail.rank, strip_mindscape_bonus=strip_mindscape_bonus
        )
    return out


_RECOMMENDED_SKILL_TYPES = frozenset({*NORMAL_SKILL_TYPES, SkillType.CORE.value})


def _parse_strict_int(raw: object) -> int | None:
    """严格解析整数（拒绝 bool、float、容器等隐式强转）。"""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if s and (s.isdigit() or (len(s) > 1 and s[0] in '+-' and s[1:].isdigit())):
            return int(s)
    return None


def normalize_recommended_skills(raw: object) -> dict[int, int]:
    """清洗并规整官网方案推荐技能等级映射（普通技 1..12，核心技 1..7）。

    支持 dict（`{"0": 11, ...}`）或官方原始 list（`[{"skill_type": 0, "level": 11}, ...]`）。
    重复 `skill_type` 取最大有效等级，拒绝布尔/对象等非法类型；
    若包含有效推荐项但未显式指定核心技，则自动补齐核心技 F（7），与官方计算器规则一致。
    """
    parsed: dict[int, int] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            st = _parse_strict_int(k)
            lv = _parse_strict_int(v)
            if st is None or lv is None or st not in _RECOMMENDED_SKILL_TYPES or lv <= 0:
                continue
            cap = 7 if st == SkillType.CORE.value else 12
            clamped = max(1, min(cap, lv))
            parsed[st] = max(parsed.get(st, 0), clamped)
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict) or 'skill_type' not in entry or 'level' not in entry:
                continue
            st = _parse_strict_int(entry['skill_type'])
            lv = _parse_strict_int(entry['level'])
            if st is None or lv is None or st not in _RECOMMENDED_SKILL_TYPES or lv <= 0:
                continue
            cap = 7 if st == SkillType.CORE.value else 12
            clamped = max(1, min(cap, lv))
            parsed[st] = max(parsed.get(st, 0), clamped)

    if not parsed:
        return {}
    if SkillType.CORE.value not in parsed:
        parsed[SkillType.CORE.value] = 7
    return parsed


def resolve_recommended_target_skills(
    detail: AvatarDetail,
    *,
    strip_mindscape_bonus: bool = True,
) -> dict[int, int] | None:
    """将代理人的官网推荐技能等级转换为完整 6 项目标技能，并保证不低于当前基础等级。

    若快照不含该代理人的推荐技能数据，返回 None。
    """
    rec = normalize_recommended_skills(detail.recommended_skills)
    if not rec:
        return None
    cur_base = get_agent_base_skills(detail, strip_mindscape_bonus=strip_mindscape_bonus)
    target_skills: dict[int, int] = {}
    for st in NORMAL_SKILL_TYPES:
        rec_lv = rec.get(st, 1)
        target_skills[st] = max(cur_base.get(st, 1), rec_lv)
    cur_core = (
        max(1, min(7, int(detail.skills.get(SkillType.CORE.value, 1))))
        if detail.unlocked
        else 1
    )
    target_skills[SkillType.CORE.value] = max(cur_core, rec.get(SkillType.CORE.value, 7))
    return target_skills


def format_recommended_skills_summary(detail: AvatarDetail) -> str:
    """格式化单行官网推荐技能摘要（例：`核心 F · 普9 / 闪7 / 支11 / 特12 / 连11`）。"""
    rec = normalize_recommended_skills(detail.recommended_skills)
    if not rec:
        return ''
    core_label = CORE_SKILL_LABELS.get(rec.get(SkillType.CORE.value, 7), 'F')
    short_names = (
        (SkillType.BASIC.value, '普'),
        (SkillType.DODGE.value, '闪'),
        (SkillType.ASSIST.value, '支'),
        (SkillType.SPECIAL.value, '特'),
        (SkillType.CHAIN.value, '连'),
    )
    parts = [f'{short}{rec.get(st, 1)}' for st, short in short_names]
    return f'核心 {core_label} · ' + ' / '.join(parts)


def _match_weapon_level_promotes(
    weapon_id: int,
    equipped_weapon: WeaponInfo | None,
    owned_list: list[tuple[int, int]],
    prefer_highest_owned: bool,
) -> tuple[int, int]:
    """解析单把音擎的实际当前等级与改装阶段（避免同款多把音擎错配）。"""
    if equipped_weapon is not None and equipped_weapon.weapon_id == weapon_id:
        cur_lv = max(0, int(equipped_weapon.level))
        if owned_list:
            matches = [p for lv, p in owned_list if lv == cur_lv]
            cur_promotes = max(matches) if matches else required_weapon_promotes(cur_lv)
        else:
            cur_promotes = required_weapon_promotes(cur_lv)
        return cur_lv, cur_promotes
    if owned_list and prefer_highest_owned:
        best_lv, best_prom = max(owned_list, key=lambda x: (x[0], x[1]))
        return max(0, int(best_lv)), max(0, int(best_prom))
    return 0, 0


def resolve_effective_weapon(
    detail: AvatarDetail,
    target: CultivateTarget,
    weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] | None = None,
    weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY,
) -> ResolvedWeaponState:
    """统一解析当前目标实际参与核算的音擎（支持已持有但未装备的专属音擎）。"""
    catalog = weapon_catalog or {}
    sig_id = int(detail.signature_weapon_id or 0)
    sig_entry = catalog.get(sig_id) if sig_id else None
    sig_winfo = sig_entry[0] if sig_entry else None
    sig_owned = sig_entry[1] if sig_entry else []
    sig_name = sig_winfo.name if sig_winfo else ''

    if not target.include_weapon:
        return ResolvedWeaponState(
            weapon_id=None,
            name='',
            profession=detail.profession,
            source='disabled',
            status_label='不计音擎',
            signature_name=sig_name,
        )

    eq = detail.equipped_weapon
    sig_equipped = bool(sig_id and eq is not None and eq.weapon_id == sig_id)
    sig_is_owned = sig_equipped or bool(sig_owned)

    # 1. 用户在目标编辑弹窗中手动指定了某把音擎
    if target.target_weapon_id is not None:
        wid = int(target.target_weapon_id)
        entry = catalog.get(wid)
        winfo = entry[0] if entry else None
        owned_list = entry[1] if entry else []
        is_sig = bool(sig_id and wid == sig_id)
        is_eq = bool(eq is not None and eq.weapon_id == wid)
        cur_lv, cur_prom = _match_weapon_level_promotes(wid, eq, owned_list, prefer_highest_owned=True)
        wname = (
            (winfo.name if winfo and winfo.name else '')
            or (eq.name if is_eq and eq and eq.name else '')
            or target.target_weapon_name
            or f'音擎#{wid}'
        )
        wr = (
            (winfo.rarity if winfo and winfo.rarity else '')
            or (eq.rarity if is_eq and eq and eq.rarity else '')
            or 'S'
        ).upper()
        wp = (
            (winfo.profession if winfo and winfo.profession else 0)
            or (eq.profession if is_eq and eq and eq.profession else 0)
            or detail.profession
        )
        if is_sig and is_eq:
            src, lbl = 'signature_equipped', '专武·已装'
        elif is_sig and owned_list:
            src, lbl = 'signature_unequipped', '专武·仓库'
        elif is_sig:
            src, lbl = 'manual', '专武·未持有'
        elif is_eq:
            src, lbl = 'equipped_non_sig', '非专武·已装'
        elif owned_list:
            src, lbl = 'manual', '指定·仓库'
        else:
            src, lbl = 'manual', '指定·未持有'
        return ResolvedWeaponState(
            weapon_id=wid,
            name=wname,
            rarity=wr,
            profession=wp,
            current_level=cur_lv,
            current_promotes=cur_prom,
            source=src,
            status_label=lbl,
            signature_name=sig_name,
        )

    # 2. 未手动指定音擎：按全局 WeaponPlanPolicy 自动解析
    def _from_signature_equipped() -> ResolvedWeaponState:
        assert eq is not None
        cur_lv, cur_prom = _match_weapon_level_promotes(sig_id, eq, sig_owned, prefer_highest_owned=False)
        return ResolvedWeaponState(
            weapon_id=sig_id,
            name=eq.name or sig_name or f'音擎#{sig_id}',
            rarity=((sig_winfo.rarity if sig_winfo and sig_winfo.rarity else eq.rarity) or 'S').upper(),
            profession=(sig_winfo.profession if sig_winfo and sig_winfo.profession else eq.profession) or detail.profession,
            current_level=cur_lv,
            current_promotes=cur_prom,
            source='signature_equipped',
            status_label='专武·已装',
            signature_name=sig_name or eq.name,
        )

    def _from_signature_warehouse() -> ResolvedWeaponState:
        cur_lv, cur_prom = _match_weapon_level_promotes(sig_id, None, sig_owned, prefer_highest_owned=True)
        return ResolvedWeaponState(
            weapon_id=sig_id,
            name=sig_name or f'音擎#{sig_id}',
            rarity=(sig_winfo.rarity if sig_winfo and sig_winfo.rarity else 'S').upper(),
            profession=(sig_winfo.profession if sig_winfo and sig_winfo.profession else detail.profession),
            current_level=cur_lv,
            current_promotes=cur_prom,
            source='signature_unequipped',
            status_label='专武·仓库',
            signature_name=sig_name,
        )

    def _from_equipped() -> ResolvedWeaponState:
        assert eq is not None
        entry = catalog.get(eq.weapon_id)
        winfo = entry[0] if entry else None
        owned_list = entry[1] if entry else []
        cur_lv, cur_prom = _match_weapon_level_promotes(eq.weapon_id, eq, owned_list, prefer_highest_owned=False)
        is_sig = bool(sig_id and eq.weapon_id == sig_id)
        return ResolvedWeaponState(
            weapon_id=eq.weapon_id,
            name=eq.name or (winfo.name if winfo else f'音擎#{eq.weapon_id}'),
            rarity=((winfo.rarity if winfo and winfo.rarity else eq.rarity) or 'S').upper(),
            profession=(winfo.profession if winfo and winfo.profession else eq.profession) or detail.profession,
            current_level=cur_lv,
            current_promotes=cur_prom,
            source='signature_equipped' if is_sig else 'equipped_non_sig',
            status_label='专武·已装' if is_sig else '非专武·已装',
            signature_name=sig_name,
        )

    if weapon_policy == WeaponPlanPolicy.SIGNATURE_ONLY:
        if sig_equipped:
            return _from_signature_equipped()
        if sig_is_owned:
            return _from_signature_warehouse()
        return ResolvedWeaponState(
            weapon_id=None,
            name='',
            profession=detail.profession,
            source='missing_signature',
            status_label='未持有专武',
            signature_name=sig_name,
        )

    if weapon_policy == WeaponPlanPolicy.SIGNATURE_OR_EQUIPPED:
        if sig_equipped:
            return _from_signature_equipped()
        if sig_is_owned:
            return _from_signature_warehouse()
        if eq is not None:
            return _from_equipped()
        return ResolvedWeaponState(
            weapon_id=None,
            name='',
            profession=detail.profession,
            source='none',
            status_label='未装备音擎',
            signature_name=sig_name,
        )

    # WeaponPlanPolicy.EQUIPPED_ONLY
    if eq is not None:
        return _from_equipped()
    return ResolvedWeaponState(
        weapon_id=None,
        name='',
        profession=detail.profession,
        source='none',
        status_label='未装备音擎',
        signature_name=sig_name,
    )


def is_agent_unmaxed(
    detail: AvatarDetail,
    weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] | None = None,
    weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY,
) -> bool:
    """判断已拥有代理人是否尚未达到满级（等级<60、核心技<F 或生效音擎<60）。"""
    if not detail.unlocked:
        return False
    if detail.level < 60:
        return True
    if detail.skills.get(SkillType.CORE.value, 1) < 7:
        return True
    probe = CultivateTarget(avatar_id=detail.avatar_id, include_weapon=True, target_weapon_id=None, target_weapon_level=60)
    resolved = resolve_effective_weapon(detail, probe, weapon_catalog=weapon_catalog, weapon_policy=weapon_policy)
    return resolved.weapon_id is not None and resolved.current_level < 60


def is_target_fulfilled(
    detail: AvatarDetail,
    target: CultivateTarget,
    weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] | None = None,
    weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY,
    strip_mindscape_bonus: bool = True,
) -> bool:
    """判断代理人的当前练度是否已全面达到该目标（无需再刷任何材料）。"""
    if not detail.unlocked:
        return False
    if detail.level < target.target_level:
        return False
    if detail.promotes < required_avatar_promotes(target.target_level):
        return False
    if detail.skills.get(SkillType.CORE.value, 1) < target.target_skills.get(SkillType.CORE.value, 1):
        return False
    base_skills = get_agent_base_skills(detail, strip_mindscape_bonus=strip_mindscape_bonus)
    for st in NORMAL_SKILL_TYPES:
        if base_skills.get(st, 1) < int(target.target_skills.get(st, 1)):
            return False
    resolved = resolve_effective_weapon(detail, target, weapon_catalog=weapon_catalog, weapon_policy=weapon_policy)
    if resolved.weapon_id is not None:
        if resolved.current_level < target.target_weapon_level:
            return False
        if resolved.current_promotes < required_weapon_promotes(target.target_weapon_level):
            return False
    return True


def compute_avatar_consume_offline(
    detail: AvatarDetail,
    target: CultivateTarget,
    weapon_catalog: dict[int, tuple[WeaponInfo, list[tuple[int, int]]]] | None = None,
    boss_materials: AvatarBossMaterials | None = None,
    known_name_to_id: dict[str, int] | None = None,
    strip_mindscape_bonus: bool = True,
    weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY,
) -> tuple[AvatarCalcResponse, list[str]]:
    """根据当前练度与目标等级离线精确核算所需材料（返回 AvatarCalcResponse 与警告列表）。"""
    name_to_id = {
        normalize_material_name(k): int(v)
        for k, v in (known_name_to_id or {}).items()
    }
    name_to_id.setdefault('丁尼', DENNY_ID)
    name_to_id.setdefault('资深调查员记录', SENIOR_LOG_ID)
    name_to_id.setdefault('音擎能源模块', WEAPON_MODULE_ID)
    name_to_id.setdefault('「仓鼠笼」访问器', HAMSTER_CAGE_ID)

    warnings: list[str] = []
    cost_issues: list[CostIssue] = []

    def add_issue(phase_key: str, message: str) -> None:
        warnings.append(message)
        cost_issues.append(
            CostIssue(
                avatar_id=detail.avatar_id,
                avatar_name=detail.name or f'代理人#{detail.avatar_id}',
                phase_key=phase_key,
                message=message,
            )
        )

    avatar_bucket: dict[str, int] = {}
    skill_bucket: dict[str, int] = {}
    weapon_bucket: dict[str, int] = {}

    def add(bucket: dict[str, int], name: str, count: int) -> None:
        if count <= 0 or not name:
            return
        norm = normalize_material_name(name)
        bucket[norm] = bucket.get(norm, 0) + int(count)

    # 1. 代理人等级 EXP + 晋升认证章 + 丁尼
    cur_lv = max(1, detail.level) if detail.unlocked and detail.level > 0 else 1
    tgt_lv = max(cur_lv, min(60, target.target_level))
    cur_promotes = (
        max(required_avatar_promotes(cur_lv), detail.promotes)
        if detail.unlocked and detail.promotes > 0
        else 1
    )
    tgt_promotes = max(cur_promotes, required_avatar_promotes(tgt_lv))

    if tgt_lv > cur_lv:
        need_exp = sum(AGENT_LEVEL_EXP[cur_lv - 1 : tgt_lv - 1])
        # 以资深调查员记录（3000 EXP）计入，calculator 会自动合并背包中绿/蓝/紫三种经验书
        if need_exp > 0:
            add(avatar_bucket, '资深调查员记录', math.ceil(need_exp / 3000))

    cert_names = (
        (boss_materials.cert_names if boss_materials and boss_materials.cert_names else None)
        or PROFESSION_CERT_NAMES.get(detail.profession)
    )
    if tgt_promotes > cur_promotes:
        for p in range(cur_promotes, min(6, tgt_promotes)):
            denny, tier, cnt = AGENT_PROMOTE_COSTS[p]
            add(avatar_bucket, '丁尼', denny)
            if cert_names:
                add(avatar_bucket, cert_names[tier - 1], cnt)
            else:
                add_issue(PHASE_AVATAR_KEY, f'{detail.name}: 未知特性编号 profession={detail.profession}，无法计算认证章')

    # 2. 5 项普通技能 1..12
    chip_names = (
        (boss_materials.chip_names if boss_materials and boss_materials.chip_names else None)
        or ELEMENT_CHIP_NAMES.get(detail.element_type)
    )
    for st in NORMAL_SKILL_TYPES:
        raw_cur = detail.skills.get(st, 1) if detail.unlocked else 1
        cur_sk = adjust_mindscape_skill_level(
            raw_cur, st, detail.rank, strip_mindscape_bonus=strip_mindscape_bonus
        )
        tgt_sk = max(cur_sk, min(12, int(target.target_skills.get(st, cur_sk))))
        for lv in range(cur_sk, tgt_sk):
            denny, tier, cnt, cage = NORMAL_SKILL_COSTS[lv]
            add(skill_bucket, '丁尼', denny)
            if chip_names:
                add(skill_bucket, chip_names[tier - 1], cnt)
            else:
                add_issue(PHASE_SKILL_KEY, f'{detail.name}: 未知属性编号 element={detail.element_type}，无法计算技能芯片')
            if cage:
                add(skill_bucket, '「仓鼠笼」访问器', cage)

    # 3. 核心技 1..7 (0..F)
    cur_core = max(1, min(7, detail.skills.get(SkillType.CORE.value, 1))) if detail.unlocked else 1
    tgt_core = max(cur_core, min(7, int(target.target_skills.get(SkillType.CORE.value, cur_core))))
    need_expert = 0
    need_weekly = 0
    for clv in range(cur_core, tgt_core):
        denny, exp_cnt, wk_cnt = CORE_SKILL_COSTS[clv]
        add(skill_bucket, '丁尼', denny)
        need_expert += exp_cnt
        need_weekly += wk_cnt

    if need_expert > 0:
        if boss_materials and boss_materials.expert_name:
            add(skill_bucket, boss_materials.expert_name, need_expert)
        else:
            add_issue(
                PHASE_SKILL_KEY,
                f'{detail.name}：快照未包含该代理人的核心技高维数据材料映射（缺 {need_expert} 个），'
                f'请在浏览器采集器中重新执行全量采集',
            )
    if need_weekly > 0:
        if boss_materials and boss_materials.weekly_name:
            add(skill_bucket, boss_materials.weekly_name, need_weekly)
        else:
            add_issue(
                PHASE_SKILL_KEY,
                f'{detail.name}：快照未包含该代理人的周本核心材料映射（缺 {need_weekly} 个），'
                f'请在浏览器采集器中重新执行全量采集',
            )

    # 4. 音擎等级 + 改装（经 resolve_effective_weapon 统一处理已装专武 / 仓库未装专武 / 手动指定）
    resolved_wp = resolve_effective_weapon(
        detail=detail,
        target=target,
        weapon_catalog=weapon_catalog,
        weapon_policy=weapon_policy,
    )
    if resolved_wp.weapon_id is not None:
        w_cur_lv = resolved_wp.current_level
        w_cur_promotes = resolved_wp.current_promotes
        rarity_key = resolved_wp.rarity if resolved_wp.rarity in WEAPON_LEVEL_EXP else 'S'
        w_tgt_lv = max(w_cur_lv, min(60, target.target_weapon_level))
        if w_tgt_lv > w_cur_lv:
            exp_arr = WEAPON_LEVEL_EXP[rarity_key]
            # 音擎数组索引 0 表示 0→1，0→60 共 60 项总和 600k/480k/360k
            start_idx = max(0, w_cur_lv)
            end_idx = min(len(exp_arr), w_tgt_lv)
            w_need_exp = sum(exp_arr[start_idx:end_idx])
            if w_need_exp > 0:
                add(weapon_bucket, '音擎能源模块', math.ceil(w_need_exp / 3000))

        w_tgt_promotes = max(w_cur_promotes, required_weapon_promotes(w_tgt_lv))
        mod_names = PROFESSION_WEAPON_MOD_NAMES.get(resolved_wp.profession)
        if w_tgt_promotes > w_cur_promotes:
            promote_arr = WEAPON_PROMOTE_COSTS[rarity_key]
            for p in range(w_cur_promotes, min(5, w_tgt_promotes)):
                denny, tier, cnt = promote_arr[p]
                add(weapon_bucket, '丁尼', denny)
                if mod_names:
                    add(weapon_bucket, mod_names[tier - 1], cnt)
                else:
                    add_issue(
                        PHASE_WEAPON_KEY,
                        f'音擎#{resolved_wp.weapon_id}: 未知特性 profession={resolved_wp.profession}，无法计算改装组件',
                    )

    def to_items(bucket: dict[str, int]) -> list[MaterialItem]:
        return [
            MaterialItem(
                item_id=_synthetic_id(name, name_to_id),
                name=name,
                count=cnt,
            )
            for name, cnt in bucket.items()
            if cnt > 0
        ]

    resp = AvatarCalcResponse(
        avatar_id=detail.avatar_id,
        avatar_consume=to_items(avatar_bucket),
        skill_consume=to_items(skill_bucket),
        weapon_consume=to_items(weapon_bucket),
        user_owns_materials={},
        coin_id=DENNY_ID,
        avatar_name=detail.name or f'代理人#{detail.avatar_id}',
        cost_issues=cost_issues,
    )
    return resp, warnings
