"""核心数据模型（仅使用标准库 dataclasses，兼容 OneDragon 发行版运行环境）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ServerRegion(str, Enum):
    """服务器区服。"""

    CN = 'cn'
    GLOBAL = 'global'


class SkillType(int, Enum):
    """米游社 / HoYoLab 养成计算器技能类型编号。"""

    BASIC = 0     # 普通攻击
    SPECIAL = 1   # 特殊技
    DODGE = 2     # 闪避
    CHAIN = 3     # 连携技
    CORE = 5      # 核心技（1~7 对应 0 / A / B / C / D / E / F）
    ASSIST = 6    # 支援技


SKILL_TYPE_LABELS: dict[int, str] = {
    SkillType.BASIC.value: '普通攻击',
    SkillType.DODGE.value: '闪避',
    SkillType.ASSIST.value: '支援技',
    SkillType.SPECIAL.value: '特殊技',
    SkillType.CHAIN.value: '连携技',
    SkillType.CORE.value: '核心技',
}

NORMAL_SKILL_TYPES: tuple[int, ...] = (
    SkillType.BASIC.value,
    SkillType.DODGE.value,
    SkillType.ASSIST.value,
    SkillType.SPECIAL.value,
    SkillType.CHAIN.value,
)

CORE_SKILL_LABELS: dict[int, str] = {
    1: '0',
    2: 'A',
    3: 'B',
    4: 'C',
    5: 'D',
    6: 'E',
    7: 'F',
}


class SynthesisMode(str, Enum):
    """三阶材料（芯片/认证章/音擎组件）缺口折算策略。"""

    CONSERVATIVE_UP = 'conservative_up'  # 仅低阶富余按 3:1 向上合成，高阶不反拆抵低阶
    BIDIRECTIONAL = 'bidirectional'      # 与官方计算器一致：按 1:3:9 双向等价折算为紫等效总数


class DropRateMode(str, Enum):
    """实战模拟室随机掉落区间换算基准。"""

    EXPECTED = 'expected'        # 区间中值期望
    CONSERVATIVE = 'conservative'  # 区间下界保守值


class PlanWriteMode(str, Enum):
    """写入 OneDragon 体力/恶名狩猎计划时的合并策略。"""

    MANAGED_REPLACE = 'managed_replace'  # 仅替换本插件托管的 plan_id，保留用户手动计划
    APPEND = 'append'                    # 追加到现有计划末尾
    OVERWRITE_ALL = 'overwrite_all'      # 清空现有计划后全量写入


class WeaponPlanPolicy(str, Enum):
    """音擎材料核算策略（当目标未手动指定特定音擎时生效）。"""

    SIGNATURE_ONLY = 'signature_only'                # 仅计算已持有的专属音擎（含仓库未装备；未持有则跳过）
    SIGNATURE_OR_EQUIPPED = 'signature_or_equipped'  # 优先已持有专武（含未装备），无专武则跟随当前装备
    EQUIPPED_ONLY = 'equipped_only'                  # 始终跟随代理人当前装备音擎


class PlanScheduleMode(str, Enum):
    """多代理人培养排程策略。"""

    AGGREGATE = 'aggregate'                # 合并总算：汇总全部需求后按副本优先级排程
    SEQUENTIAL_AGENT = 'sequential_agent'  # 按代理人顺位逐个完成


class CommonResourcePriority(str, Enum):
    """按代理人顺位排程时的基础通用资源（丁尼、经验书）沉底策略。"""

    DENNY_GLOBAL_LAST = 'denny_global_last'                  # 仅丁尼全局沉底（默认）
    DENNY_AND_EXP_GLOBAL_LAST = 'denny_and_exp_global_last'  # 丁尼与经验书全局沉底
    FOLLOW_AGENT = 'follow_agent'                            # 跟随代理人（角色内沉底）


class DeepPursuitScope(str, Enum):
    """恶名狩猎深度追猎（60 电量/场）适用范围。"""

    DISABLED = 'disabled'        # 关闭（仅使用每周免费额度）
    FIRST_AGENT = 'first_agent'  # 仅首位待培养代理人
    ALL_AGENTS = 'all_agents'    # 全部已勾选代理人


class CardSplitStrategy(str, Enum):
    """实战模拟室单场怪物卡拆分策略（单卡固定消耗 20 电量）。"""

    AUTO_DAILY = 'auto_daily'  # 按每日估算电量自动选取最大可整除卡数（240/320->4卡，300->5卡）
    FIXED_4 = 'fixed_4'        # 固定 4 卡（80 电量/场，整除 240 / 320）
    FIXED_3 = 'fixed_3'        # 固定 3 卡（60 电量/场，整除 240 / 300）
    FIXED_2 = 'fixed_2'        # 固定 2 卡（40 电量/场，对齐专业挑战室）
    FIXED_1 = 'fixed_1'        # 固定 1 卡（20 电量/场，零余留）
    FIXED_5 = 'fixed_5'        # 固定 5 卡（100 电量/场，场次最少）


COMBAT_SIM_STAMINA_PER_CARD = 20

_FIXED_CARD_LIMITS: dict[CardSplitStrategy, int] = {
    CardSplitStrategy.FIXED_1: 1,
    CardSplitStrategy.FIXED_2: 2,
    CardSplitStrategy.FIXED_3: 3,
    CardSplitStrategy.FIXED_4: 4,
    CardSplitStrategy.FIXED_5: 5,
}


def resolve_max_cards_per_run(
    strategy: CardSplitStrategy = CardSplitStrategy.AUTO_DAILY,
    daily_stamina: int = 240,
) -> int:
    """根据拆卡策略与每日估算电量解析实战模拟室单场最大卡数（1~5）。

    AUTO_DAILY 按每日可用卡数 `daily_stamina // 20` 选取最大可整除的卡数 `k ∈ {5, 4, 3, 2, 1}`：
      - 240 电量（12 卡，自然满体）     -> 4 卡（80 电量/场，3 场正好耗尽 240）
      - 320 电量（16 卡，含汀曼特调+80） -> 4 卡（80 电量/场，4 场正好耗尽 320）
      - 300 电量（15 卡，含浓缩咖啡+60） -> 5 卡（100 电量/场，3 场正好耗尽 300）
      - 180 电量（9 卡）                -> 3 卡（60 电量/场，3 场正好耗尽 180）
      - 280 电量（14 卡）               -> 2 卡（40 电量/场，7 场正好耗尽 280）
      - 220 / 260 等质数卡数            -> 1 卡（20 电量/场，精确零余留）
    """
    fixed = _FIXED_CARD_LIMITS.get(strategy)
    if fixed is not None:
        return fixed
    usable_cards = max(1, int(daily_stamina) // COMBAT_SIM_STAMINA_PER_CARD)
    for k in (5, 4, 3, 2, 1):
        if usable_cards % k == 0:
            return k
    return 1


@dataclass
class ResolvedWeaponState:
    """按音擎策略与仓库记录解析出的实际核算音擎状态（计算引擎与 UI 统一口径）。"""

    weapon_id: int | None
    name: str
    rarity: str = ''
    profession: int = 0
    current_level: int = 0
    current_promotes: int = 0
    source: str = 'none'  # manual | signature_equipped | signature_unequipped | equipped_non_sig | missing_signature | none | disabled
    status_label: str = ''
    signature_name: str = ''


@dataclass
class GameRole:
    """绑定绝区零游戏角色账号信息。"""

    uid: str
    region: str
    nickname: str = ''
    level: int = 0
    region_name: str = ''
    server: ServerRegion = ServerRegion.CN


@dataclass
class SkillState:
    """代理人单个技能状态。"""

    skill_type: int
    level: int  # 普通技 1~12（或含影画加成，见 adjust_mindscape_skill_level）；核心技 1~7


@dataclass
class WeaponInfo:
    """音擎信息（当前装备或图鉴条目）。"""

    weapon_id: int
    name: str
    rarity: str = ''
    profession: int = 0
    level: int = 0
    promotes: int = 0
    star: int = 1
    icon: str = ''


@dataclass
class AvatarDetail:
    """代理人当前养成状态（来自 avatar_basic_list + batch_avatar_detail_v2）。"""

    avatar_id: int
    name: str
    full_name: str = ''
    rarity: str = ''
    element_type: int = 0
    profession: int = 0
    unlocked: bool = False
    is_teaser: bool = False
    level: int = 0
    promotes: int = 1
    rank: int = 0  # 影画 0~6
    skills: dict[int, int] = field(default_factory=dict)  # skill_type -> raw level
    equipped_weapon: WeaponInfo | None = None
    signature_weapon_id: int = 0
    icon: str = ''
    drive_discs: list[dict[str, object]] | None = None  # None 为未采集，空列表为未装备


@dataclass
class CultivateTarget:
    """单个代理人的目标养成配置（可持久化至 plugin_data）。"""

    avatar_id: int
    avatar_name: str = ''
    enabled: bool = True
    target_level: int = 60
    # 技能目标：普通技 1~12，核心技 1~7（7=F）
    target_skills: dict[int, int] = field(
        default_factory=lambda: {
            SkillType.BASIC.value: 11,
            SkillType.DODGE.value: 11,
            SkillType.ASSIST.value: 11,
            SkillType.SPECIAL.value: 11,
            SkillType.CHAIN.value: 11,
            SkillType.CORE.value: 7,
        }
    )
    include_weapon: bool = True
    target_weapon_id: int | None = None
    target_weapon_name: str = ''
    target_weapon_level: int = 60

    def to_dict(self) -> dict:
        return {
            'avatar_id': self.avatar_id,
            'avatar_name': self.avatar_name,
            'enabled': self.enabled,
            'target_level': self.target_level,
            'target_skills': {str(k): int(v) for k, v in self.target_skills.items()},
            'include_weapon': self.include_weapon,
            'target_weapon_id': self.target_weapon_id,
            'target_weapon_name': self.target_weapon_name,
            'target_weapon_level': self.target_weapon_level,
        }

    @classmethod
    def from_dict(cls, data: dict) -> CultivateTarget:
        raw_skills = data.get('target_skills') or {}
        skills = {int(k): int(v) for k, v in raw_skills.items()}
        return cls(
            avatar_id=int(data['avatar_id']),
            avatar_name=str(data.get('avatar_name') or ''),
            enabled=bool(data.get('enabled', True)),
            target_level=int(data.get('target_level', 60)),
            target_skills=skills or cls(avatar_id=0).target_skills,
            include_weapon=bool(data.get('include_weapon', True)),
            target_weapon_id=(
                int(data['target_weapon_id'])
                if data.get('target_weapon_id') is not None
                else None
            ),
            target_weapon_name=str(data.get('target_weapon_name') or ''),
            target_weapon_level=int(data.get('target_weapon_level', 60)),
        )


@dataclass
class MaterialItem:
    """单项养成材料消耗/缺口。"""

    item_id: int
    name: str
    count: int
    icon: str = ''
    rarity: str = ''
    not_opened: bool = False


@dataclass
class AvatarCalcResponse:
    """单角色调用官方 avatar_calc 的结构化响应。"""

    avatar_id: int
    avatar_consume: list[MaterialItem] = field(default_factory=list)
    skill_consume: list[MaterialItem] = field(default_factory=list)
    weapon_consume: list[MaterialItem] = field(default_factory=list)
    need_get: list[MaterialItem] = field(default_factory=list)
    user_owns_materials: dict[int, int] = field(default_factory=dict)
    coin_id: int = 10
    avatar_name: str = ''


@dataclass
class MaterialShortfall:
    """聚合后的单种（或单条材料线）缺口核算结果。"""

    item_id: int
    name: str
    category: str  # denny / agent_exp / weapon_exp / agent_cert / skill_chip / weapon_mod / expert / notorious / special / unknown
    need: int
    owned: int
    synthesized: int = 0
    lack: int = 0
    tier: int = 0  # 0=不分阶, 1=绿, 2=蓝, 3=紫
    family_key: str = ''
    not_opened: bool = False
    rarity: str = ''
    icon: str = ''


@dataclass
class ShortfallBadgeItem:
    """单个副本条目的结构化材料缺口项（用于 UI 彩色品阶徽章渲染）。"""

    name: str
    lack: int
    tier: int = 0   # 0=通用/不分阶, 1=绿, 2=蓝, 3=紫
    unit: str = ''  # 辅助说明，如 '5个/场'、'约 120,000 EXP' 等


@dataclass
class DungeonFarmEntry:
    """换算后的单个 OneDragon 副本刷取条目（可直接转为 ChargePlanItem）。"""

    target_plan: str  # 'charge_plan' | 'notorious_hunt'
    category_name: str
    mission_type_name: str
    mission_name: str | None
    plan_times: int
    card_num: str = '默认数量'  # 仅实战模拟室有效：'1'~'5'
    stamina_per_run: int = 0
    total_stamina: int = 0
    material_label: str = ''
    lack_summary: str = ''
    priority: int = 100
    shortfall_items: list[ShortfallBadgeItem] = field(default_factory=list)
    total_cards: int = 0
    stage_order: int = 0
    stage_key: str = ''
    stage_label: str = ''
    avatar_id: int | None = None
    avatar_name: str = ''


@dataclass
class AgentPlanStage:
    """按代理人顺位排程时的单个代理人阶段核算摘要。"""

    order: int
    stage_key: str
    avatar_id: int
    avatar_name: str = ''
    total_stamina: int = 0
    estimated_days: float = 0.0
    cumulative_stamina: int = 0
    cumulative_days: float = 0.0
    deferred_denny_lack: int = 0        # 全局沉底模式下该顺位分摊的丁尼净缺口（单位：丁尼）
    deferred_agent_exp_lack: int = 0    # 全局沉底模式下该顺位分摊的代理人经验净缺口（单位：EXP）
    deferred_weapon_exp_lack: int = 0   # 全局沉底模式下该顺位分摊的音擎经验净缺口（单位：EXP）
    already_fulfilled: bool = False
    hard_material_fulfilled: bool = False


@dataclass
class PlannerOptions:
    """材料核算与副本拆卡选项。"""

    synthesis_mode: SynthesisMode = SynthesisMode.CONSERVATIVE_UP
    drop_rate_mode: DropRateMode = DropRateMode.EXPECTED
    allow_deep_pursuit: bool = False  # 向后兼容旧配置；显式提供 deep_pursuit_scope 时以其为准
    weekly_free_hunt_quota: int = 3   # 本周全账号共享的免费恶名狩猎额度（跨全部首领共享扣减）
    include_denny: bool = True
    include_agent_exp: bool = True
    include_weapon_exp: bool = True
    daily_stamina: int = 240  # 每日估算电量（自然满体 240；含浓缩咖啡 300 / 含汀曼特调 320）
    weapon_policy: WeaponPlanPolicy = WeaponPlanPolicy.SIGNATURE_ONLY
    schedule_mode: PlanScheduleMode = PlanScheduleMode.AGGREGATE
    common_resource_priority: CommonResourcePriority = CommonResourcePriority.DENNY_GLOBAL_LAST
    deep_pursuit_scope: DeepPursuitScope | None = None
    card_split_strategy: CardSplitStrategy = CardSplitStrategy.AUTO_DAILY

    def resolved_max_cards_per_run(self) -> int:
        """解析当前生效的实战模拟室单场最大卡数（1~5）。"""
        return resolve_max_cards_per_run(self.card_split_strategy, self.daily_stamina)

    def resolved_deep_pursuit_scope(self) -> DeepPursuitScope:
        """解析生效的深度追猎范围（兼容旧布尔配置，并在合并总算模式下安全降级）。"""
        if self.deep_pursuit_scope is not None:
            scope = self.deep_pursuit_scope
        else:
            scope = (
                DeepPursuitScope.ALL_AGENTS
                if self.allow_deep_pursuit
                else DeepPursuitScope.DISABLED
            )
        if self.schedule_mode == PlanScheduleMode.AGGREGATE and scope == DeepPursuitScope.FIRST_AGENT:
            return DeepPursuitScope.DISABLED
        return scope


@dataclass
class PlanCalculationSummary:
    """多角色联合规划的完整汇总输出。"""

    material_lines: list[MaterialShortfall] = field(default_factory=list)
    charge_plan_entries: list[DungeonFarmEntry] = field(default_factory=list)
    notorious_hunt_entries: list[DungeonFarmEntry] = field(default_factory=list)
    unmapped_materials: list[MaterialShortfall] = field(default_factory=list)
    special_materials: list[MaterialShortfall] = field(default_factory=list)  # 仓鼠笼访问器等非副本材料
    total_stamina: int = 0
    estimated_days: float = 0.0
    warnings: list[str] = field(default_factory=list)
    agent_stages: list[AgentPlanStage] = field(default_factory=list)
    schedule_mode: PlanScheduleMode = PlanScheduleMode.AGGREGATE
