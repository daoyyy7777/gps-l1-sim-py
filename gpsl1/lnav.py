"""IS-GPS-200N C/A 码、50 bit/s LNAV 组帧与链式奇偶校验。"""

import math
from bisect import bisect_left
from functools import lru_cache

import numpy as np

from .i18n import tr
from .rinex import WEEK

# 表 3-Ia 按 PRN 顺序列出 G2 延迟。使用整周期移位，避免依赖接收机码表。
G2_DELAY = (
    5,
    6,
    7,
    8,
    17,
    18,
    139,
    140,
    141,
    251,
    252,
    254,
    255,
    256,
    257,
    258,
    469,
    470,
    471,
    472,
    473,
    474,
    509,
    512,
    513,
    514,
    515,
    516,
    859,
    860,
    861,
    862,
)


def sequence(taps):
    register = [1] * 10
    out = []
    for _ in range(1023):
        out.append(register[-1])
        new = sum(register[k - 1] for k in taps) % 2
        register = [new] + register[:-1]
    if register != [1] * 10:
        raise ArithmeticError(tr("Unexpected C/A register period", "C/A 寄存器周期不正确"))
    return np.array(out, dtype=np.int8)


@lru_cache(maxsize=32)
def ca(prn):
    if not 1 <= prn <= 32:
        raise ValueError(tr("PRN must be between 1 and 32.", "PRN 必须在 1～32。"))
    a = sequence([3, 10])
    b = sequence([2, 3, 6, 8, 9, 10])
    return 1 - 2 * (a ^ np.roll(b, G2_DELAY[prn - 1]))


# 表 20-XIV，首列指明上一字 D29* 或 D30*，其余为当前原始信息位 d1…d24。
CHECK = (
    (29, 1, 2, 3, 5, 6, 10, 11, 12, 13, 14, 17, 18, 20, 23),
    (30, 2, 3, 4, 6, 7, 11, 12, 13, 14, 15, 18, 19, 21, 24),
    (29, 1, 3, 4, 5, 7, 8, 12, 13, 14, 15, 16, 19, 20, 22),
    (30, 2, 4, 5, 6, 8, 9, 13, 14, 15, 16, 17, 20, 21, 23),
    (30, 1, 3, 5, 6, 7, 9, 10, 14, 15, 16, 17, 18, 21, 22, 24),
    (29, 3, 5, 6, 8, 9, 10, 11, 13, 15, 19, 22, 23, 24),
)
MASK = [(30 - i, sum(1 << (24 - x) for x in xs)) for i, *xs in CHECK]
URA_LIMIT = (2.4, 3.4, 4.85, 6.85, 9.65, 13.65, 24, 48, 96, 192, 384, 768, 1536, 3072, 6144)


def encode_word(data, previous, terminate=False):
    """先按未反转的 24 位求校验，再根据前一字的 D30* 处理信息位。"""
    for suffix in range(4 if terminate else 1):
        raw = (data & ~3) | suffix if terminate else data
        parity = 0
        for shift, mask in MASK:
            parity = (parity << 1) | (((previous >> shift) ^ (raw & mask).bit_count()) & 1)
        if terminate and parity & 3:
            continue
        sent = raw ^ (0xFFFFFF if previous & 1 else 0)
        return (sent << 6) | parity
    raise ArithmeticError(
        tr(
            "Could not terminate the LNAV word with D29 and D30 zero.",
            "找不到使 D29、D30 同为零的非信息位。",
        )
    )


def bits(value, width, power=0, signed=False):
    """按 LSB=2^power 量化，拒绝位域溢出。"""
    n = round(float(value) * 2.0 ** (-power))
    lim = 1 << (width - int(signed))
    if n >= lim or n < (-lim if signed else 0):
        raise ValueError(
            tr(
                f"LNAV field overflow, value {value}, width {width}, LSB = 2^{power}.",
                f"电文字段超出范围，值 {value}，位宽 {width}，LSB=2^{power}。",
            )
        )
    return format(n & ((1 << width) - 1), f"0{width}b")


def signed(value, width, power=0):
    return bits(value, width, power, True)


def orbital_body(e, week, sf):
    """图 20-1 前 3 张，不包含 TLM、HOW、校验位。跨字字段按位连续连接。"""
    pi = math.pi
    if sf == 1:
        return (
            bits(week % 1024, 10)
            + bits(e.l2, 2)
            + bits(bisect_left(URA_LIMIT, e.ura), 4)
            + bits(e.health, 6)
            + bits(e.iodc >> 8, 2)
            + bits(e.l2p, 1)
            + "0" * 87
            + signed(e.tgd, 8, -31)
            + bits(e.iodc % 256, 8)
            + bits(e.toc_abs % WEEK, 16, 4)
            + signed(e.af2, 8, -55)
            + signed(e.af1, 16, -43)
            + signed(e.af0, 22, -31)
        )
    if sf == 2:
        return (
            bits(e.iode, 8)
            + signed(e.crs, 16, -5)
            + signed(e.dn / pi, 16, -43)
            + signed(e.m0 / pi, 32, -31)
            + signed(e.cuc, 16, -29)
            + bits(e.e, 32, -33)
            + signed(e.cus, 16, -29)
            + bits(e.root, 32, -19)
            + bits(e.toe, 16, 4)
            + bits(e.fit > 4, 1)
            + "11111"
        )  # 未提供有效 NMCT
    if sf == 3:
        return (
            signed(e.cic, 16, -29)
            + signed(e.node / pi, 32, -31)
            + signed(e.cis, 16, -29)
            + signed(e.i0 / pi, 32, -31)
            + signed(e.crc, 16, -5)
            + signed(e.w / pi, 32, -31)
            + signed(e.node_rate / pi, 24, -43)
            + bits(e.iode, 8)
            + signed(e.idot / pi, 14, -43)
        )
    raise ValueError(
        tr(
            "Only subframes 1–3 contain the current clock and ephemeris.",
            "仅子帧 1～3 含当前卫星的时钟和星历。",
        )
    )


def subframe(e, second, pages):
    """second 是首比特对应卫星时的绝对秒（6 的倍数）。"""
    if second % 6:
        raise ValueError(
            tr("A subframe must start on a 6 s boundary.", "子帧必须从 6 s 边界开始。")
        )
    week, sow = divmod(second, WEEK)
    sf = (sow // 6) % 5 + 1
    page = (sow // 30) % 25 + 1
    head = "10001011" + "0" * 16
    how = bits((sow // 6 + 1) % 100800, 17) + "01" + bits(sf, 3) + "00"
    body = orbital_body(e, week, sf) if sf <= 3 else pages.body(sf, page, week)
    if len(body) != 190:
        raise ValueError(
            tr(
                f"Invalid payload length {len(body)} for subframe {sf}.",
                f"子帧 {sf} 负载长度 {len(body)} 不正确。",
            )
        )
    payload = head + how + body + "00"
    prev = 0
    out = []
    for i in range(10):
        prev = encode_word(int(payload[i * 24 : i * 24 + 24], 2), prev, i in (1, 9))
        out.extend((prev >> k) & 1 for k in range(29, -1, -1))
    return np.array(out, np.int8)


def data_stream(e, base, until, pages):
    return 1 - 2 * np.concatenate([subframe(e, s, pages) for s in range(base, until, 6)])
