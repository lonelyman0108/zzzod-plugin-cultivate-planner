"""养成材料规划插件设置提供者（被 AppSettingManager 自动扫描注册）。"""

from __future__ import annotations

from one_dragon_qt.services.app_setting.app_setting_provider import (
    AppSettingProvider,
    SettingType,
)

from .const import APP_ID


class CultivatePlannerAppSetting(AppSettingProvider):
    app_id = APP_ID
    setting_type = SettingType.INTERFACE

    @staticmethod
    def get_setting_cls() -> type:
        from .ui.planner_interface import CultivatePlannerInterface

        return CultivatePlannerInterface
