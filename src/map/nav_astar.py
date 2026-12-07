"""基于原始导航网格与静态碰撞体的 A* 地面寻路与低空避障航线规划（实验性）。"""
from __future__ import annotations

import heapq
import math
from pathlib import Path

import cv2
import numpy as np

from src.map.terrain import _MAP_SCENE_IDS, _find_nav_dir, _load_transform, load_apnav_pack

# 与前端 elevation-utils.ts 一致的实机标定升降参数
TAKEOFF_BASE_AGL = 4.03
SMOOTH_ASCEND_MPS = 6.21
SMOOTH_ASCEND_DEADBAND_S = 0.28
SMOOTH_DESCEND_MPS = 6.06
SMOOTH_DESCEND_DEADBAND_S = 0.19

_NAV_CACHE: dict[str, 'NavAStarGraph | None'] = {}


def vertical_seconds_smooth(delta_m: float) -> float:
    if abs(delta_m) < 0.8:
        return 0.0
    if delta_m > 0:
        return round(delta_m / SMOOTH_ASCEND_MPS + SMOOTH_ASCEND_DEADBAND_S, 2)
    return round(-(abs(delta_m) / SMOOTH_DESCEND_MPS + SMOOTH_DESCEND_DEADBAND_S), 2)


class NavAStarGraph:
    """2m 精度导航网格（地面/道路/水域 + 墙距惩罚）与全量碰撞体顶高图。"""

    def __init__(self, root: Path, map_id: str, sid: int):
        self.map_id = map_id
        self.sid = sid
        self.cell = 2.0
        self.xmin = -1100.0
        self.zmin = -1100.0
        self.gw = 1100  # 2200m / 2m

        tf = _load_transform(root, map_id)
        self.scale = float(tf.get('scale', 1.0) or 1.0)
        self.ox = float(tf.get('ox', 0.0))
        self.oz = float(tf.get('oz', 0.0))

        pack = load_apnav_pack(root, sid)
        if pack is not None:
            self.cell = float(pack['cell'])
            self.xmin = float(pack['xmin'])
            self.zmin = float(pack['zmin'])
            self.gw = int(pack['gw'])
            self.tag_grid = pack['tag_grid']
            self.ground_h = pack['ground_h']
            self.passable = (self.tag_grid == 0) | (self.tag_grid == 4)
            self.wall_dist = cv2.distanceTransform(self.passable.astype(np.uint8), cv2.DIST_L2, 3)
            self.obs_h = pack['obs_h']
            return

        nav_dir = _find_nav_dir(root, f'nav_mesh_{sid}.npz')
        if nav_dir is None:
            raise FileNotFoundError(f'nav_mesh_{sid}.npz not found')

        nm = np.load(nav_dir / f'nav_mesh_{sid}.npz')
        verts = nm['vertices'].astype(np.float32)
        tris = nm['triangles'].astype(np.int32)
        tags = nm['tags'].astype(np.int32)

        # 1) 光栅化导航网格：255=不可走, 1=水域, 0=普通地面, 4=道路
        tag_grid = np.full((self.gw, self.gw), 255, dtype=np.uint8)
        tri_v = verts[tris]
        tri_px = np.empty((len(tris), 3, 2), dtype=np.int32)
        tri_px[:, :, 0] = np.clip(np.round((tri_v[:, :, 0] - self.xmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        tri_px[:, :, 1] = np.clip(np.round((tri_v[:, :, 2] - self.zmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        for tg in (1, 0, 4):
            idxs = np.where(tags == tg)[0]
            if len(idxs):
                cv2.fillPoly(tag_grid, [tri_px[i] for i in idxs], int(tg))
        self.tag_grid = tag_grid

        # 2) 2m 真实地面高度图
        g_h = np.full((self.gw, self.gw), -1e9, dtype=np.float32)
        vgx = np.clip(np.round((verts[:, 0] - self.xmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        vgz = np.clip(np.round((verts[:, 2] - self.zmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        np.maximum.at(g_h, (vgz, vgx), verts[:, 1])
        tri_c = tri_v.mean(axis=1)
        cgx = np.clip(np.round((tri_c[:, 0] - self.xmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        cgz = np.clip(np.round((tri_c[:, 2] - self.zmin) / self.cell).astype(np.int32), 0, self.gw - 1)
        np.maximum.at(g_h, (cgz, cgx), tri_c[:, 1])
        k3 = np.ones((3, 3), np.uint8)
        for _ in range(4):
            miss = (g_h < -1e8) & (tag_grid != 255)
            if not miss.any():
                break
            dil = cv2.dilate(g_h, k3)
            g_h[miss] = dil[miss]
        self.ground_h = g_h

        # 3) 可通行掩码 + 距墙/水域距离变换（让路径尽量走道路与桥中心，不贴墙蹭边）
        self.passable = (tag_grid == 0) | (tag_grid == 4)
        self.wall_dist = cv2.distanceTransform(self.passable.astype(np.uint8), cv2.DIST_L2, 3)

        # 4) 全量静态碰撞体顶高图（用于低空飞行翻越建筑/桥/山洞顶/树木）
        obs_h = np.full((self.gw, self.gw), -1e9, dtype=np.float32)
        col_path = nav_dir / f'colliders_{sid}.npz'
        if col_path.is_file():
            co = np.load(col_path)
            kind = co['kind']
            mat = co['matrix'].astype(np.float32)
            center = co['center'].astype(np.float32)
            size = co['size'].astype(np.float32)
            radius = co['radius'].astype(np.float32)
            height = co['height'].astype(np.float32)
            direction = co['direction']
            mi = co['mesh']
            mvs = co['mesh_vertex_starts']
            mv = co['mesh_vertices'].astype(np.float32)
            nm_cnt = len(mvs) - 1
            mmin = np.zeros((nm_cnt, 3), dtype=np.float32)
            mmax = np.zeros((nm_cnt, 3), dtype=np.float32)
            for m in range(nm_cnt):
                s0, s1 = int(mvs[m]), int(mvs[m + 1])
                if s1 > s0:
                    pts = mv[s0:s1]
                    mmin[m] = pts.min(axis=0)
                    mmax[m] = pts.max(axis=0)
            n = len(kind)
            lmin = np.zeros((n, 3), dtype=np.float32)
            lmax = np.zeros((n, 3), dtype=np.float32)
            mb, mm, mc = (kind == 0), (kind == 2), (kind == 3)
            if mb.any():
                lmin[mb] = center[mb] - 0.5 * np.abs(size[mb])
                lmax[mb] = center[mb] + 0.5 * np.abs(size[mb])
            if mc.any():
                r = radius[mc]
                h = np.maximum(height[mc], 2.0 * r)
                half = np.stack([r, 0.5 * h, r], axis=1)
                d = direction[mc]
                if (d == 0).any():
                    half[d == 0] = np.stack([0.5 * h[d == 0], r[d == 0], r[d == 0]], axis=1)
                if (d == 2).any():
                    half[d == 2] = np.stack([r[d == 2], r[d == 2], 0.5 * h[d == 2]], axis=1)
                lmin[mc] = center[mc] - half
                lmax[mc] = center[mc] + half
            if mm.any():
                m_i = mi[mm]
                vm = (m_i >= 0) & (m_i < nm_cnt)
                idx_m = np.where(mm)[0][vm]
                lmin[idx_m] = mmin[m_i[vm]]
                lmax[idx_m] = mmax[m_i[vm]]
            wc = np.einsum('nij,nj->ni', mat[:, :, :3], 0.5 * (lmin + lmax)) + mat[:, :, 3]
            wh = np.einsum('nij,nj->ni', np.abs(mat[:, :, :3]), 0.5 * (lmax - lmin))
            amin = wc - wh
            amax = wc + wh
            dims = amax - amin
            horiz = np.maximum(dims[:, 0], dims[:, 2])
            keep = (dims[:, 1] >= 1.5) & (horiz <= 120.0) & (dims[:, 1] <= 55.0)
            for i in np.where(keep)[0]:
                x0 = max(0, int((amin[i, 0] - self.xmin) / self.cell))
                x1 = min(self.gw - 1, int((amax[i, 0] - self.xmin) / self.cell))
                z0 = max(0, int((amin[i, 2] - self.zmin) / self.cell))
                z1 = min(self.gw - 1, int((amax[i, 2] - self.zmin) / self.cell))
                g_sub = self.ground_h[z0:z1 + 1, x0:x1 + 1]
                g_valid = g_sub[g_sub > -1e8]
                if g_valid.size > 0:
                    g_ref = float(np.median(g_valid))
                    # 忽略悬空过高的空气墙/天空盒/隐藏副本碰撞体
                    if float(amin[i, 1]) > g_ref + 22.0 or float(amax[i, 1]) > g_ref + 35.0:
                        continue
                else:
                    # 无导航网格地面参考的区域：过滤异常高空碰撞体
                    if float(amax[i, 1]) > 220.0:
                        continue
                obs_h[z0:z1 + 1, x0:x1 + 1] = np.maximum(obs_h[z0:z1 + 1, x0:x1 + 1], float(amax[i, 1]))
        # 逐格钳制：对有导航地面的格子，碰撞体顶高不超过地面+35m，防止异常尖峰拉爆巡航高度
        valid_g = self.ground_h > -1e8
        obs_h = np.where(valid_g & (obs_h > self.ground_h + 35.0), self.ground_h + 35.0, obs_h)
        self.obs_h = obs_h

    def map_to_rc(self, mx: float, my: float) -> tuple[int, int]:
        wx = mx / self.scale + self.ox
        wz = my / self.scale + self.oz
        c = int(np.clip(round((wx - self.xmin) / self.cell), 0, self.gw - 1))
        r = int(np.clip(round((wz - self.zmin) / self.cell), 0, self.gw - 1))
        return r, c

    def rc_to_map(self, r: int, c: int) -> tuple[float, float]:
        wx = self.xmin + c * self.cell
        wz = self.zmin + r * self.cell
        return round((wx - self.ox) * self.scale, 1), round((wz - self.oz) * self.scale, 1)

    def snap_walkable(self, r: int, c: int, max_rad: int = 25) -> tuple[int, int] | None:
        if 0 <= r < self.gw and 0 <= c < self.gw and self.passable[r, c]:
            return r, c
        for rad in range(1, max_rad + 1):
            r0, r1 = max(0, r - rad), min(self.gw - 1, r + rad)
            c0, c1 = max(0, c - rad), min(self.gw - 1, c + rad)
            sub = self.passable[r0:r1 + 1, c0:c1 + 1]
            if sub.any():
                ys, xs = np.where(sub)
                d2 = (ys + r0 - r) ** 2 + (xs + c0 - c) ** 2
                j = int(np.argmin(d2))
                return int(ys[j] + r0), int(xs[j] + c0)
        return None

    def _los_clear(self, p0: tuple[int, int], p1: tuple[int, int]) -> bool:
        r0, c0 = p0
        r1, c1 = p1
        steps = max(abs(r1 - r0), abs(c1 - c0))
        if steps <= 1:
            return True
        prev_h = float(self.ground_h[r0, c0])
        for k in range(1, steps + 1):
            rr = int(round(r0 + (r1 - r0) * k / steps))
            cc = int(round(c0 + (c1 - c0) * k / steps))
            if not self.passable[rr, cc] or self.wall_dist[rr, cc] < 1.35:
                return False
            h = float(self.ground_h[rr, cc])
            if abs(h - prev_h) > 2.6:
                return False
            prev_h = h
        return True

    def find_ground_path(self, start_xy: tuple[float, float], goal_xy: tuple[float, float], *, max_seg_m: float = 24.0) -> list[tuple[float, float]]:
        s0 = self.snap_walkable(*self.map_to_rc(*start_xy))
        g0 = self.snap_walkable(*self.map_to_rc(*goal_xy))
        if s0 is None or g0 is None:
            return []
        sr, sc = s0
        gr, gc = g0
        pq: list[tuple[float, float, int, int]] = [(0.0, 0.0, sr, sc)]
        g_score: dict[tuple[int, int], float] = {(sr, sc): 0.0}
        came: dict[tuple[int, int], tuple[int, int]] = {}
        nbrs = [
            (-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (1, 1, 1.4142),
        ]
        passable = self.passable
        gh = self.ground_h
        tg = self.tag_grid
        wd = self.wall_dist
        gw = self.gw

        raw_path: list[tuple[int, int]] | None = None
        while pq:
            _, g, r, c = heapq.heappop(pq)
            if (r, c) == (gr, gc):
                p = [(r, c)]
                while (r, c) in came:
                    r, c = came[(r, c)]
                    p.append((r, c))
                p.reverse()
                raw_path = p
                break
            if g > g_score.get((r, c), 1e18):
                continue
            h_cur = float(gh[r, c])
            for dr, dc, base_cost in nbrs:
                nr, nc = r + dr, c + dc
                if 0 <= nr < gw and 0 <= nc < gw and passable[nr, nc]:
                    dh = abs(float(gh[nr, nc]) - h_cur)
                    if dh > 2.8:
                        continue
                    # Prefer roads (0.82x), penalize hugging walls/water (<2.5 cells)
                    mult = 0.82 if tg[nr, nc] == 4 else 1.0
                    d_wall = float(wd[nr, nc])
                    if d_wall < 1.6:
                        mult += 1.6
                    elif d_wall < 3.0:
                        mult += 0.45
                    ng = g + base_cost * mult + dh * 0.25
                    if ng < g_score.get((nr, nc), 1e18):
                        g_score[(nr, nc)] = ng
                        came[(nr, nc)] = (r, c)
                        heur = math.hypot(gr - nr, gc - nc) * 0.82
                        heapq.heappush(pq, (ng + heur, ng, nr, nc))

        if not raw_path:
            return []

        # Line-of-sight string-pulling (路径拉直，去掉锯齿)
        pulled = [raw_path[0]]
        i = 0
        while i < len(raw_path) - 1:
            j = len(raw_path) - 1
            while j > i + 1:
                if self._los_clear(raw_path[i], raw_path[j]):
                    break
                j -= 1
            pulled.append(raw_path[j])
            i = j

        # Subdivide very long straight segments so in-game ground steering stays tight on roads
        max_cells = max(4.0, max_seg_m / self.cell)
        dense: list[tuple[int, int]] = [pulled[0]]
        for a, b in zip(pulled, pulled[1:]):
            dist_c = math.hypot(b[0] - a[0], b[1] - a[1])
            if dist_c > max_cells:
                n_sub = int(math.ceil(dist_c / max_cells))
                for k in range(1, n_sub + 1):
                    rr = int(round(a[0] + (b[0] - a[0]) * k / n_sub))
                    cc = int(round(a[1] + (b[1] - a[1]) * k / n_sub))
                    dense.append((rr, cc))
            else:
                dense.append(b)

        return [self.rc_to_map(r, c) for r, c in dense]

    def sample_safe_flight_alt(self, mx: float, my: float, *, base_agl_m: float = 10.0, clearance_m: float = 5.0, corridor_m: float = 8.0) -> float:
        r, c = self.map_to_rc(mx, my)
        rad = max(1, int(round(corridor_m / self.cell)))
        r0, r1 = max(0, r - rad), min(self.gw - 1, r + rad)
        c0, c1 = max(0, c - rad), min(self.gw - 1, c + rad)
        sub_g = self.ground_h[r0:r1 + 1, c0:c1 + 1]
        sub_o = self.obs_h[r0:r1 + 1, c0:c1 + 1]
        vg = sub_g[sub_g > -1e8]
        vo = sub_o[sub_o > -1e8]
        g_top = float(vg.max()) if len(vg) else 100.0
        o_top = float(vo.max()) if len(vo) else g_top
        return max(g_top + base_agl_m, o_top + clearance_m)


def get_nav_astar(root: Path, map_id: str) -> NavAStarGraph | None:
    mid = str(map_id or '')
    if mid in _NAV_CACHE:
        return _NAV_CACHE[mid]
    sid = _MAP_SCENE_IDS.get(mid)
    if sid is None:
        _NAV_CACHE[mid] = None
        return None
    try:
        g = NavAStarGraph(root, mid, sid)
        _NAV_CACHE[mid] = g
        return g
    except Exception:
        _NAV_CACHE[mid] = None
        return None
