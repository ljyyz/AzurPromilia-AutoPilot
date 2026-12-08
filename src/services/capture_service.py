"""抓帧与画面守卫服务适配器。"""
from __future__ import annotations

import time
from typing import Any

from src.plugin_kernel.contracts import FrameSnapshot


class DefaultCaptureService:
    def __init__(self, *, task: Any = None) -> None:
        self._task = task

    def is_game_foreground(self) -> bool:
        if self._task is None:
            return False
        fn = getattr(self._task, "is_game_foreground", None)
        if callable(fn):
            try:
                return bool(fn())
            except Exception:
                return False
        return True

    def grab_world(self) -> FrameSnapshot | None:
        if self._task is None:
            return None
        frame = None
        if hasattr(self._task, "next_frame"):
            frame = self._task.next_frame()
        if frame is None:
            return None
        h, w = frame.shape[:2] if hasattr(frame, "shape") else (0, 0)
        return FrameSnapshot(image=frame, timestamp=time.perf_counter(), width=w, height=h, is_world_screen=True)
