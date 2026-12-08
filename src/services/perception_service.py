"""通用视觉感知服务适配器：复用现有锁星/血条/遇闪探测实现。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.contracts import FrameSnapshot, LockonState, ShinyDetection


class DefaultPerceptionService:
    def __init__(self, *, cnn_detector: Any = None) -> None:
        self._cnn_detector = cnn_detector

    def detect_combat(self, frame: FrameSnapshot, *, target_name: str = "") -> LockonState:
        if frame.image is None:
            return LockonState()
        try:
            from src.tasks.farm_route_runner import _detect_combat_target
            raw = _detect_combat_target(frame.image, target_name=target_name, ocr=None)
        except Exception:
            return LockonState()
        if not raw:
            return LockonState()
        return LockonState(
            locked=bool(raw.get("locked", False)),
            in_combat=bool(raw.get("in_combat", False)),
            hp_total_width=int(raw.get("hp_total_width", 0) or 0),
            star_count=int(raw.get("star_count", 0) or 0),
            star_center=raw.get("star_center"),
            raw=dict(raw),
        )

    def probe_shiny(self, frame: FrameSnapshot) -> ShinyDetection:
        if frame.image is None or self._cnn_detector is None:
            return ShinyDetection()
        try:
            from src.tasks.farm_route_runner import _probe_shiny
            lvl, detail = _probe_shiny(frame.image, self._cnn_detector)
            return ShinyDetection(level=lvl, detail=detail)
        except Exception:
            return ShinyDetection()
