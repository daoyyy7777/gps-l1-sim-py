"""按 RINEX 2.11 附录 A4 的固定列宽读 GPS 广播星历。全周和周内秒分开保存。"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .i18n import tr

GPS0 = datetime(1980, 1, 6)
WEEK = 604800
C = 299792458.0
L1 = 1575420000.0
LAMBDA = C / L1
CHIP = 1023000.0
MU = 3.986005e14
OMEGA = 7.2921151467e-5
REL = -4.442807633e-10


def gpst(text):
    """精确到毫秒的 GPS 历时。禁止将本地时区或 UTC 的 Z 后缀当作 GPST。"""
    try:
        d = datetime.fromisoformat(text.strip())
        if d.tzinfo is not None or d.microsecond % 1000 or d < GPS0 or len(text.strip()) < 19:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError(
            tr(
                "Use GPS time, e.g. 2025-06-05 00:00:00 with optional milliseconds.",
                "开始时间请用 GPS 时，格式为 2025-06-05 00:00:00，可带三位毫秒。",
            )
        ) from None
    delta = d - GPS0
    return delta.days * 86400 + delta.seconds, d.microsecond // 1000


def calendar(seconds):
    return (GPS0 + timedelta(seconds=seconds)).isoformat(" ", timespec="milliseconds")


# GPST minus UTC. Dates are UTC effective dates from IERS Bulletin C 72.
# These facts are fixed for the supplied scenarios. See NOTICE.md for the source.
_LEAPS = (
    (1981, 7, 1, 1),
    (1982, 7, 1, 2),
    (1983, 7, 1, 3),
    (1985, 7, 1, 4),
    (1988, 1, 1, 5),
    (1990, 1, 1, 6),
    (1991, 1, 1, 7),
    (1992, 7, 1, 8),
    (1993, 7, 1, 9),
    (1994, 7, 1, 10),
    (1996, 1, 1, 11),
    (1997, 7, 1, 12),
    (1999, 1, 1, 13),
    (2006, 1, 1, 14),
    (2009, 1, 1, 15),
    (2012, 7, 1, 16),
    (2015, 7, 1, 17),
    (2017, 1, 1, 18),
)
_LEAP_EPOCHS = tuple(((datetime(y, m, d) - GPS0).total_seconds() + n, n) for y, m, d, n in _LEAPS)


def leap_offset(seconds):
    """GPST minus UTC in seconds, after the GPS epoch."""
    return next((n for epoch, n in reversed(_LEAP_EPOCHS) if seconds >= epoch), 0)


@dataclass(frozen=True)
class Eph:
    prn: int
    toc_abs: int
    af0: float
    af1: float
    af2: float
    iode: int
    crs: float
    dn: float
    m0: float
    cuc: float
    e: float
    cus: float
    root: float
    toe: int
    cic: float
    node: float
    cis: float
    i0: float
    crc: float
    w: float
    node_rate: float
    idot: float
    l2: int
    week: int
    l2p: int
    ura: float
    health: int
    tgd: float
    iodc: int
    tx: float
    fit: float
    line: int

    @property
    def toe_abs(self):
        return self.week * WEEK + self.toe

    @property
    def tx_abs(self):
        # RINEX 2.11 表 A4 注 **，发送时相对于 TOE 所在周，允许负值。
        return self.week * WEEK + self.tx

    def rejection(self, start, end):
        if self.health != 0:
            return tr("Unhealthy", "健康字非零")
        if not (
            1 <= self.prn <= 32
            and 0 <= self.iode < 256
            and 0 <= self.iodc < 1024
            and self.iode == (self.iodc & 255)
        ):
            return tr("Invalid PRN or issue of data", "PRN 或期号异常")
        if not (
            0 <= self.e <= 0.03
            and 2530 <= self.root < 8192
            and 0 <= self.toe < WEEK
            and self.toe % 16 == self.toc_abs % 16 == 0
        ):
            return tr("Inconsistent orbit or epoch", "轨道参数或参考时刻异常")
        if not (0 <= self.ura <= 6144 and self.fit in (0, 4, 6, 8, 14, 26, 50, 74, 98)):
            return tr("Unsupported accuracy or fit interval", "精度或拟合区间不支持")
        if self.tx_abs > start - 0.12:
            return tr("Not yet broadcast at the start", "仿真起点尚未播发")
        # 保守地同时约束 toe 和 toc，缺失拟合标志时只允许 ±2 h。
        half = (self.fit or 4) * 1800
        if any(
            start - 0.12 < epoch - half or end > epoch + half
            for epoch in (self.toe_abs, self.toc_abs)
        ):
            return tr("Outside fit interval", "未覆盖整段时间")
        return ""


@dataclass
class Nav:
    records: list
    ion: tuple
    utc: tuple
    leap: int | None
    version: float

    def select(self, start, end):
        by_prn = {}
        for e in self.records:
            if 1 <= e.prn <= 32 and e.tx_abs <= start - 0.12:
                by_prn.setdefault(e.prn, []).append(e)
        selected = {}
        reason = {}
        for prn in range(1, 33):
            found = sorted(by_prn.get(prn, ()), key=lambda e: (e.tx_abs, e.toc_abs), reverse=True)
            if not found:
                reason[prn] = tr("No record broadcast yet", "无已播发记录")
                continue
            # 不回退到健康标记变坏之前的旧记录。
            e = found[0]
            why = e.rejection(start, end)
            if why:
                reason[prn] = why
            else:
                selected[prn] = e
        if not selected:
            first = min(x.toc_abs for x in self.records)
            last = max(x.toc_abs for x in self.records)
            raise ValueError(
                tr(
                    f"No healthy broadcast ephemeris covers this interval. File toc spans {calendar(first)} to {calendar(last)} GPST.",
                    f"没有健康且能覆盖整个时段的已播发星历。文件 toc 范围为 {calendar(first)} 至 {calendar(last)} GPST。",
                )
            )
        return selected, reason


def _float(text):
    v = float(text.replace("D", "E").replace("d", "e"))
    if not math.isfinite(v):
        raise ValueError(tr("Nonfinite value", "发现非有限数"))
    return v


def read_nav(path):
    p = Path(path)
    if not p.is_file():
        raise ValueError(tr(f"Missing navigation file at {p}", f"找不到星历文件 {p}"))
    lines = p.read_text(encoding="ascii", errors="replace").splitlines()
    if not lines or "RINEX VERSION / TYPE" not in lines[0] or lines[0][20:21] != "N":
        raise ValueError(
            tr(
                "Select a RINEX 2.x GPS navigation file (.yyN).",
                "请选择 RINEX 2.x GPS 导航文件（.yyN），不能使用观测文件。",
            )
        )
    version = _float(lines[0][:9])
    if not 2 <= version < 3:
        raise ValueError(
            tr(
                "Expected RINEX 2.x GPS NAV. Check the version.",
                "当前支持 RINEX 2.x GPS NAV，请核对文件版本。",
            )
        )
    alpha = beta = utc = ()
    leap = None
    for pos, line in enumerate(lines):  # noqa: B007 - first data row follows this header
        label = line[60:].strip()
        if label == "END OF HEADER":
            break
        if label in ("ION ALPHA", "ION BETA"):
            fields = tuple(_float(line[j : j + 12]) for j in (2, 14, 26, 38))
            if label == "ION ALPHA":
                alpha = fields
            else:
                beta = fields
        if label.startswith("DELTA-UTC"):
            utc = (_float(line[3:22]), _float(line[22:41]), int(line[41:50]), int(line[50:59]))
        if label == "LEAP SECONDS":
            leap = int(line[:6])
    else:
        raise ValueError(
            tr("RINEX file is missing END OF HEADER.", "星历头不完整，缺少 END OF HEADER。")
        )
    records = []
    i = pos + 1
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        try:
            h = lines[i]
            prn, year, m, day, hour, minute = map(int, h[:17].split())
            year += 1900 if year >= 80 else 2000
            second = _float(h[17:22])
            if not second.is_integer():
                raise ValueError(tr("Expected integer toc", "toc 不是整秒"))
            toc = int((datetime(year, m, day, hour, minute) - GPS0).total_seconds()) + int(second)
            v = [_float(h[j : j + 19]) for j in (22, 41, 60)]
            for row in range(i + 1, i + 7):
                v.extend(_float(lines[row][j : j + 19]) for j in (3, 22, 41, 60))
            v.extend((_float(lines[i + 7][3:22]), _float(lines[i + 7][22:41].strip() or "0")))
            for j in (3, 11, 20, 21, 22, 24, 26):
                if not v[j].is_integer():
                    raise ValueError(
                        tr("Expected integer issue, epoch or flag", "期号、参考时间或标志不是整数")
                    )
                v[j] = int(v[j])
            records.append(Eph(prn, toc, *v, i + 1))
        except (ValueError, IndexError, OverflowError) as exc:
            raise ValueError(
                tr(
                    f"Invalid GPS record at {p.name} line {i + 1}, {exc}",
                    f"{p.name} 第 {i + 1} 行开始的 GPS 记录无效，{exc}",
                )
            ) from exc
        i += 8
    if not records:
        raise ValueError(tr("The file contains no GPS ephemerides.", "文件中没有 GPS 广播星历。"))
    return Nav(records, alpha + beta if alpha and beta else (), utc, leap, version)
