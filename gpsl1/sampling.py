"""按每星的两条路径，直接在接收全局样本时刻处求值。无发射或设备接口。"""

import math
import os

import numpy as np
from numba import get_num_threads, njit, prange, set_num_threads

from .i18n import tr
from .lnav import ca, data_stream
from .physics import geodetic, paths
from .rinex import CHIP, LAMBDA, C

# 每周期 2^16 个相位，最近点读表，最坏相位舍入误差 1/(2×65536) 周。
SIZE = 65536
SIN = np.sin(np.arange(SIZE) * (2 * np.pi / SIZE)).astype(np.float32)


def interpolate(y):
    """每段用两端和中点，q(u)=q0+u(b+ua)，u∈[0,1]。先作差减小相消。"""
    mid = y[1::2] - y[:-1:2]
    diff = y[2::2] - y[:-1:2]
    a = 2 * diff - 4 * mid
    return y[:-1:2], diff - a, a


def coefficients(scene, first, last):
    """first/last 为文件内整毫秒，末段可以不足一个标准间隔。"""
    cfg = scene.cfg
    starts = np.arange(first, last, cfg.step_ms, dtype=np.int64)
    split = np.r_[starts, last]
    times = np.empty(2 * len(starts) + 1)
    times[::2] = split / 1000
    times[1::2] = (split[1:] + split[:-1]) / 2000
    xyz = scene.track(times)
    llh = geodetic(xyz)
    coeff = np.empty((len(starts), len(scene.stars), 6))
    edges = (split - first) * (cfg.fs // 1000)
    count = np.diff(edges)
    # 首码片相对于起始电文网格计数。1 ms 恰好 1023 码片，不对周秒乘载频。
    initial = (scene.origin - scene.base) * 1023000 + (starts + round(scene.frac * 1000)) * 1023
    for j, e in enumerate(scene.stars):
        v = paths(e, scene.origin, times + scene.frac, xyz, llh, scene.ion)
        if np.max(np.abs(v.residual_m)) > 1e-4:
            raise ArithmeticError(
                tr(
                    f"G{e.prn:02} light-time residual exceeds 0.1 mm",
                    f"G{e.prn:02} 光行时迭代未达到 0.1 mm 自洽精度",
                )
            )
        p, b, a = interpolate(v.code)
        coeff[:, j, 0] = initial - p * (CHIP / C)
        coeff[:, j, 1] = CHIP / cfg.fs - b * (CHIP / C) / count
        coeff[:, j, 2] = -a * (CHIP / C) / (count * count)
        p, b, a = interpolate(v.carrier)
        coeff[:, j, 3] = (-p / LAMBDA) % 1
        coeff[:, j, 4] = -b / (LAMBDA * count)
        coeff[:, j, 5] = -a / (LAMBDA * count * count)
    return edges, coeff


@njit(cache=True, parallel=True, nogil=True)
def composite(edges, coeff, codes, nav, table, amp, acc, out):
    """按段并行，每个样点只有一个写者，先累加再饱和量化。"""
    for k in prange(len(edges) - 1):
        begin = edges[k]
        length = edges[k + 1] - begin
        for s in range(len(codes)):
            x0, dx, ax, p0, dp, ap = coeff[k, s]
            for j in range(length):
                chip = int(x0 + j * (dx + ax * j))
                value = amp * codes[s, chip % 1023] * nav[s, chip // 20460]
                phase = p0 + j * (dp + ap * j)
                ix = int(math.floor(phase * 65536 + 0.5)) & 65535
                acc[begin + j, 0] += value * table[(ix + 16384) & 65535]
                acc[begin + j, 1] += value * table[ix]
        for i in range(begin, begin + length):
            for part in range(2):
                out[i, part] = min(127, max(-127, round(acc[i, part])))


class Synth:
    def __init__(self, scene):
        self.scene = scene
        c = scene.cfg
        self.codes = np.stack([ca(e.prn) for e in scene.stars])
        self.nav = np.stack(
            [
                data_stream(e, scene.base, math.ceil(scene.start + c.seconds) + 1, scene.pages)
                for e in scene.stars
            ]
        )
        self.rng = np.random.Generator(np.random.PCG64(c.seed))
        # 单星复包络功率 1，双边复噪声功率 N0·fs，I、Q 方差各占一半。
        self.sigma = math.sqrt(c.fs / (2 * 10 ** (c.cn0 / 10))) if c.noise else 0.0
        self.gain = 24.0 / math.sqrt(len(scene.stars) / 2 + self.sigma**2)
        set_num_threads(min(get_num_threads(), max(1, min(8, (os.cpu_count() or 2) // 2))))

    def block(self, first, last):
        edges, coef = coefficients(self.scene, first, last)
        n = int(edges[-1])
        # 避免无边界检查的 JIT 中因异常外部输入越界。
        u = np.diff(edges)[:, None]
        end = coef[:, :, 0] + u * (coef[:, :, 1] + u * coef[:, :, 2])
        if (
            not np.isfinite(coef).all()
            or np.min(coef[:, :, 0]) < 0
            or np.min(coef[:, :, 1]) <= 0
            or np.min(coef[:, :, 1] + 2 * u * coef[:, :, 2]) <= 0
            or np.max(end) >= self.nav.shape[1] * 20460
        ):
            raise ValueError(
                tr(
                    "Sample time outside LNAV data or invalid chip rate.",
                    "采样坐标超出电文覆盖范围或码速率异常。",
                )
            )
        if self.sigma:
            acc = self.rng.standard_normal((n, 2), dtype=np.float32)
            acc *= np.float32(self.sigma * self.gain)
        else:
            acc = np.zeros((n, 2), np.float32)
        out = np.empty((n, 2), np.int8)
        composite(edges, coef, self.codes, self.nav, SIN, np.float32(self.gain), acc, out)
        return out
