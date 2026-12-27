"""在项目根目录执行 python -m unittest discover -v。"""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from checks.reference import evaluate
from gpsl1 import EXAMPLES, PACKAGE
from gpsl1.lnav import ca, subframe
from gpsl1.physics import Track, ecef, enu_basis, geodetic, geometry, paths, satellite
from gpsl1.rinex import OMEGA, WEEK, C, gpst, leap_offset, read_nav
from gpsl1.sampling import Synth
from gpsl1.scene import Scene, Settings
from gpsl1.storage import Cancelled, generate

PRN_OCTAL = (
    "1440 1620 1710 1744 1133 1455 1131 1454 1626 1504 1642 1750 1764 1772 1775 1776 "
    "1156 1467 1633 1715 1746 1763 1063 1706 1743 1761 1770 1774 1127 1453 1625 1712"
).split()
TAPS = [
    (2, 6),
    (3, 7),
    (4, 8),
    (5, 9),
    (1, 9),
    (2, 10),
    (1, 8),
    (2, 9),
    (3, 10),
    (2, 3),
    (3, 4),
    (5, 6),
    (6, 7),
    (7, 8),
    (8, 9),
    (9, 10),
    (1, 4),
    (2, 5),
    (3, 6),
    (4, 7),
    (5, 8),
    (6, 9),
    (1, 3),
    (4, 6),
    (5, 7),
    (6, 8),
    (7, 9),
    (8, 10),
    (1, 6),
    (2, 7),
    (3, 8),
    (4, 9),
]
# 表 20-XIV 改写为每个数据位影响的 6 位校验列，用于逐字复核。
COLUMNS = bytes.fromhex("2a 34 3b 1c 2f 37 1a 0d 07 23 31 38 3d 3e 1f 0e 26 32 19 2c 16 0b 25 13")


def recover(transmitted):
    data = []
    a = b = 0
    for i, word in enumerate(transmitted.reshape(10, 30)):
        d = word[:24] ^ b
        check = (0x29 if a else 0) ^ (0x16 if b else 0)
        for bit, column in zip(d, COLUMNS, strict=True):
            if bit:
                check ^= column
        if check != int("".join(map(str, word[24:])), 2):
            raise ValueError(f"字 {i + 1} 校验失败")
        a, b = word[-2:]
        if i in (1, 9) and (a or b):
            raise ValueError("终止位错误")
        data.append("".join(map(str, d)))
    return "".join(data)


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = Scene(Settings())
        cls.e = cls.a.stars[0]

    def test_input_hash(self):
        import hashlib

        files = {
            "brdc1560.25n": "f9c8ee181adc3e722a00a685b1500663722bf155679b6ba10147e1ead79ee45d",
            "brdc1550.25n": "0588d9ae4b4889d6a0d0523c07fadb18747dc00b45095776857ec97929bb01cb",
            "brdc1000.08n": "debd3569fc5220c8db9a46f3c6c027daf56480fabc288268ccf7bd6f6d049b9a",
            "motion.csv": "4718b051a456a81c9afb8bf3ee916dccb6f24a3a22b980add6852e16e1210b4a",
        }
        for name, ref in files.items():
            p = EXAMPLES / name
            if not p.is_file():
                p = Path(__file__).parent / "data" / name
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), ref)

    def test_32_codes_complete_period(self):
        x = y = 1023
        q = []
        for _ in range(1023):
            q.append(
                [1 - 2 * ((x >> 9) ^ ((y >> (a - 1)) & 1) ^ ((y >> (b - 1)) & 1)) for a, b in TAPS]
            )
            x = ((x << 1) & 1023) | ((x & 0b1000000100).bit_count() % 2)
            y = ((y << 1) & 1023) | ((y & 0b1110100110).bit_count() % 2)
        self.assertEqual((x, y), (1023, 1023))
        for prn, code in enumerate(np.array(q).T, 1):
            np.testing.assert_array_equal(ca(prn), code)
            self.assertEqual(
                int("".join(str(int(t < 0)) for t in code[:10]), 2), int(PRN_OCTAL[prn - 1], 8)
            )
            r = np.round(np.fft.ifft(abs(np.fft.fft(code)) ** 2).real)
            self.assertEqual(r[0], 1023)
            self.assertLessEqual(max(abs(r[1:])), 65)

    def test_whole_message_and_week(self):
        start = self.a.origin // WEEK * WEEK
        for i in range(-1, 125):
            t = start + i * 6
            data = recover(subframe(self.e, t, self.a.pages))
            self.assertEqual(data[:8], "10001011")
            self.assertEqual(int(data[24:41], 2), (i + 1) % 100800)
            self.assertEqual(int(data[43:46], 2), i % 5 + 1)
            if i % 5 == 0:
                self.assertEqual(int(data[48:58], 2), self.a.week % 1024)
            if i % 5 == 1:
                self.assertEqual(int(data[48:56], 2), self.e.iode)
                self.assertAlmostEqual(int(data[184:216], 2) / 2**19, self.e.root, places=6)
            if i % 5 == 2:
                self.assertEqual(int(data[216:224], 2), self.e.iode)
        damaged = subframe(self.e, start, self.a.pages)
        for i in range(300):
            copy = damaged.copy()
            copy[i] ^= 1
            with self.assertRaises(ValueError):
                recover(copy)

    def test_rinex_time_health_crossday(self):
        folder = Path(__file__).parent / "data"
        for fn, count in [("brdc1560.25n", 470), ("brdc1550.25n", 472), ("brdc1000.08n", 431)]:
            self.assertEqual(
                len(read_nav((EXAMPLES if "1560" in fn else folder) / fn).records), count
            )
        self.assertEqual(self.a.week, 2369)
        self.assertEqual(self.a.sow, 423500)
        self.assertEqual(leap_offset(self.a.origin), 18)
        self.assertEqual(leap_offset(gpst("2008-04-09 21:00:00")[0]), 14)
        t = gpst("2025-06-04 23:59:50")[0]
        a = read_nav(folder / "brdc1550.25n").select(t, t + 30)[0]
        b = read_nav(EXAMPLES / "brdc1560.25n").select(t, t + 30)[0]
        ids = set(a) & set(b)
        self.assertGreaterEqual(len(ids), 25)
        for n in ids:
            self.assertEqual(a[n].iode, b[n].iode)
            self.assertLess(
                np.linalg.norm(satellite(a[n], t, 12.0)[0] - satellite(b[n], t, 12.0)[0]), 0.001
            )
        self.assertNotIn(21, self.a.selected)
        self.assertTrue(replace(self.e, health=1).rejection(self.a.start, self.a.start + 120))
        self.assertTrue(replace(self.e, iodc=1).rejection(self.a.start, self.a.start + 120))
        self.assertTrue(replace(self.e, tx=423600).rejection(self.a.start, self.a.start + 120))
        with self.assertRaises(ValueError):
            Scene(Settings(start="2026-12-17 00:00:00"))

    def test_wgs84_and_sign(self):
        for llh in ([89.99999, -178, -6], [0, 0, 0], [-23, 150, 1212], [23.1, 113.3, 42]):
            pos = ecef(llh)
            np.testing.assert_allclose(geodetic(pos), llh, rtol=0, atol=1e-7)
            np.testing.assert_allclose(enu_basis(llh) @ enu_basis(llh).T, np.eye(3), atol=1e-14)
        self.assertLess(geometry([[1, 0, 0]] * 5)[0], 4)
        s = self.a
        xyz = s.track([0.0])
        for e in s.stars:
            v = paths(e, s.origin, np.array([0.0]), xyz, geodetic(xyz), None)
            sat = satellite(e, s.origin, -v.delay)[0][0]
            term = OMEGA / C * (sat[0] * xyz[0, 1] - sat[1] * xyz[0, 0])
            self.assertLess(abs(v.geo[0] - np.linalg.norm(sat - xyz[0]) - term), 0.0003)
            self.assertLess(abs(v.code[0] - v.carrier[0] - C * e.tgd), 1e-7)
            for k in (0.0, 0.001, 30.0, 119.999):
                p = paths(e, s.origin, np.array([k]), xyz, geodetic(xyz), s.ion)
                ref = evaluate(e, s.origin, k, s.track.start, xyz[0], s.ion)
                np.testing.assert_allclose([p.code[0], p.carrier[0]], ref, rtol=0, atol=5e-7)

    def test_split_seed_and_short_tail(self):
        s = Scene(Settings(seconds=0.115, start="2025-06-05 21:38:20.809"))
        out = Synth(s).block(0, 115)
        g = Synth(s)
        np.testing.assert_array_equal(out, np.vstack((g.block(0, 50), g.block(50, 115))))
        s2 = Scene(replace(s.cfg, seed=s.cfg.seed + 1))
        self.assertFalse(np.array_equal(out, Synth(s2).block(0, 115)))
        self.assertEqual(out.nbytes, s.cfg.byte_count)
        self.assertLess((np.abs(out) >= 127).mean(), 1e-4)

    def test_bad_data(self):
        for cfg in [
            Settings(seconds=-1),
            Settings(lat=100),
            Settings(seconds=float("nan")),
            Settings(start="2025-01-01 02:00:00Z"),
            Settings(name=".."),
            Settings(mode="motion"),
            Settings(output=str(PACKAGE)),
            Settings(fs_mhz=9),
        ]:
            with self.assertRaises(ValueError):
                Scene(cfg)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.csv"
            for text in ["0,1,2,3\n0,1,2,3\n", "0,1,2,3\n2,1,2,3\n", "0,1,2,nan\n5,1,2,3\n"]:
                p.write_text("t_s,lat_deg,lon_deg,h_m\n" + text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    Track(None, p, 4)

    def test_cancel_retry(self):
        with tempfile.TemporaryDirectory() as td:
            s = Scene(Settings(seconds=0.05, output=td, name="test"))
            with self.assertRaises(Cancelled):
                generate(s, cancel=lambda: True)
            self.assertFalse((s.cfg.target / "signal.iq").exists())
            second = generate(s)
            self.assertNotEqual(second, s.cfg.target)
            self.assertEqual((second / "signal.iq").stat().st_size, s.cfg.byte_count)
            self.assertEqual(list(Path(td).rglob("*.part")), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
