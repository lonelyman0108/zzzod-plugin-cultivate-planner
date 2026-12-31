"""养成材料规划插件应用级配置（落盘至 `config/<02d>/<group_id>/cultivate_planner.yml`）。"""

from __future__ import annotations

from one_dragon.base.operation.application.application_config import ApplicationConfig

from . import const
from .core.models import (
    CardSplitStrategy,
    CommonResourcePriority,
    DeepPursuitScope,
    DefaultTargetPreset,
    DropRateMode,
    PhaseDennyPriority,
    PhaseOrder,
    PlannerOptions,
    PlanScheduleMode,
    PlanWriteMode,
    SynthesisMode,
    WeaponPlanPolicy,
)


class CultivatePlannerConfig(ApplicationConfig):
    """持久化换算策略、写入模式与默认战斗编队设置。"""

    def __init__(self, instance_idx: int, group_id: str):
        ApplicationConfig.__init__(
            self,
            instance_idx=instance_idx,
            group_id=group_id,
            app_id=const.APP_ID,
        )

    @property
    def synthesis_mode(self) -> str:
        return str(self.get('synthesis_mode', SynthesisMode.CONSERVATIVE_UP.value))

    @synthesis_mode.setter
    def synthesis_mode(self, value: str) -> None:
        self.update('synthesis_mode', value)

    @property
    def drop_rate_mode(self) -> str:
        return str(self.get('drop_rate_mode', DropRateMode.EXPECTED.value))

    @drop_rate_mode.setter
    def drop_rate_mode(self, value: str) -> None:
        self.update('drop_rate_mode', value)

    @property
    def write_mode(self) -> str:
        return str(self.get('write_mode', PlanWriteMode.MANAGED_REPLACE.value))

    @write_mode.setter
    def write_mode(self, value: str) -> None:
        self.update('write_mode', value)

    @property
    def allow_deep_pursuit(self) -> bool:
        return bool(self.get('allow_deep_pursuit', False))

    @allow_deep_pursuit.setter
    def allow_deep_pursuit(self, value: bool) -> None:
        enabled = bool(value)
        self.update('allow_deep_pursuit', enabled)
        self.update(
            'deep_pursuit_scope',
            DeepPursuitScope.ALL_AGENTS.value if enabled else DeepPursuitScope.DISABLED.value,
        )

    @property
    def deep_pursuit_scope(self) -> str:
        raw = self.get('deep_pursuit_scope', None)
        if raw is not None:
            val = str(raw)
            if val in (m.value for m in DeepPursuitScope):
                return val
        return (
            DeepPursuitScope.ALL_AGENTS.value
            if self.allow_deep_pursuit
            else DeepPursuitScope.DISABLED.value
        )

    @deep_pursuit_scope.setter
    def deep_pursuit_scope(self, value: str) -> None:
        valid = {m.value for m in DeepPursuitScope}
        resolved = value if value in valid else DeepPursuitScope.DISABLED.value
        self.update('deep_pursuit_scope', resolved)
        self.update('allow_deep_pursuit', resolved != DeepPursuitScope.DISABLED.value)

    @property
    def schedule_mode(self) -> str:
        raw = str(self.get('schedule_mode', PlanScheduleMode.AGGREGATE.value))
        return raw if raw in (m.value for m in PlanScheduleMode) else PlanScheduleMode.AGGREGATE.value

    @schedule_mode.setter
    def schedule_mode(self, value: str) -> None:
        valid = {m.value for m in PlanScheduleMode}
        resolved = value if value in valid else PlanScheduleMode.AGGREGATE.value
        self.update('schedule_mode', resolved)

    @property
    def common_resource_priority(self) -> str:
        raw = str(
            self.get('common_resource_priority', CommonResourcePriority.DENNY_GLOBAL_LAST.value)
        )
        return (
            raw
            if raw in (m.value for m in CommonResourcePriority)
            else CommonResourcePriority.DENNY_GLOBAL_LAST.value
        )

    @common_resource_priority.setter
    def common_resource_priority(self, value: str) -> None:
        valid = {m.value for m in CommonResourcePriority}
        resolved = value if value in valid else CommonResourcePriority.DENNY_GLOBAL_LAST.value
        self.update('common_resource_priority', resolved)

    @property
    def phase_order(self) -> str:
        raw = str(self.get('phase_order', PhaseOrder.AVATAR_SKILL_WEAPON.value))
        return raw if raw in (m.value for m in PhaseOrder) else PhaseOrder.AVATAR_SKILL_WEAPON.value

    @phase_order.setter
    def phase_order(self, value: str) -> None:
        valid = {m.value for m in PhaseOrder}
        self.update('phase_order', value if value in valid else PhaseOrder.AVATAR_SKILL_WEAPON.value)

    @property
    def phase_denny_priority(self) -> str:
        raw = str(self.get('phase_denny_priority', PhaseDennyPriority.FOLLOW_PHASE.value))
        return raw if raw in (m.value for m in PhaseDennyPriority) else PhaseDennyPriority.FOLLOW_PHASE.value

    @phase_denny_priority.setter
    def phase_denny_priority(self, value: str) -> None:
        valid = {m.value for m in PhaseDennyPriority}
        self.update(
            'phase_denny_priority',
            value if value in valid else PhaseDennyPriority.FOLLOW_PHASE.value,
        )

    @property
    def weekly_free_hunt_quota(self) -> int:
        return int(self.get('weekly_free_hunt_quota', 3))

    @weekly_free_hunt_quota.setter
    def weekly_free_hunt_quota(self, value: int) -> None:
        self.update('weekly_free_hunt_quota', max(0, int(value)))

    @property
    def include_denny(self) -> bool:
        return bool(self.get('include_denny', True))

    @include_denny.setter
    def include_denny(self, value: bool) -> None:
        self.update('include_denny', bool(value))

    @property
    def include_agent_exp(self) -> bool:
        return bool(self.get('include_agent_exp', True))

    @include_agent_exp.setter
    def include_agent_exp(self, value: bool) -> None:
        self.update('include_agent_exp', bool(value))

    @property
    def include_weapon_exp(self) -> bool:
        return bool(self.get('include_weapon_exp', True))

    @include_weapon_exp.setter
    def include_weapon_exp(self, value: bool) -> None:
        self.update('include_weapon_exp', bool(value))

    @property
    def daily_stamina(self) -> int:
        return int(self.get('daily_stamina', 240))

    @daily_stamina.setter
    def daily_stamina(self, value: int) -> None:
        self.update('daily_stamina', max(60, int(value)))

    @property
    def predefined_team_idx(self) -> int:
        return int(self.get('predefined_team_idx', -1))

    @predefined_team_idx.setter
    def predefined_team_idx(self, value: int) -> None:
        self.update('predefined_team_idx', int(value))

    @property
    def auto_battle_config(self) -> str:
        return str(self.get('auto_battle_config', '全配队通用'))

    @auto_battle_config.setter
    def auto_battle_config(self, value: str) -> None:
        self.update('auto_battle_config', str(value))

    @property
    def notorious_hunt_buff_num(self) -> int:
        return int(self.get('notorious_hunt_buff_num', 1))

    @notorious_hunt_buff_num.setter
    def notorious_hunt_buff_num(self, value: int) -> None:
        self.update('notorious_hunt_buff_num', max(1, min(3, int(value))))

    @property
    def auto_write_on_run(self) -> bool:
        return bool(self.get('auto_write_on_run', True))

    @auto_write_on_run.setter
    def auto_write_on_run(self, value: bool) -> None:
        self.update('auto_write_on_run', bool(value))

    @property
    def weapon_policy(self) -> str:
        return str(self.get('weapon_policy', WeaponPlanPolicy.SIGNATURE_ONLY.value))

    @weapon_policy.setter
    def weapon_policy(self, value: str) -> None:
        self.update('weapon_policy', str(value))

    @property
    def default_target_preset(self) -> str:
        raw = str(self.get('default_target_preset', DefaultTargetPreset.FIXED_11.value))
        return (
            raw
            if raw in (m.value for m in DefaultTargetPreset)
            else DefaultTargetPreset.FIXED_11.value
        )

    @default_target_preset.setter
    def default_target_preset(self, value: str) -> None:
        valid = {m.value for m in DefaultTargetPreset}
        resolved = value if value in valid else DefaultTargetPreset.FIXED_11.value
        self.update('default_target_preset', resolved)

    @property
    def card_split_strategy(self) -> str:
        raw = str(self.get('card_split_strategy', CardSplitStrategy.AUTO_DAILY.value))
        return (
            raw
            if raw in (m.value for m in CardSplitStrategy)
            else CardSplitStrategy.AUTO_DAILY.value
        )

    @card_split_strategy.setter
    def card_split_strategy(self, value: str) -> None:
        valid = {m.value for m in CardSplitStrategy}
        resolved = value if value in valid else CardSplitStrategy.AUTO_DAILY.value
        self.update('card_split_strategy', resolved)

    def to_planner_options(self) -> PlannerOptions:
        resolved_scope = (
            DeepPursuitScope(self.deep_pursuit_scope)
            if self.deep_pursuit_scope in (m.value for m in DeepPursuitScope)
            else (
                DeepPursuitScope.ALL_AGENTS
                if self.allow_deep_pursuit
                else DeepPursuitScope.DISABLED
            )
        )
        return PlannerOptions(
            synthesis_mode=(
                SynthesisMode(self.synthesis_mode)
                if self.synthesis_mode in (m.value for m in SynthesisMode)
                else SynthesisMode.CONSERVATIVE_UP
            ),
            drop_rate_mode=(
                DropRateMode(self.drop_rate_mode)
                if self.drop_rate_mode in (m.value for m in DropRateMode)
                else DropRateMode.EXPECTED
            ),
            allow_deep_pursuit=resolved_scope != DeepPursuitScope.DISABLED,
            weekly_free_hunt_quota=self.weekly_free_hunt_quota,
            include_denny=self.include_denny,
            include_agent_exp=self.include_agent_exp,
            include_weapon_exp=self.include_weapon_exp,
            daily_stamina=self.daily_stamina,
            weapon_policy=(
                WeaponPlanPolicy(self.weapon_policy)
                if self.weapon_policy in (m.value for m in WeaponPlanPolicy)
                else WeaponPlanPolicy.SIGNATURE_ONLY
            ),
            schedule_mode=(
                PlanScheduleMode(self.schedule_mode)
                if self.schedule_mode in (m.value for m in PlanScheduleMode)
                else PlanScheduleMode.AGGREGATE
            ),
            common_resource_priority=(
                CommonResourcePriority(self.common_resource_priority)
                if self.common_resource_priority in (m.value for m in CommonResourcePriority)
                else CommonResourcePriority.DENNY_GLOBAL_LAST
            ),
            deep_pursuit_scope=resolved_scope,
            card_split_strategy=(
                CardSplitStrategy(self.card_split_strategy)
                if self.card_split_strategy in (m.value for m in CardSplitStrategy)
                else CardSplitStrategy.AUTO_DAILY
            ),
            phase_order=(
                PhaseOrder(self.phase_order)
                if self.phase_order in (m.value for m in PhaseOrder)
                else PhaseOrder.AVATAR_SKILL_WEAPON
            ),
            phase_denny_priority=(
                PhaseDennyPriority(self.phase_denny_priority)
                if self.phase_denny_priority in (m.value for m in PhaseDennyPriority)
                else PhaseDennyPriority.FOLLOW_PHASE
            ),
        )
