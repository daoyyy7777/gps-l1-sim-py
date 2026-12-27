"""加密参考计算与分块相位检查，参考路径不调用标准生成路径的轨道或插值。"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from gpsl1.physics import geodetic
from gpsl1.rinex import CHIP, LAMBDA, C
from gpsl1.sampling import coefficients
from gpsl1.scene import Scene, Settings, write_json
from gpsl1.storage import save_rows

from .reference import evaluate


def audit(scene):
    c = scene.cfg
    windows = [
        (0, 20, "文件起点"),
        (480, 520, "首写块接缝"),
        (10040, 10100, "子帧 1 起点"),
        (15990, 16100, "子帧 2 起点"),
        (24980, 25020, "运动起步"),
        (49980, 50020, "加速段"),
        (69980, 70020, "北向转折"),
        (99980, 100020, "减速段"),
        (114980, 115020, "停车"),
        (119960, 120000, "文件末端"),
    ]
    entries = []
    for lo, hi, tag in windows:
        boundaries = sorted({lo, hi, *[v for v in range(lo + 1, hi) if v % 500 == 0]})
        offsets = []
        blocks = []
        for a, b in zip(boundaries, boundaries[1:], strict=False):
            edges, coeff = coefficients(scene, a, b)
            offsets.extend((edges[:-1] + a * (c.fs // 1000)).tolist())
            blocks.append(coeff)
        offsets = np.array(offsets)
        coeff = np.concatenate(blocks)
        length = c.fs // 1000 * c.step_ms
        # 0.2 ms 网格加上每个插值段的首末实际样本。
        m = np.unique(np.r_[np.arange(0, length, c.fs // 5000), 1, length - 1])
        idx = np.repeat(np.arange(len(offsets)), len(m))
        local = np.tile(m, len(offsets))
        n = offsets[idx] + local
        t = n / c.fs
        p = scene.track(t)
        llh = geodetic(p)
        h = 0.001
        center = np.clip(t, h, c.seconds - h)
        tq = np.stack([center - h, center, center + h], axis=1)
        pq = scene.track(tq)
        lq = geodetic(pq)
        for j, e in enumerate(scene.stars):

            def ref(sec, r, u, e=e):
                return evaluate(e, scene.origin, sec + scene.frac, u, r, scene.ion)

            refdata = np.array([ref(sec, r, u) for sec, r, u in zip(t, p, llh, strict=True)])
            y = []
            for sec, r, u in zip(tq, pq, lq, strict=True):
                y.append([ref(sec[k], r[k], u[k])[1] for k in range(3)])
            a, b, d = np.array(y).T
            fd = -((d - a) / 2 + (d - 2 * b + a) * ((t - center) / h)) / (h * LAMBDA)
            row = coeff[:, j]
            x0, dx, ax, p0, dp, ap = row[idx].T
            chip = x0 + local * (dx + ax * local)
            phase = p0 + local * (dp + ap * local)
            truechip = (
                (scene.origin - scene.base) * CHIP
                + scene.frac * CHIP
                + n * (CHIP / c.fs)
                - refdata[:, 0] * (CHIP / C)
            )
            truephase = (-refdata[:, 1] / LAMBDA) % 1
            chip_err = abs(chip - truechip)
            phase_err = abs((phase - truephase + 0.5) % 1 - 0.5)
            fd_err = abs((dp + 2 * ap * local) * c.fs - fd)
            xl, xr = row[:-1], row[1:]
            code_jump = xl[:, 0] + length * (xl[:, 1] + xl[:, 2] * length) - xr[:, 0]
            ph_jump = (
                xl[:, 3] + length * (xl[:, 4] + xl[:, 5] * length) - xr[:, 3] + 0.5
            ) % 1 - 0.5
            freq_jump = (xl[:, 4] + 2 * xl[:, 5] * length - xr[:, 4]) * c.fs

            def maxabs(z):
                return float(np.max(abs(z), initial=0))

            def count_period(period, truechip=truechip):
                return int(np.sum(np.diff(np.floor(truechip / period))))

            entries.append(
                dict(
                    window=tag,
                    from_s=lo / 1000,
                    to_s=hi / 1000,
                    prn=f"G{e.prn:02}",
                    samples=len(t),
                    periods=count_period(1023),
                    bits=count_period(20460),
                    subframes=count_period(6138000),
                    chip_index_mismatch=int(np.sum(chip.astype(int) != truechip.astype(int))),
                    max_chip=maxabs(chip_err),
                    max_phase_cyc=maxabs(phase_err),
                    max_fd_hz=maxabs(fd_err),
                    max_join_chip=maxabs(code_jump),
                    max_join_phase_cyc=maxabs(ph_jump),
                    max_join_fd_hz=maxabs(freq_jump),
                    phase_peak_t_s=float(t[phase_err.argmax()]),
                )
            )
    return entries


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for name in ["static", "motion", "revisit"]:
        c = Settings.load(name)
        entries = audit(Scene(c))
        save_rows(out / (name + ".csv"), entries)
        top = {k: max(row[k] for row in entries) for k in entries[0] if k.startswith("max_")}
        for k in ("samples", "periods", "bits", "subframes", "chip_index_mismatch"):
            top[k] = sum(row[k] for row in entries)
        top["pass"] = (
            top["max_chip"] < 0.001
            and top["max_phase_cyc"] < 0.01
            and top["max_fd_hz"] < 0.1
            and top["max_join_chip"] < 0.001
            and top["max_join_phase_cyc"] < 0.01
            and top["max_join_fd_hz"] < 0.1
            and top["subframes"] > 0
        )
        results[name] = top
        print(name, top, flush=True)
    write_json(out / "summary.json", results)
    if not all(x["pass"] for x in results.values()):
        raise ArithmeticError("存在超限项。")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("runs/accuracy"))
    run(parser.parse_args().output)
