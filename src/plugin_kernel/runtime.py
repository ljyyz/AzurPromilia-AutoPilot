"""APAP 轻量插件微内核（借鉴 Cordis 思想，纯 Python 同进程零延迟实现）。

核心原语：
1. Context: 统一服务容器与事件总线（同进程直调，无跨进程开销）。
2. Inject: 插件显式声明所需底座服务，缺失即拒绝加载，杜绝私自拷贝底层实现。
3. Effect: 可逆副作用清理栈（LIFO 逆序释放按键、回调、状态锚点，异常同样 guaranteed 清理）。
4. Lifecycle: 统一插件生命周期状态机（INIT -> READY -> RUNNING -> STOPPING -> DISPOSED）。
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable

logger = logging.getLogger(__name__)


class LifecycleState(str, Enum):
    INIT = "INIT"
    READY = "READY"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    DISPOSED = "DISPOSED"


class DependencyError(RuntimeError):
    """插件声明的底座服务缺失时抛出。"""


@dataclass(frozen=True)
class PluginMeta:
    name: str
    version: str = "0.1.0"
    description: str = ""
    inject: tuple[str, ...] = ()
    config_schema: dict[str, Any] = field(default_factory=dict)


class EffectScope:
    """可逆副作用栈：所有注册的清理函数在 dispose 时按 LIFO 逆序执行。"""

    def __init__(self, owner: str) -> None:
        self.owner = owner
        self._lock = threading.RLock()
        self._disposers: list[Callable[[], Any]] = []
        self._disposed = False

    @property
    def disposed(self) -> bool:
        return self._disposed

    def add(self, disposer: Callable[[], Any]) -> Callable[[], None]:
        with self._lock:
            if self._disposed:
                try:
                    disposer()
                except Exception:
                    logger.exception("Effect disposer failed on already-disposed scope %s", self.owner)
                return lambda: None
            self._disposers.append(disposer)

        def _revoke() -> None:
            with self._lock:
                try:
                    self._disposers.remove(disposer)
                except ValueError:
                    return
            disposer()

        return _revoke

    def dispose(self) -> list[Exception]:
        with self._lock:
            if self._disposed:
                return []
            self._disposed = True
            items = list(reversed(self._disposers))
            self._disposers.clear()

        errors: list[Exception] = []
        for fn in items:
            try:
                fn()
            except Exception as exc:
                logger.exception("Effect cleanup error in scope %s", self.owner)
                errors.append(exc)
        return errors


class PluginHandle:
    """单个已挂载插件的运行时句柄与生命周期状态机。"""

    def __init__(self, plugin: "BasePlugin", ctx: "Context") -> None:
        self.plugin = plugin
        self.ctx = ctx
        self.state = LifecycleState.INIT

    @property
    def name(self) -> str:
        return self.plugin.meta.name

    def start(self, *args: Any, **kwargs: Any) -> Any:
        if self.state not in (LifecycleState.READY, LifecycleState.INIT):
            raise RuntimeError(f"Plugin {self.name} cannot start from state {self.state}")
        self.state = LifecycleState.RUNNING
        self.ctx.emit("plugin/running", self.name)
        try:
            return self.plugin.run(self.ctx, *args, **kwargs)
        finally:
            if self.state == LifecycleState.RUNNING:
                self.state = LifecycleState.READY

    def dispose(self) -> list[Exception]:
        if self.state == LifecycleState.DISPOSED:
            return []
        self.state = LifecycleState.STOPPING
        errors: list[Exception] = []
        try:
            self.plugin.teardown(self.ctx)
        except Exception as exc:
            logger.exception("Plugin teardown error: %s", self.name)
            errors.append(exc)
        errors.extend(self.ctx.scope.dispose())
        self.state = LifecycleState.DISPOSED
        self.ctx.emit("plugin/disposed", self.name)
        return errors


class BasePlugin:
    """所有 APAP 业务插件的标准基类。"""

    meta: PluginMeta = PluginMeta(name="unnamed")

    def setup(self, ctx: "Context") -> None:
        """注册事件、校验配置、预热资源（禁止阻塞主线程）。"""

    def run(self, ctx: "Context", *args: Any, **kwargs: Any) -> Any:
        """执行插件主任务。"""
        raise NotImplementedError(f"Plugin {self.meta.name} must implement run()")

    def teardown(self, ctx: "Context") -> None:
        """可选的显式停机收尾；按键/事件等副作用优先用 ctx.effect 自动释放。"""


class Context:
    """统一上下文容器（支持子作用域隔离与可逆副作用追踪）。"""

    def __init__(
        self,
        *,
        name: str = "root",
        parent: "Context | None" = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self._parent = parent
        self._root = parent._root if parent is not None else self
        self._services: dict[str, Any] = self._root._services if parent is not None else {}
        self._events: dict[str, list[Callable[..., Any]]] = self._root._events if parent is not None else {}
        self._plugins: dict[str, PluginHandle] = self._root._plugins if parent is not None else {}
        self._lock = self._root._lock if parent is not None else threading.RLock()
        self.config: dict[str, Any] = dict(config or {})
        self.scope = EffectScope(owner=name)

    def provide(self, service_name: str, service_obj: Any, *, replace: bool = False) -> None:
        with self._lock:
            if (not replace) and service_name in self._services:
                raise ValueError(f"Service already registered: {service_name}")
            self._services[service_name] = service_obj
        self.emit("service/provided", service_name)

    def has(self, service_name: str) -> bool:
        with self._lock:
            return service_name in self._services

    def get(self, service_name: str) -> Any:
        with self._lock:
            if service_name not in self._services:
                raise DependencyError(f"Required service not registered: {service_name}")
            return self._services[service_name]

    def list_services(self) -> list[str]:
        with self._lock:
            return sorted(self._services.keys())

    def effect(self, disposer: Callable[[], Any]) -> Callable[[], None]:
        """登记可逆副作用清理函数；插件卸载或异常退出时按 LIFO 自动逆序执行。"""
        return self.scope.add(disposer)

    def on(self, event_name: str, handler: Callable[..., Any]) -> Callable[[], None]:
        """订阅事件并自动挂载到当前作用域清理栈，卸载时自动解绑。"""
        with self._lock:
            listeners = self._events.setdefault(event_name, [])
            listeners.append(handler)

        def _unsubscribe() -> None:
            with self._lock:
                lst = self._events.get(event_name)
                if lst is not None:
                    try:
                        lst.remove(handler)
                    except ValueError:
                        pass

        return self.effect(_unsubscribe)

    def emit(self, event_name: str, *args: Any, **kwargs: Any) -> None:
        with self._lock:
            listeners = list(self._events.get(event_name, ()))
        for fn in listeners:
            try:
                fn(*args, **kwargs)
            except Exception:
                logger.exception("Event listener failed for %s", event_name)

    def fork(self, name: str, *, config: dict[str, Any] | None = None) -> "Context":
        merged = dict(self.config)
        if config:
            merged.update(config)
        return Context(name=name, parent=self, config=merged)

    def use(self, plugin: BasePlugin, *, config: dict[str, Any] | None = None) -> PluginHandle:
        """校验 Inject 依赖、挂载插件并执行 setup()；失败时自动回滚副作用。"""
        meta = plugin.meta
        missing = [dep for dep in meta.inject if not self.has(dep)]
        if missing:
            raise DependencyError(
                f"Plugin '{meta.name}' missing required services: {', '.join(missing)}"
            )
        with self._lock:
            if meta.name in self._plugins:
                raise ValueError(f"Plugin already mounted: {meta.name}")
        child_ctx = self.fork(f"plugin:{meta.name}", config=config)
        handle = PluginHandle(plugin, child_ctx)
        try:
            plugin.setup(child_ctx)
            handle.state = LifecycleState.READY
        except Exception:
            child_ctx.scope.dispose()
            handle.state = LifecycleState.DISPOSED
            raise
        with self._lock:
            self._plugins[meta.name] = handle
        self.emit("plugin/mounted", meta.name)
        return handle

    def get_plugin(self, name: str) -> PluginHandle:
        with self._lock:
            if name not in self._plugins:
                raise KeyError(f"Plugin not mounted: {name}")
            return self._plugins[name]

    def list_plugins(self) -> list[str]:
        with self._lock:
            return sorted(self._plugins.keys())

    def unload(self, name: str) -> list[Exception]:
        with self._lock:
            handle = self._plugins.pop(name, None)
        if handle is None:
            return []
        return handle.dispose()

    def dispose_all(self) -> list[Exception]:
        errors: list[Exception] = []
        for pname in list(reversed(self.list_plugins())):
            errors.extend(self.unload(pname))
        errors.extend(self.scope.dispose())
        return errors
