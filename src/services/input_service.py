"""键鼠执行服务适配器：统一走键位映射配置与可逆按键租约。"""
from __future__ import annotations

from typing import Any, Callable


class DefaultInputService:
    def __init__(self, *, task: Any = None) -> None:
        self._task = task
        self._held_keys: set[str] = set()

    def resolve_key(self, action_name: str, default_key: str) -> str:
        try:
            from src.interaction.key_config import resolve_game_key
            cfg = getattr(self._task, "config", None) if self._task is not None else None
            return str(resolve_game_key(cfg, action_name, default_key))
        except Exception:
            return default_key

    def tap_key(self, key: str, hold_s: float = 0.06) -> bool:
        if self._task is None:
            return False
        send_fn = getattr(self._task, "send_key", None)
        if callable(send_fn):
            send_fn(key, down_time=hold_s)
            return True
        return False

    def hold_key_scoped(self, key: str, lease_s: float = 1.2) -> Callable[[], None]:
        """返回一个可登记进 ctx.effect() 的松键回调，确保异常或停机时绝不卡键。"""
        self._held_keys.add(key)
        down_fn = getattr(self._task, "send_key_down", None) if self._task is not None else None
        if callable(down_fn):
            down_fn(key)

        def _release() -> None:
            if key not in self._held_keys:
                return
            self._held_keys.discard(key)
            up_fn = getattr(self._task, "send_key_up", None) if self._task is not None else None
            if callable(up_fn):
                up_fn(key)

        return _release

    def click_mmb(self) -> bool:
        if self._task is None:
            return False
        fn = getattr(self._task, "middle_click", None)
        if callable(fn):
            fn()
            return True
        return False

    def click_lmb(self, hold_s: float = 0.0) -> bool:
        if self._task is None:
            return False
        fn = getattr(self._task, "click", None)
        if callable(fn):
            fn()
            return True
        return False

    def release_all(self) -> None:
        for k in list(self._held_keys):
            self._held_keys.discard(k)
            up_fn = getattr(self._task, "send_key_up", None) if self._task is not None else None
            if callable(up_fn):
                try:
                    up_fn(k)
                except Exception:
                    pass
