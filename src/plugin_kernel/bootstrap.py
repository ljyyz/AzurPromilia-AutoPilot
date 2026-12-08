"""底座启动装配器：将 5 大标准服务挂载进根 Context。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.runtime import Context
from src.services.capture_service import DefaultCaptureService
from src.services.input_service import DefaultInputService
from src.services.localization_service import DefaultLocalizationService
from src.services.navigation_service import DefaultNavigationService
from src.services.perception_service import DefaultPerceptionService


def create_apap_context(
    *,
    task: Any = None,
    localizer: Any = None,
    cnn_detector: Any = None,
    units_per_meter: float = 3.2768,
    config: dict[str, Any] | None = None,
) -> Context:
    """构建标准 APAP 根上下文，一次性注册五大底座服务。"""
    ctx = Context(name="apap-root", config=config)
    ctx.provide("capture", DefaultCaptureService(task=task))
    ctx.provide("input", DefaultInputService(task=task))
    ctx.provide("localization", DefaultLocalizationService(localizer=localizer))
    ctx.provide("navigation", DefaultNavigationService(units_per_meter=units_per_meter))
    ctx.provide("perception", DefaultPerceptionService(cnn_detector=cnn_detector))
    return ctx
