"""养成材料规划插件工厂类（OneDragon 插件自动发现入口）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from one_dragon.base.operation.application.application_config import ApplicationConfig
from one_dragon.base.operation.application.application_factory import ApplicationFactory

from . import const
from .app import CultivatePlannerApp
from .config import CultivatePlannerConfig

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class CultivatePlannerFactory(ApplicationFactory):

    def __init__(self, ctx: ZContext):
        ApplicationFactory.__init__(self, const)
        self.ctx: ZContext = ctx

    def create_application(self, instance_idx: int, group_id: str) -> CultivatePlannerApp:
        return CultivatePlannerApp(self.ctx, instance_idx=instance_idx, group_id=group_id)

    def create_config(self, instance_idx: int, group_id: str) -> ApplicationConfig:
        return CultivatePlannerConfig(instance_idx=instance_idx, group_id=group_id)
