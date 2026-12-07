"""APAP 五大标准底座服务接口契约（Frozen Service Contracts）。

原则：
- 上层业务插件只能通过以下 5 个标准接口调用底座能力，禁止自行重写或私自拷贝底层逻辑。
- 未来任何单点模块（如 3D 寻路或高频特征匹配）若需下沉为 C++ / Rust 原生扩展，
  只需在对应服务接口背后替换实现，所有上层插件无需改动。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable


@dataclass(frozen=True)
class FrameSnapshot:
    image: Any
    timestamp: float
    width: int = 0
    height: int = 0
    is_world_screen: bool = True


@dataclass(frozen=True)
class PoseEstimate:
    x: float
    y: float
    z: float = 0.0
    heading_deg: float = 0.0
    sigma: float = 999.0
    ok: bool = False
    backend: str = "unknown"


@dataclass(frozen=True)
class LockonState:
    locked: bool = False
    in_combat: bool = False
    hp_total_width: int = 0
    star_count: int = 0
    star_center: tuple[float, float] | None = None
    red_ring_danger: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ShinyDetection:
    level: str | None = None  # "confirmed" | "suspected" | None
    detail: str = ""
    confidence: float = 0.0


@dataclass(frozen=True)
class NavResult:
    status: str  # "arrived" | "out_of_fence" | "shiny_stop" | "timeout" | "aborted"
    detail: str = ""


@runtime_checkable
class CaptureService(Protocol):
    """1. 抓帧与画面守卫服务。"""

    def grab_world(self) -> FrameSnapshot | None: ...
    def is_game_foreground(self) -> bool: ...


@runtime_checkable
class InputService(Protocol):
    """2. 键鼠执行与物理不变量服务（强制遵守飞行 W 自动前进与键位配置映射）。"""

    def resolve_key(self, action_name: str, default_key: str) -> str: ...
    def tap_key(self, key: str, hold_s: float = 0.06) -> bool: ...
    def hold_key_scoped(self, key: str, lease_s: float = 1.2) -> Callable[[], None]: ...
    def click_mmb(self) -> bool: ...
    def click_lmb(self, hold_s: float = 0.0) -> bool: ...
    def release_all(self) -> None: ...


@runtime_checkable
class LocalizationService(Protocol):
    """3. 视觉定位与姿态估计服务（屏蔽 SIFT / 相位相关 / 混合回退后端差异）。"""

    def estimate(self, frame: FrameSnapshot) -> PoseEstimate: ...
    def backend_name(self) -> str: ...


@runtime_checkable
class NavigationService(Protocol):
    """4. 飞行、陆行与电子围栏寻路服务（网格数据可选，无网格时优雅降级）。"""

    def has_navmesh(self, map_id: str) -> bool: ...
    def is_outside_fence(self, pose: PoseEstimate, center: tuple[float, float], radius_m: float) -> bool: ...
    def walk_to(self, tx: float, ty: float, *, arrive_m: float = 6.5, timeout_s: float = 28.0) -> NavResult: ...


@runtime_checkable
class PerceptionService(Protocol):
    """5. 通用视觉感知原语（锁星、血条、红圈闪避、多帧遇闪确认）。"""

    def detect_combat(self, frame: FrameSnapshot, *, target_name: str = "") -> LockonState: ...
    def probe_shiny(self, frame: FrameSnapshot) -> ShinyDetection: ...
