"""导航与电子围栏服务适配器（支持无网格数据时的优雅降级）。"""
from __future__ import annotations

import math
import os

from src.plugin_kernel.contracts import NavResult, PoseEstimate


class DefaultNavigationService:
    def __init__(self, *, units_per_meter: float = 3.2768, navmesh_dir: str | None = None) -> None:
        self.units_per_meter = max(0.1, float(units_per_meter))
        self.navmesh_dir = navmesh_dir

    def has_navmesh(self, map_id: str) -> bool:
        """检查可选地形网格包是否存在；缺失时上层自动降级为 2D/基础导航，不报错。"""
        if not self.navmesh_dir:
            return False
        cand = os.path.join(self.navmesh_dir, f"nav_{map_id}.apnav")
        return os.path.isfile(cand)

    def is_outside_fence(self, pose: PoseEstimate, center: tuple[float, float], radius_m: float) -> bool:
        dist_m = math.hypot(pose.x - center[0], pose.y - center[1]) / self.units_per_meter
        return dist_m > float(radius_m)

    def walk_to(self, tx: float, ty: float, *, arrive_m: float = 6.5, timeout_s: float = 28.0) -> NavResult:
        return NavResult(status="aborted", detail="Wire concrete walker implementation via NavigationService")
