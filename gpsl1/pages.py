"""LNAV 子帧 4、5。公开 RINEX 不包含原始 25 页，以下用仿真辅助页。"""

import math

import numpy as np

from .i18n import tr
from .lnav import bits, signed
from .physics import ION_SCALES
from .rinex import MU, OMEGA, WEEK, leap_offset

SF4 = (
    57,
    25,
    26,
    27,
    28,
    57,
    29,
    30,
    31,
    32,
    57,
    62,
    52,
    53,
    54,
    57,
    55,
    56,
    58,
    59,
    57,
    60,
    61,
    62,
    63,
)


def angle(x):
    """弧度折回 [−1,1) 半周。"""
    return (x / math.pi + 1.0) % 2.0 - 1.0


class PageSet:
    def __init__(self, nav, records, start):
        self.records = records
        self.week = start // WEEK
        self.toa = min(147, round((start % WEEK) / 4096)) * 4096
        self.leap = leap_offset(start)
        if nav.leap is not None and nav.leap != self.leap:
            raise ValueError(
                tr(
                    "RINEX leap seconds disagree with the IERS table. Check the date or update the table.",
                    "RINEX 头中的闰秒与本地 IERS 表不一致，请核实日期或更新闰秒表。",
                )
            )
        self.utc = nav.utc or (0.0, 0.0, self.toa, self.week)
        self.ion = np.rint(np.array(nav.ion or (0.0,) * 8) / ION_SCALES) * ION_SCALES
        self.has_ion = bool(nav.ion)

    def almanac(self, prn):
        if prn not in self.records:
            return "01" + "000000" + "10" * 91  # 空缺星位有正常链式校验
        e = self.records[prn]
        tref = self.week * WEEK + self.toa
        dt = tref - e.toe_abs
        tc = tref - e.toc_abs
        # 在同一个 toa 重新定相，量化成表 20-VI 的短字段，不当作官方历书。
        inc = (e.i0 + e.idot * dt) / math.pi - 0.3
        node = e.node + e.node_rate * dt - OMEGA * (self.week - e.week) * WEEK
        m = e.m0 + (math.sqrt(MU / e.root**6) + e.dn) * dt
        a0 = signed(e.af0 + tc * (e.af1 + tc * e.af2), 11, -20)
        a1 = signed(e.af1 + 2 * tc * e.af2, 11, -38)
        return (
            "01"
            + bits(prn, 6)
            + bits(e.e, 16, -21)
            + bits(self.toa, 8, 12)
            + signed(inc, 16, -19)
            + signed(e.node_rate / math.pi, 16, -38)
            + "0" * 8
            + bits(e.root, 24, -11)
            + signed(angle(node), 24, -23)
            + signed(angle(e.w), 24, -23)
            + signed(angle(m), 24, -23)
            + a0[:8]
            + a1
            + a0[8:]
        )

    def health(self, lo, hi):
        return "".join("000000" if p in self.records else "111111" for p in range(lo, hi + 1))

    def body(self, sf, page, week):
        sid = SF4[page - 1] if sf == 4 else (page if page < 25 else 51)
        if sid <= 32:
            return self.almanac(sid)
        payload = "01" + bits(sid, 6)
        if sf == 5 and page == 25:
            payload += bits(self.toa, 8, 12) + bits(self.week % 256, 8) + self.health(1, 24)
        elif page == 25:
            # 假设 HOW A-S=1，未提供卫星配置，按 000；空缺用全 1 健康字。
            payload += "1000" * 32 + "00" + self.health(25, 32)
        elif page == 18:
            a0, a1, tot, wnt = self.utc
            payload += "".join(signed(v / q, 8) for v, q in zip(self.ion, ION_SCALES, strict=True))
            payload += (
                signed(a1, 24, -50) + signed(a0, 32, -30) + bits(tot, 8, 12) + bits(wnt % 256, 8)
            )
            # 短场景无闰秒切换，当前和预报偏差相同。
            payload += (
                signed(self.leap, 8) + bits(week % 256, 8) + bits(7, 8) + signed(self.leap, 8)
            )
        elif page == 13:
            payload += "10" + "100000" * 30  # AI=10，无 NMCT
        elif page == 17:
            payload += "".join(bits(b, 8) for b in b"OFFLINE L1 CA TEST".ljust(22))
        return payload.ljust(190, "0")
