"""组织一次生成任务。新的任务只写新目录，取消时清除本次未完成的大文件。"""

import csv
import hashlib
import platform
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np

from . import PACKAGE, VERSION
from .i18n import tr
from .physics import doppler, geodetic, paths
from .rinex import WEEK, C
from .scene import digest, locate, relative, write_json


class Cancelled(Exception):
    pass


def unique_folder(path):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    for i in range(1, 10001):
        trial = path if i == 1 else path.with_name(f"{path.name}_{i:02}")
        try:
            trial.mkdir()
            return trial
        except FileExistsError:
            pass
    raise FileExistsError(
        tr("Too many results with this name. Choose another.", "同名结果过多，请更换任务名。")
    )


def save_rows(path, rows):
    if not rows:
        raise ValueError(tr("No rows to write.", "无可保存的数据。"))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def package_hash():
    """只对生成器及其依赖的源码求值，独立分析和图形界面改动另存清单。"""
    files = ["__init__", "rinex", "physics", "lnav", "pages", "scene", "sampling", "storage"]
    return {f + ".py": digest(PACKAGE / (f + ".py")) for f in files}


def truth(scene, folder):
    t = np.unique(np.r_[np.arange(0, scene.cfg.ms, 100) / 1000, scene.cfg.seconds])
    xyz = scene.track(t)
    llh = geodetic(xyz)
    with (folder / "truth.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow("t_s week sow_s lat_deg lon_deg h_m x_m y_m z_m".split())
        for sec, p, r in zip(t, llh, xyz, strict=True):
            sow = scene.sow + sec
            w.writerow([f"{sec:.3f}", scene.week + int(sow // WEEK), f"{sow % WEEK:.3f}", *p, *r])
    t = np.unique(np.r_[np.arange(0.0, scene.cfg.seconds), scene.cfg.seconds])
    xyz = scene.track(t)
    llh = geodetic(xyz)
    with (folder / "satellites.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(
            "t_s prn az_deg el_deg tx_offset_s sv_L1_time_offset_s geo_m clock_s tgd_s iono_m trop_m code_m carrier_m doppler_hz residual_m".split()
        )
        for e in scene.stars:
            v = paths(e, scene.origin, t + scene.frac, xyz, llh, scene.ion)
            fd = doppler(e, scene.origin, scene.track, t, scene.frac, scene.ion)
            for k, sec in enumerate(t):
                w.writerow(
                    [
                        f"{sec:.3f}",
                        f"G{e.prn:02}",
                        v.az[k],
                        v.el[k],
                        sec - v.delay[k],
                        sec - v.code[k] / C,
                        v.geo[k],
                        v.clock[k],
                        e.tgd,
                        v.iono[k],
                        v.trop[k],
                        v.code[k],
                        v.carrier[k],
                        fd[k],
                        v.residual_m[k],
                    ]
                )
    write_json(
        folder / "selection.json",
        dict(
            table=scene.table,
            rejected=scene.rejected,
            iode_sources=[asdict(e) for e in scene.stars],
            pdop=scene.pdop,
            ion_lnav=scene.pages.ion.tolist(),
            utc=scene.pages.utc,
            leap=scene.pages.leap,
            almanac_toa=scene.pages.toa,
            records=len(scene.nav.records),
        ),
    )


def measure(path, fs):
    """从实际文件读回首中尾各最多 50 ms；全文件字节数及 SHA-256 另核。"""
    total = path.stat().st_size
    if total % 2 or total == 0:
        raise ValueError(tr("Invalid complex int8 sample count.", "INT8X2 样点长度错误。"))
    n = total // 2
    width = min(fs // 20, n // 3)
    spans = [0, (n - width) // 2, n - width] if n >= 3 else [0]
    if n < 3:
        width = n
    with path.open("rb") as f:
        chunks = []
        for i in spans:
            f.seek(i * 2)
            chunks.append(np.frombuffer(f.read(width * 2), np.int8).reshape(-1, 2))
    x = np.vstack(chunks).astype(np.float64)
    return dict(
        bytes=total,
        complex_samples=n,
        fs_hz=fs,
        format="INT8X2",
        order="I,Q",
        sample_offsets=spans,
        each_count=width,
        mean_iq=x.mean(0).tolist(),
        std_iq=x.std(0).tolist(),
        min_iq=x.min(0).tolist(),
        max_iq=x.max(0).tolist(),
        rail_fraction=float((abs(x) >= 127).mean()),
    )


def generate(
    scene, progress=lambda pct, msg: None, cancel=lambda: False, chunk_ms=500, source="cli"
):
    """已冻结的 Scene → 新的运行目录。各块从全局时标求值，不继承上一块的相位。"""
    scene.require_ready()
    c = scene.cfg
    if chunk_ms <= 0 or chunk_ms % c.step_ms:
        raise ValueError(
            tr(
                "Chunk size must be a positive multiple of the interpolation step.",
                "写块长度必须是插值段的正整数倍。",
            )
        )
    started = time.perf_counter()
    folder = unique_folder(c.target)
    partial = folder / "signal.iq.part"
    metadata = dict(
        status="running",
        version=VERSION,
        created=datetime.now().astimezone().isoformat(),
        entry=source,
        folder=relative(folder),
        chunk_ms=chunk_ms,
        format="INT8X2",
        order="I,Q",
        fs_hz=c.fs,
        lo_hz=1575420000,
        week=scene.week,
        sow=scene.sow,
        expected_bytes=c.byte_count,
        prns=[e.prn for e in scene.stars],
        pdop=scene.pdop,
        python=platform.python_version(),
        numpy=np.__version__,
        generator=package_hash(),
    )

    def check():
        if cancel():
            raise Cancelled(
                tr("Cancelled. No partial I/Q file was kept.", "已取消，未保留不完整的采样文件。")
            )

    try:
        progress(0.0, tr("Preparing C/A codes and LNAV", "准备 C/A 码与 LNAV 电文"))
        import numba
        import scipy

        from .sampling import Synth

        metadata.update(numba=numba.__version__, scipy=scipy.__version__)
        check()
        c.save(folder / "config.json")
        metadata["config_sha256"] = digest(folder / "config.json")
        metadata["nav_sha256"] = digest(locate(c.nav))
        if c.mode == "motion":
            metadata["track_sha256"] = digest(locate(c.track))
        write_json(folder / "run.json", metadata)
        truth(scene, folder)
        check()
        synth = Synth(scene)
        metadata.update(gain=synth.gain, sigma=synth.sigma)
        sha = hashlib.sha256()
        with partial.open("xb") as f:
            for first in range(0, c.ms, chunk_ms):
                check()
                last = min(first + chunk_ms, c.ms)
                arr = synth.block(first, last)
                check()
                data = memoryview(arr).cast("B")
                sha.update(data)
                if f.write(data) != len(data):
                    raise OSError(tr("Short write while saving samples.", "未写入全部采样数据。"))
                elapsed = time.perf_counter() - started
                remain = elapsed * (c.ms - last) / last
                progress(
                    96 * last / c.ms,
                    tr(
                        f"Generated {last / 1000:g} / {c.seconds:g} s    About {remain:.0f} s remaining",
                        f"已生成 {last / 1000:g} / {c.seconds:g} s    预计还需 {remain:.0f} s",
                    ),
                )
        check()
        progress(97.0, tr("Checking length and SHA-256", "回读采样文件，检查长度与校验值"))
        if partial.stat().st_size != c.byte_count or digest(partial) != sha.hexdigest():
            raise OSError(
                tr(
                    "On-disk samples do not match the generated stream.",
                    "落盘文件与合成流校验不符。",
                )
            )
        measured = measure(partial, c.fs)
        write_json(folder / "samples.json", measured)
        check()
        metadata.update(
            status="complete",
            signal_sha256=sha.hexdigest(),
            elapsed_s=time.perf_counter() - started,
        )
        partial.rename(folder / "signal.iq")
        write_json(folder / "run.json", metadata)
        progress(100.0, tr("Done. Length and SHA-256 verified", "生成完成，样点长度与校验值一致"))
        return folder
    except BaseException as ex:
        partial.unlink(missing_ok=True)
        metadata.update(
            status="cancelled" if isinstance(ex, Cancelled) else "failed",
            error=str(ex),
            elapsed_s=time.perf_counter() - started,
        )
        write_json(folder / "run.json", metadata)
        raise
