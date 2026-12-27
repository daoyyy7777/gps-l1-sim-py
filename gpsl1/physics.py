"""全部位置均用 WGS 84 ECEF。绝对时间用整数秒，传输和插值用相对双精度秒。"""

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline

from .i18n import tr
from .rinex import LAMBDA, MU, OMEGA, REL, WEEK, C

A = 6378137.0
F = 1.0 / 298.257223563
E2 = F * (2 - F)
PI = np.pi
ION_SCALES = np.exp2([-30.0, -27.0, -24.0, -24.0, 11.0, 14.0, 16.0, 16.0])


def ecef(llh):
    """(纬度/°, 经度/°, 椭球高/m) → (x,y,z)/m，末维为 3。"""
    lat, lon, h = np.moveaxis(np.asarray(llh, float), -1, 0)
    phi, lam = np.deg2rad(lat), np.deg2rad(lon)
    n = A / np.sqrt(1 - E2 * np.sin(phi) ** 2)
    return np.stack(
        (
            (n + h) * np.cos(phi) * np.cos(lam),
            (n + h) * np.cos(phi) * np.sin(lam),
            (n * (1 - E2) + h) * np.sin(phi),
        ),
        axis=-1,
    )


def geodetic(xyz):
    x, y, z = np.moveaxis(np.asarray(xyz, float), -1, 0)
    p = np.hypot(x, y)
    phi = np.arctan2(z, p * (1 - E2))
    for _ in range(5):
        n = A / np.sqrt(1 - E2 * np.sin(phi) ** 2)
        phi = np.arctan2(z + n * E2 * np.sin(phi), p)
    h = p * np.cos(phi) + z * np.sin(phi) - A * np.sqrt(1 - E2 * np.sin(phi) ** 2)
    return np.stack((np.rad2deg(phi), np.rad2deg(np.arctan2(y, x)), h), axis=-1)


def enu_basis(llh):
    phi, lam = np.deg2rad(np.asarray(llh, float)[:2])
    s, c = np.sin(phi), np.cos(phi)
    u, v = np.sin(lam), np.cos(lam)
    return np.array([[-u, v, 0], [-s * v, -s * u, c], [c * v, c * u, s]])


def check_llh(coords):
    llh = np.asarray(coords, dtype=float)
    if (
        llh.shape[-1] != 3
        or not np.all(np.isfinite(llh))
        or np.any(abs(llh[..., 0]) > 90)
        or np.any(abs(llh[..., 1]) > 180)
        or np.any(llh[..., 2] < -1000)
        or np.any(llh[..., 2] > 20000)
    ):
        raise ValueError(
            tr(
                "Check latitude (±90°), longitude (±180°) and ellipsoidal height (−1000 to 20000 m).",
                "请核对纬度（±90°）、经度（±180°）和椭球高（−1000 至 20000 m）。",
            )
        )
    return llh


class Track:
    """位置轨迹使用 t_s/lat_deg/lon_deg/h_m，按相对起点秒在 ECEF 做自然三次样条。"""

    def __init__(self, llh, path, duration):
        self.duration = duration
        self.curve = None
        self.times = np.array([0.0, duration])
        if not path:
            self.start = check_llh(llh)
            self.xyz = ecef(self.start)
            return
        if not Path(path).is_file():
            raise ValueError(tr(f"Track file missing at {path}", f"找不到轨迹文件 {path}"))
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            keys = ["t_s", "lat_deg", "lon_deg", "h_m"]
            if not set(keys).issubset(reader.fieldnames or []):
                raise ValueError(
                    tr(
                        "Use t_s,lat_deg,lon_deg,h_m with seconds from the GPS start time.",
                        "轨迹表头需要 t_s,lat_deg,lon_deg,h_m，时间从 GPS 起点计秒。",
                    )
                )
            rows = []
            for row in reader:
                try:
                    rows.append([float(row[key]) for key in keys])
                except (TypeError, ValueError):
                    raise ValueError(
                        tr(
                            f"Missing or nonnumeric data on line {reader.line_num} of the track.",
                            f"轨迹第 {reader.line_num} 行缺失数据或含有非数值。",
                        )
                    ) from None
        if len(rows) < 2:
            raise ValueError(tr("Specify at least two track epochs.", "轨迹至少要有两个时刻。"))
        a = np.array(rows)
        t = a[:, 0]
        if not np.isfinite(t).all() or t[0] != 0 or np.min(np.diff(t)) <= 0 or t[-1] < duration:
            raise ValueError(
                tr(
                    f"Track time must start at 0, increase strictly and cover {duration:g} s.",
                    f"轨迹必须从 0 s 开始、严格递增并至少覆盖 {duration:g} s，禁止外推。",
                )
            )
        xyz = ecef(check_llh(a[:, 1:]))
        self.times = t
        self.start = a[0, 1:]
        self.curve = CubicSpline(t, xyz, axis=0, bc_type="natural", extrapolate=False)
        # 过稀或经度跨界错误等问题会导致插值路径偏离地表。
        check_llh(geodetic(self(np.linspace(0.0, duration, max(3, int(duration * 10) + 1)))))

    def __call__(self, t):
        t = np.asarray(t, float)
        if np.any(t < -1e-8) or np.any(t > self.duration + 1e-8):
            raise ValueError(tr("Time is outside this scenario.", "请求的时间超出仿真区间。"))
        if self.curve is None:
            return np.broadcast_to(self.xyz, t.shape + (3,))
        return self.curve(np.clip(t, 0.0, self.duration))


def satellite(e, origin, local_tx):
    """IS-GPS-200N 表 20-IV。不要把约 1.4×10^9 秒和亚毫秒直接相加。"""
    tk = (origin - e.toe_abs) + local_tx
    a = e.root**2
    m = e.m0 + (np.sqrt(MU / a**3) + e.dn) * tk
    E = m.copy() if isinstance(m, np.ndarray) else m
    for _ in range(4):
        E = E + (m - E + e.e * np.sin(E)) / (1 - e.e * np.cos(E))
    s, c = np.sin(E), np.cos(E)
    phi = np.arctan2(np.sqrt(1 - e.e**2) * s, c - e.e) + e.w
    s2, c2 = np.sin(2 * phi), np.cos(2 * phi)
    u = phi + e.cus * s2 + e.cuc * c2
    r = a * (1 - e.e * c) + e.crs * s2 + e.crc * c2
    inc = e.i0 + e.idot * tk + e.cis * s2 + e.cic * c2
    om = e.node + (e.node_rate - OMEGA) * tk - OMEGA * e.toe
    x, y = r * np.cos(u), r * np.sin(u)
    co, so, ci = np.cos(om), np.sin(om), np.cos(inc)
    xyz = np.stack((x * co - y * ci * so, x * so + y * ci * co, y * np.sin(inc)), axis=-1)
    dt = (origin - e.toc_abs) + local_tx
    clock = e.af0 + dt * (e.af1 + dt * e.af2) + REL * e.e * e.root * s
    return xyz, clock


def look(los, llh):
    x, y, z = np.moveaxis(los, -1, 0)
    lat, lon = np.deg2rad(llh[..., 0]), np.deg2rad(llh[..., 1])
    p = np.cos(lon) * x + np.sin(lon) * y
    east = -np.sin(lon) * x + np.cos(lon) * y
    north = -np.sin(lat) * p + np.cos(lat) * z
    up = np.cos(lat) * p + np.sin(lat) * z
    return np.arctan2(east, north) % (2 * PI), np.arctan2(up, np.hypot(east, north))


def atmosphere(llh, az, el, tow, ion):
    """图 20-4 的 L1 单频广播模型，加自选简化中性大气。不给真实气象作保证。"""
    elev = np.maximum(el, np.deg2rad(3))
    m = elev / PI
    psi = 0.0137 / (m + 0.11) - 0.022
    phi = np.clip(llh[..., 0] / 180 + psi * np.cos(az), -0.416, 0.416)
    lam = llh[..., 1] / 180 + psi * np.sin(az) / np.cos(phi * PI)
    mag = phi + 0.064 * np.cos((lam - 1.617) * PI)
    sec = (43200 * lam + tow) % 86400
    amp = np.maximum(np.polynomial.polynomial.polyval(mag, ion[:4]), 0.0)
    period = np.maximum(np.polynomial.polynomial.polyval(mag, ion[4:]), 72000.0)
    x = (sec - 50400) * 2 * PI / period
    # 在 ±1.57 交界处使截断多项式连续，避免不应有的载波跳变。
    shape = np.where(np.abs(x) < PI / 2, np.cos(x), 0.0)
    ion_m = C * (1 + 16 * (0.53 - m) ** 3) * (5e-9 + amp * shape)
    trop_m = 2.42 * np.exp(-np.maximum(llh[..., 2], 0.0) / 8000.0) / np.sin(elev)
    return ion_m, trop_m


@dataclass
class Paths:
    """一颗星，向量维为同一接收时标上的历元。"""

    code: np.ndarray
    carrier: np.ndarray
    geo: np.ndarray
    delay: np.ndarray
    clock: np.ndarray
    iono: np.ndarray
    trop: np.ndarray
    az: np.ndarray
    el: np.ndarray
    los: np.ndarray
    residual_m: np.ndarray


def paths(e, origin, time, xyz, llh, ion=None):
    """每星求解 t_tx=t_rx−(ρ+I+T)/c，坐标旋至接收时刻 ECEF。"""
    t = np.asarray(time, float)
    tau = np.full_like(t, 0.075)
    for k in range(5):
        sat, clk = satellite(e, origin, t - tau)
        a = OMEGA * tau
        cos, sin = np.cos(a), np.sin(a)
        x, y, z = np.moveaxis(sat, -1, 0)
        delta = np.stack((x * cos + y * sin, y * cos - x * sin, z), axis=-1) - xyz
        rho = np.linalg.norm(delta, axis=-1)
        if k in (1, 4):
            az, el = look(delta, llh)
            if ion is not None:
                iono, trop = atmosphere(llh, az, el, origin % WEEK + t, ion)
            else:
                iono, trop = np.zeros_like(t), np.zeros_like(t)
        if k != 4:
            tau = (rho + (iono + trop if k else 0.0)) / C
    # 码延迟与载相的电离层符号相反，TGD 为单频码群延迟。
    code = rho + iono + trop - C * (clk - e.tgd)
    carrier = rho - iono + trop - C * clk
    return Paths(
        code,
        carrier,
        rho,
        tau,
        clk,
        iono,
        trop,
        np.rad2deg(az),
        np.rad2deg(el),
        delta / rho[..., None],
        rho + iono + trop - tau * C,
    )


def doppler(e, origin, track, t, frac, ion):
    """局部二阶差分，端点使用单边公式，无越界样点。"""
    t = np.atleast_1d(t).astype(float)
    h = min(0.002, track.duration / 3)
    u = np.clip(t, h, track.duration - h)
    z = np.stack([u - h, u, u + h])
    xyz = track(z)
    a, b, c = paths(e, origin, z + frac, xyz, geodetic(xyz), ion).carrier
    return -((c - a) / 2 + (c - 2 * b + a) * ((t - u) / h)) / (h * LAMBDA)


def geometry(rows):
    """输入 n×3 视线向量，检查常规三维解和接收机钟差的可解性。"""
    if len(rows) < 4:
        return len(rows), None
    h = np.column_stack((-np.asarray(rows), np.ones(len(rows))))
    rank = int(np.linalg.matrix_rank(h))
    if rank != 4:
        return rank, None
    return rank, float(np.sqrt(np.trace(np.linalg.inv(h.T @ h)[:3, :3])))
