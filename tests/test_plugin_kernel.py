"""APAP 插件微内核、五大标准服务契约与生命周期冒烟测试（兼容 unittest 与 pytest）。"""
from __future__ import annotations

import unittest

from src.plugin_kernel import (
    BasePlugin,
    CaptureService,
    Context,
    DependencyError,
    InputService,
    LifecycleState,
    LocalizationService,
    NavigationService,
    PerceptionService,
    PluginMeta,
    create_apap_context,
)
from src.plugins._template.plugin import SampleTaskPlugin
from src.plugins.farm_shiny.plugin import FarmShinyPlugin
from src.plugins.patrol_scan.plugin import PatrolScanPlugin


class TestPluginKernel(unittest.TestCase):
    def test_five_standard_services_satisfy_protocols(self):
        ctx = create_apap_context()
        self.assertIsInstance(ctx.get("capture"), CaptureService)
        self.assertIsInstance(ctx.get("input"), InputService)
        self.assertIsInstance(ctx.get("localization"), LocalizationService)
        self.assertIsInstance(ctx.get("navigation"), NavigationService)
        self.assertIsInstance(ctx.get("perception"), PerceptionService)
        self.assertFalse(ctx.get("navigation").has_navmesh("100"))

    def test_inject_blocks_missing_dependency(self):
        ctx = Context(name="empty")

        class NeedsLoc(BasePlugin):
            meta = PluginMeta(name="needs_loc", inject=("localization",))

            def run(self, ctx):
                return True

        with self.assertRaises(DependencyError):
            ctx.use(NeedsLoc())

    def test_effect_lifo_cleanup_and_event_unsubscribe(self):
        ctx = create_apap_context()
        order: list[str] = []
        events_seen: list[str] = []

        class DemoPlugin(BasePlugin):
            meta = PluginMeta(name="demo", inject=("input",))

            def setup(self, c: Context) -> None:
                c.effect(lambda: order.append("first"))
                c.effect(lambda: order.append("second"))
                c.on("ping", lambda msg: events_seen.append(msg))

            def run(self, c: Context):
                c.emit("ping", "hello")
                return "ok"

        handle = ctx.use(DemoPlugin())
        self.assertEqual(handle.state, LifecycleState.READY)
        self.assertEqual(handle.start(), "ok")
        self.assertEqual(events_seen, ["hello"])

        errs = ctx.unload("demo")
        self.assertEqual(errs, [])
        self.assertEqual(handle.state, LifecycleState.DISPOSED)
        self.assertEqual(order, ["second", "first"])

        ctx.emit("ping", "after_unload")
        self.assertEqual(events_seen, ["hello"])

    def test_builtin_plugins_mount_and_dispose_cleanly(self):
        ctx = create_apap_context()
        h1 = ctx.use(FarmShinyPlugin())
        h2 = ctx.use(PatrolScanPlugin())
        h3 = ctx.use(SampleTaskPlugin())
        self.assertEqual(set(ctx.list_plugins()), {"farm_shiny", "patrol_scan", "sample_task"})
        self.assertEqual(h2.start()["status"], "ready")
        self.assertFalse(h3.start()["ok"])
        self.assertEqual(ctx.dispose_all(), [])
        self.assertEqual(h1.state, LifecycleState.DISPOSED)


if __name__ == "__main__":
    unittest.main()
