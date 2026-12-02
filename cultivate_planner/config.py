"""养成材料规划插件应用级配置（落盘至 `config/<02d>/<group_id>/cultivate_planner.yml`）。"""

from __future__ import annotations

from one_dragon.base.operation.application.application_config import ApplicationConfig

from . import const
from .core.models import (
    DropRateMode,
    PlannerOptions,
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
        self.update('allow_deep_pursuit', bool(value))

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

    def to_planner_options(self) -> PlannerOptions:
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
            allow_deep_pursuit=self.allow_deep_pursuit,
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
        )
