"""刷闪 / 刷怪业务插件（薄适配层：无痛接管现有 farm_route_runner 并受内核清理栈保护）。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.runtime import BasePlugin, Context, PluginMeta


class FarmShinyPlugin(BasePlugin):
    meta = PluginMeta(
        name="farm_shiny",
        version="0.1.0",
        description="电子围栏环线刷怪与遇闪多帧确认停机插件",
        inject=("capture", "input", "localization", "navigation", "perception"),
        config_schema={
            "shiny_confirm_frames": {"type": "int", "default": 3, "min": 1, "max": 10},
            "shiny_confirm_span_s": {"type": "float", "default": 0.80, "min": 0.1, "max": 3.0},
            "fence_edge_guard_ratio": {"type": "float", "default": 0.78, "min": 0.5, "max": 0.95},
        },
    )

    def setup(self, ctx: Context) -> None:
        inp = ctx.get("input")
        # 无论正常退出还是异常中断，卸载插件时自动释放所有残留按键
        ctx.effect(inp.release_all)

    def run(self, ctx: Context, *, runner_kwargs: dict[str, Any] | None = None) -> Any:
        from src.tasks.farm_route_runner import run_farm_route

        if not runner_kwargs:
            raise ValueError("FarmShinyPlugin.run() requires runner_kwargs to invoke run_farm_route")
        return run_farm_route(**runner_kwargs)
