"""大世界奇波蛋 / 特殊奇波巡航扫描插件（标准插件壳）。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.runtime import BasePlugin, Context, PluginMeta


class PatrolScanPlugin(BasePlugin):
    meta = PluginMeta(
        name="patrol_scan",
        version="0.1.0",
        description="大世界飞行巡航与奇波蛋/特殊奇波双通道探测插件",
        inject=("capture", "input", "localization", "navigation", "perception"),
    )

    def setup(self, ctx: Context) -> None:
        inp = ctx.get("input")
        ctx.effect(inp.release_all)

    def run(self, ctx: Context, *, runner: Any = None) -> Any:
        if callable(runner):
            return runner()
        return {"status": "ready", "plugin": self.meta.name}
