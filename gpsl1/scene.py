"""配置、星历有效期、轨迹与场景预览。内置数据用 @demo/。输入路径相对配置，输出路径相对工作目录。"""

import hashlib
import json
import math
import re
import shutil
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np

from . import EXAMPLES, PACKAGE
from .i18n import tr
from .pages import PageSet
from .physics import Track, doppler, geodetic, geometry, paths
from .rinex import WEEK, gpst, leap_offset, read_nav

BUILTINS = ("short", "static", "motion", "revisit")


def locate(path):
    """Resolve sample assets independently of the current working directory."""
    if str(path).startswith("@demo/"):
        file = (EXAMPLES / str(path)[6:]).resolve()
        if not file.is_relative_to(EXAMPLES):
            raise ValueError(tr("Invalid example path", "内置示例路径无效。"))
        return file
    return Path(path).expanduser().resolve()


def relative(path):
    p = Path(path).resolve()
    if p.is_relative_to(EXAMPLES):
        return "@demo/" + p.relative_to(EXAMPLES).as_posix()
    base = Path.cwd().resolve()
    return p.relative_to(base).as_posix() if p.is_relative_to(base) else str(p)


def output_path(value):
    if str(value).startswith("@demo/"):
        raise ValueError(tr("Bundled examples are read-only", "内置示例为只读。"))
    return Path(value).expanduser().resolve()


def write_json(path, data):
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@dataclass
class Settings:
    nav: str = "@demo/brdc1560.25n"
    start: str = "2025-06-05 21:38:20"
    seconds: float = 120.0
    mode: str = "static"
    lat: float = 23.1
    lon: float = 113.3
    height: float = 42.0
    track: str = ""
    fs_mhz: int = 8
    step_ms: int = 10
    mask_deg: float = 10.0
    atmosphere: bool = True
    noise: bool = True
    cn0: float = 50.0
    seed: int = 20251201
    output: str = "runs"
    name: str = "static"

    @classmethod
    def load(cls, path):
        path = EXAMPLES / f"{path}.json" if str(path) in BUILTINS else Path(path).expanduser()
        path = path.resolve()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not {"nav", "start", "seconds"} <= set(data):
            raise ValueError(
                tr(
                    "Select a scenario JSON file with nav, start and seconds.",
                    "请载入本程序保存的场景 JSON 文件。",
                )
            )
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(
                tr(
                    f"Unknown configuration fields {sorted(unknown)}",
                    f"配置含未知字段 {sorted(unknown)}",
                )
            )
        for key in ("nav", "track"):
            value = data.get(key)
            if isinstance(value, str) and value and not value.startswith("@demo/"):
                data[key] = str((path.parent / Path(value).expanduser()).resolve())
        return cls(**data).validate()

    def validate(self):
        for field in fields(self):
            val = getattr(self, field.name)
            if field.type in (int, float):
                if (
                    type(val) not in (int, float)
                    or (isinstance(val, int) and val.bit_length() > 63)
                    or not math.isfinite(val)
                ):
                    raise ValueError(
                        tr(
                            f"{field.name} must be a finite number.",
                            f"参数 {field.name} 必须为有限数。",
                        )
                    )
                if field.type is int and not float(val).is_integer():
                    raise ValueError(
                        tr(f"{field.name} must be an integer.", f"参数 {field.name} 应为整数。")
                    )
                setattr(self, field.name, field.type(val))
            elif not isinstance(val, field.type):
                raise ValueError(
                    tr(f"Incorrect type for {field.name}.", f"参数 {field.name} 的类型不正确。")
                )
        gpst(self.start)
        if not self.nav.strip():
            raise ValueError(tr("Enter a GPS navigation file", "请选择 GPS 广播星历文件。"))
        if self.mode not in ("static", "motion"):
            raise ValueError(
                tr("Mode must be static or motion.", "场景类型应为 static 或 motion。")
            )
        if self.mode == "motion" and not self.track.strip():
            raise ValueError(tr("Motion requires a trajectory CSV.", "动态场景需指定轨迹 CSV。"))
        if self.fs_mhz not in (4, 5, 6, 8, 10, 12, 16):
            raise ValueError(
                tr(
                    "Use 4, 5, 6, 8, 10, 12 or 16 MS/s.",
                    "采样率应为 4、5、6、8、10、12 或 16 MHz。",
                )
            )
        if self.step_ms not in (1, 2, 5, 10, 20):
            raise ValueError(
                tr(
                    "Select an interpolation step of 1, 2, 5, 10 or 20 ms.",
                    "二次插值分段请选 1、2、5、10 或 20 ms。",
                )
            )
        if (
            not 0.001 <= self.seconds <= 3600
            or abs(self.seconds * 1000 - round(self.seconds * 1000)) > 1e-7
        ):
            raise ValueError(
                tr(
                    "Duration must be 0.001–3600 s in steps of 1 ms.",
                    "时长为 0.001 至 3600 秒，最小单位 1 ms。",
                )
            )
        if not 3 <= self.mask_deg <= 75:
            raise ValueError(
                tr("The elevation mask must be 3°–75°.", "截止仰角应在 3° 至 75° 之间。")
            )
        if not (25 <= self.cn0 <= 65 and 0 <= self.seed < 2**63):
            raise ValueError(
                tr(
                    "Use 25–65 dB-Hz and an unsigned 63-bit noise seed.",
                    "单星载噪比应为 25～65 dB-Hz，随机种子为非负 63 位整数。",
                )
            )
        if (
            not self.output.strip()
            or not self.name.strip()
            or len(self.name) > 72
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', self.name)
            or self.name.endswith((".", " "))
            or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:[.].*)?", self.name, re.I)
        ):
            raise ValueError(
                tr(
                    "Enter an output folder and a valid run name without path separators.",
                    "请填写输出目录和有效的任务名，名称中不可含路径分隔符。",
                )
            )
        if self.target.resolve().is_relative_to(PACKAGE):
            raise ValueError(
                tr(
                    "Save results outside the package directory.",
                    "请将结果保存到程序包以外的目录。",
                )
            )
        return self

    @property
    def fs(self):
        return self.fs_mhz * 1_000_000

    @property
    def ms(self):
        return round(self.seconds * 1000)

    @property
    def byte_count(self):
        return 2 * (self.fs // 1000) * self.ms

    @property
    def target(self):
        return output_path(self.output) / self.name

    def save(self, path):
        self.validate()
        path = Path(path).resolve()
        if path.is_relative_to(PACKAGE):
            raise ValueError(
                tr("Choose a destination outside the package", "请选择程序包之外的保存位置。")
            )
        data = asdict(self)
        for key in ("nav", "track"):
            if data[key] and not data[key].startswith("@demo/"):
                p = locate(data[key])
                data[key] = (
                    p.relative_to(path.parent).as_posix()
                    if p.is_relative_to(path.parent)
                    else str(p)
                )
        write_json(path, data)


class Scene:
    """初始化只做可见性和健康度检查，输出时仍需单独检查磁盘空间。"""

    def __init__(self, config):
        self.cfg = Settings(**asdict(config)).validate()
        c = self.cfg
        self.origin, ms = gpst(c.start)
        self.frac = ms / 1000
        self.start = self.origin + self.frac
        self.week, sow = divmod(self.origin, WEEK)
        self.sow = sow + self.frac
        self.base = (self.origin - 1) // 6 * 6
        self.track = Track(
            [c.lat, c.lon, c.height], locate(c.track) if c.mode == "motion" else None, c.seconds
        )
        self.nav = read_nav(locate(c.nav))
        if leap_offset(self.start) != leap_offset(self.start + c.seconds):
            raise ValueError("Scenarios spanning a leap second are not supported")
        self.selected, self.rejected = self.nav.select(self.start, self.start + c.seconds)
        self.pages = PageSet(self.nav, self.selected, self.origin)
        if c.atmosphere and not self.pages.has_ion:
            raise ValueError(
                tr(
                    "Missing ION ALPHA/BETA in RINEX. Choose another file or disable atmosphere.",
                    "星历缺少 ION ALPHA/BETA，请改用有系数的文件或关闭大气模型。",
                )
            )
        self.ion = self.pages.ion if c.atmosphere else None
        t = np.unique(np.r_[np.arange(0.0, c.seconds, 1.0), c.seconds])
        xyz = self.track(t)
        llh = geodetic(xyz)
        self.table = []
        self.stars = []
        rows = []
        for prn, e in sorted(self.selected.items()):
            v = paths(e, self.origin, t + self.frac, xyz, llh, self.ion)
            active = float(v.el.min()) >= c.mask_deg
            if active:
                self.stars.append(e)
                rows.append(v.los[0])
            self.table.append(
                dict(
                    prn=prn,
                    used=active,
                    az=float(v.az[0]),
                    el=float(v.el[0]),
                    el_min=float(v.el.min()),
                    el_end=float(v.el[-1]),
                    geo=float(v.geo[0]),
                    tx_tau=float(v.delay[0]),
                    tx_clock=float(v.clock[0]),
                    code=float(v.code[0]),
                    fd=float(doppler(e, self.origin, self.track, [0.0], self.frac, self.ion)[0])
                    if active
                    else None,
                    iode=e.iode,
                    line=e.line,
                    toe=e.toe,
                    tx=e.tx,
                )
            )
        self.rank, self.pdop = geometry(rows)
        parent = c.target.parent
        while not parent.exists():
            if parent == parent.parent:
                raise ValueError(
                    tr("Output drive unavailable.", "输出盘符不可用，请重新选择输出目录。")
                )
            parent = parent.parent
        if not parent.is_dir():
            raise ValueError(
                tr(
                    "Use an output directory instead of an existing file.",
                    "输出位置为现有文件，请改选目录。",
                )
            )
        self.free = shutil.disk_usage(parent).free

    def require_ready(self):
        if self.rank != 4:
            raise ValueError(
                tr(
                    f"{len(self.stars)} satellites, rank {self.rank}. Adjust time or elevation mask for a 3D fix.",
                    f"全段可用 {len(self.stars)} 星，几何秩 {self.rank}，不足以检验三维单点定位。请修改时段或仰角。",
                )
            )
        if self.free < self.cfg.byte_count + 128 * 1024**2:
            raise ValueError(
                tr(
                    f"Insufficient storage for {self.cfg.byte_count / 1e9:.3f} GB plus the safety margin.",
                    f"磁盘可用空间不足，采样文件需要 {self.cfg.byte_count / 1e9:.3f} GB。",
                )
            )
