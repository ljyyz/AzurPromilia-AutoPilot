"""视觉定位服务适配器：对上层屏蔽 SIFT / 相位相关 / 混合回退后端细节。"""
from __future__ import annotations

from typing import Any

from src.plugin_kernel.contracts import FrameSnapshot, PoseEstimate


class DefaultLocalizationService:
    def __init__(self, *, localizer: Any = None, name: str = "auto") -> None:
        self._localizer = localizer
        self._name = name

    def backend_name(self) -> str:
        return self._name

    def estimate(self, frame: FrameSnapshot) -> PoseEstimate:
        if self._localizer is None or frame.image is None:
            return PoseEstimate(x=0.0, y=0.0, ok=False, backend=self._name)
        fn = getattr(self._localizer, "localize", None) or getattr(self._localizer, "estimate", None)
        if not callable(fn):
            return PoseEstimate(x=0.0, y=0.0, ok=False, backend=self._name)
        res = fn(frame.image)
        if res is None:
            return PoseEstimate(x=0.0, y=0.0, ok=False, backend=self._name)
        x = float(getattr(res, "x", 0.0))
        y = float(getattr(res, "y", 0.0))
        z = float(getattr(res, "z", 0.0))
        hdg = float(getattr(res, "heading_deg", 0.0) or 0.0)
        sigma = float(getattr(res, "sigma", 0.0) or 0.0)
        ok = bool(getattr(res, "ok", True))
        return PoseEstimate(x=x, y=y, z=z, heading_deg=hdg, sigma=sigma, ok=ok, backend=self._name)
