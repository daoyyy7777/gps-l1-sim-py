"""Portable entry points, archive integrity and validation failure modes."""

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from audit_results import ARCHIVE, CASES, audit, evidence, read_nmea, sha, summarize
from checks.replay import receiver_args, replay
from checks.validate import check_archive, compare_ephemeris, compare_nav
from gpsl1 import EXAMPLES
from gpsl1.__main__ import main
from gpsl1.scene import Scene, Settings, locate


class PortableUse(unittest.TestCase):
    def test_cli_preview_read_only(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "will not be created"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = main(["short", "--json", "--preview", "--output", str(output)])
            data = json.loads(stdout.getvalue())
            self.assertEqual(result, 0)
            self.assertEqual(data["bytes"], 48000000)
            self.assertEqual((data["rank"], len(data["satellites"])), (4, 10))
            self.assertFalse(output.exists())

    def test_cli_custom_run(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            cfg = replace(Settings.load("short"), seconds=0.011, fs_mhz=4)
            cfg.save(folder / "example.json")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
                result = main(
                    [str(folder / "example.json"), "--json", "--output", work, "--name", "demo"]
                )
            data = json.loads(stdout.getvalue())
            self.assertEqual(result, 0)
            self.assertEqual(data["bytes"], 88000)
            self.assertEqual(Path(data["path"]), folder.resolve() / "demo")
            self.assertEqual(sha(folder / "demo" / "signal.iq"), data["sha256"])
            self.assertEqual(Settings.load(folder / "demo" / "config.json").seconds, 0.011)

    def test_path_round_trip(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            cfg = replace(Settings.load("motion"), track=str(folder.resolve() / "sample track.csv"))
            cfg.save(folder / "trip.json")
            self.assertEqual(
                json.loads((folder / "trip.json").read_text("utf-8"))["track"], "sample track.csv"
            )
            self.assertEqual(cfg, Settings.load(folder / "trip.json"))
            self.assertEqual(locate(cfg.nav), EXAMPLES / "brdc1560.25n")
            with self.assertRaises(ValueError):
                locate("@demo/../outside")
            with self.assertRaises(ValueError):
                cfg.save(EXAMPLES / "new.json")

    def test_reject_ambiguous_data(self):
        for changed in (
            {"seconds": True},
            {"fs_mhz": 4.75},
            {"seed": -1},
            {"step_ms": 0},
            {"output": "@demo/runs"},
            {"name": "NUL.txt"},
            {"name": "c:/outside"},
            {"name": ".."},
            {"start": "2025-06-05 06:00:00.0015"},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                replace(Settings(), **changed).validate()
        with tempfile.TemporaryDirectory() as work:
            file = Path(work) / "config.json"
            file.write_text(json.dumps({**asdict(Settings()), "fs_hz": 8}), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "fs_hz"):
                Settings.load(file)


class ReceiverEvidence(unittest.TestCase):
    def test_stdlib_audit(self):
        r = [audit(name) for name in CASES]
        self.assertEqual([item["fixes"] for item in r], [91, 91, 92])
        self.assertEqual([item["first_s"] for item in r], [29, 28.98, 28])
        self.assertTrue(all(not item["missing_after_first"] for item in r))
        self.assertEqual(sum(item["nmea_lines"] for item in r), 1585)
        self.assertEqual(sum(r[1]["losses"].values()), 41)
        self.assertEqual(sum(r[2]["parity_errors"].values()), 2)
        self.assertEqual(r[2]["absolute_vertical_m"]["p95"], 4.45385)

    def test_words_and_ephemerides(self):
        counts = [check_archive(c)["navigation"] for c in CASES]
        self.assertEqual(sum(c["decoded_subframes"] for c in counts), 559)
        self.assertEqual(sum(c["matched_ephemerides"] for c in counts), 31)

    def test_detect_corruption(self):
        records, nmea, eph = evidence(ARCHIVE / "static")
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_nmea([nmea[0].replace("GNRMC", "GNRMA")])
        cfg = Settings.load("static")
        s = Scene(cfg)
        prns = [e.prn for e in s.stars]
        with self.assertRaisesRegex(ValueError, "unpaired"):
            summarize(asdict(cfg), prns, records, nmea[5:])
        i = next(i for i, r in enumerate(records) if r.startswith("$NAV,"))
        records[i] = records[i][:-1] + ("0" if records[i][-1] != "0" else "1")
        with self.assertRaisesRegex(ValueError, "navigation data differs"):
            compare_nav(s, records, eph)
        bits = eph[0].split(",")
        bits[9] = "0"
        with self.assertRaisesRegex(ValueError, "differing fields"):
            compare_ephemeris(s.selected[int(bits[0][1:])], ",".join(bits))

    def test_replay_file_interface(self):
        args = receiver_args(8)
        self.assertEqual(args[args.index("-fmt") + 1], "CS8")
        self.assertEqual(args[args.index("-prn") + 1], "1-32")
        self.assertEqual(args[-1], "input.iq")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            with self.assertRaises(FileNotFoundError):
                replay(root / "missing.iq", root / "new", exe=root / "missing_exe")
            self.assertFalse((root / "new").exists())


if __name__ == "__main__":
    unittest.main()
