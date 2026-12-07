"""【新插件开发模板】复制本目录并重命名即可开始编写独立业务插件。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.runtime import BasePlugin, Context, PluginMeta


class SampleTaskPlugin(BasePlugin):
    meta = PluginMeta(
        name="sample_task",
        version="0.1.0",
        description="新功能插件示例：声明依赖 -> 登记清理栈 -> 只调底座接口",
        inject=("capture", "input", "perception"),
        config_schema={
            "enabled": {"type": "bool", "default": True},
        },
    )

    def setup(self, ctx: Context) -> None:
        inp = ctx.get("input")
        # 1. 所有可能产生残留副作用的操作（长按键、回调、临时状态）都用 ctx.effect 登记
        ctx.effect(inp.release_all)
        # 2. 事件监听自动随插件卸载解绑，不会泄漏
        ctx.on("app/pause", lambda: inp.release_all())

    def run(self, ctx: Context, **kwargs: Any) -> dict[str, Any]:
        cap = ctx.get("capture")
        perc = ctx.get("perception")
        snap = cap.grab_world()
        if snap is None:
            return {"ok": False, "reason": "no_frame"}
        combat = perc.detect_combat(snap)
        return {"ok": True, "locked": combat.locked, "in_combat": combat.in_combat}
