"""Check the bundled receiver records or a new Pocket SDR replay of a preset."""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np

from audit_results import (
    ARCHIVE,
    CASES,
    EXAMPLES,
    FILES,
    audit,
    evidence,
    load,
    require,
    sha,
    summarize,
)
from checks.replay import OPTIONS, receiver_args
from gpsl1.lnav import subframe
from gpsl1.rinex import GPS0, WEEK
from gpsl1.scene import Scene, Settings


def compare_ephemeris(e, line):
    """Recover broadcast integers from the physical units in the receiver cache."""
    row = line.split(",")
    require(len(row) == 31 and row[0] == f"G{e.prn:02}", "Unexpected GPS cache fields")
    offset = int((GPS0 - datetime(1970, 1, 1)).total_seconds())
    ura = int(
        np.searchsorted(
            [2.4, 3.4, 4.85, 6.85, 9.65, 13.65, 24, 48, 96, 192, 384, 768, 1536, 3072, 6144], e.ura
        )
    )
    expected = [e.iode, e.iodc, ura, e.health, offset + e.toe_abs, offset + e.toc_abs, e.l2, e.l2p]
    require(
        list(map(int, row[1:7] + row[29:31])) == expected and e.health == 0,
        f"{row[0]}: ephemeris metadata differs",
    )
    # IS-GPS-200, Tables 20-I and 20-III. The cache stores A rather than sqrt(A).
    names = "sqrtA e i0 OMEGA0 omega M0 delta_n OMEGAdot IDOT Crc Crs Cuc Cus Cic Cis toe fit af0 af1 af2 TGD".split()
    scale = np.exp2(
        [
            -19.0,
            -33,
            -31,
            -31,
            -31,
            -31,
            -43,
            -43,
            -43,
            -5,
            -5,
            -29,
            -29,
            -29,
            -29,
            4,
            0,
            -31,
            -43,
            -55,
            -31,
        ]
    )
    scale[2:9] *= np.pi
    fields = np.array(
        [
            e.root,
            e.e,
            e.i0,
            e.node,
            e.w,
            e.m0,
            e.dn,
            e.node_rate,
            e.idot,
            e.crc,
            e.crs,
            e.cuc,
            e.cus,
            e.cic,
            e.cis,
            e.toe,
            e.fit or 4,
            e.af0,
            e.af1,
            e.af2,
            e.tgd,
        ]
    )
    received = np.array(row[8:29], dtype=float)
    require(received[0] > 0, "Nonpositive orbit size")
    received[0] = np.sqrt(received[0])
    ok = np.abs(received / scale - np.rint(fields / scale)) < 1e-4
    wrong = [k for k, valid in zip(names, ok, strict=True) if not valid]
    require(not wrong, f"{row[0]}: differing fields {wrong}")


def compare_nav(scene, records, ephemerides):
    """Match the 240 decoded data bits in each full $NAV record, without parity."""
    stars = {e.prn: e for e in scene.stars}
    require(sorted(int(r[1:3]) for r in ephemerides) == sorted(stars), "Wrong ephemeris set")
    for row in ephemerides:
        compare_ephemeris(stars[int(row[1:3])], row)
    seen = set()
    delays = []
    for row in records:
        if not row.startswith("$NAV,"):
            continue
        f = row.split(",")
        require(
            len(f) == 8 and f[3] == "L1CA" and f[6] == "240" and re.fullmatch("[0-9A-F]{60}", f[7]),
            "Malformed NAV",
        )
        prn = int(f[2][1:])
        require(prn in stars and int(f[4]) == prn, "Unexpected PRN")
        data = f"{int(f[7], 16):0240b}"
        how = int(data[24:41], 2)
        sf = int(data[43:46], 2)
        require(1 <= sf <= 5 and how < 100800, "Invalid subframe ID or handover word")
        frame = scene.week * WEEK + (how * 6 - 6) % WEEK
        rx = scene.start + float(f[1])
        frame += round((rx - frame) / WEEK) * WEEK
        delay = round(rx - (frame + 6), 3)
        require(
            0 < delay < 0.2 and 0 <= float(f[1]) <= scene.cfg.seconds, "Unexpected subframe time"
        )
        require((prn, frame) not in seen, "Duplicate subframe")
        raw = subframe(stars[prn], frame, scene.pages).reshape(10, 30)
        decoded = raw[:, :24].copy()
        decoded[1:] ^= raw[:-1, -1, None]
        packed = np.packbits(decoded).tobytes().hex().upper()
        require(packed == f[7], f"{f[2]} at {f[1]} s: navigation data differs")
        seen.add((prn, frame))
        delays.append(delay)
    require({p for p, _ in seen} == set(stars), "Missing decoded navigation data")
    return dict(
        decoded_subframes=len(seen),
        matched_ephemerides=len(ephemerides),
        delay_range_s=[min(delays), max(delays)],
    )


def extract(receiver):
    # Split on '$' as a logger may write consecutive records without a newline.
    raw = re.findall(r"\$[^$\r\n]+", load(receiver / "receiver.log"))
    records = [
        s
        for s in raw
        if s.startswith(("$POS,", "$NAV,"))
        or (s.startswith("$LOG,") and ("ERROR" in s or "LOST" in s))
    ]
    nmea = load(receiver / "solution.nmea").splitlines()
    ephemerides = [
        s for s in load(receiver / ".pocket_navdata.csv").splitlines() if re.match(r"^G\d\d,", s)
    ]
    return records, nmea, ephemerides


def check_input(case, source, replay):
    cfg = Settings.load(case)
    actual = Settings.load(source / "config.json")
    for key, v in asdict(cfg).items():
        if key not in ("output", "name"):
            require(getattr(actual, key) == v, f"Preset differs in {key}")
    run = json.loads(load(source / "run.json"))
    launch = json.loads(load(replay / "launch.json"))
    require(
        run["status"] == "complete"
        and launch["status"] == "completed"
        and launch["returncode"] == 0,
        "Incomplete run",
    )
    require(sha(source / "config.json") == run["config_sha256"], "Run configuration changed")
    require(launch["initial_files"] == ["input.iq", "options.conf"], "Unexpected initial files")
    require(launch["arguments"] == receiver_args(cfg.fs_mhz), "Wrong receiver parameters")
    require(
        (replay / "receiver" / "options.conf").read_bytes() == OPTIONS, "Wrong receiver options"
    )
    require(
        run["format"] == "INT8X2" and run["order"] == "I,Q" and run["fs_hz"] == cfg.fs,
        "Unexpected sample format",
    )
    require(
        (source / "signal.iq").stat().st_size == launch["input_bytes"] == cfg.byte_count,
        "Wrong byte count",
    )
    require(
        sha(source / "signal.iq")
        == launch["input_sha256"]
        == launch["input_sha256_after"]
        == run["signal_sha256"],
        "I/Q files differ",
    )
    require(sha(EXAMPLES / "brdc1560.25n") == run["nav_sha256"], "Navigation data changed")
    if case == "motion":
        require(sha(EXAMPLES / "motion.csv") == run["track_sha256"], "Track changed")
    required = {"receiver.log", "solution.nmea", "options.conf"}
    require(required <= launch["files"].keys(), "Missing receiver hashes")
    for name in required | {".pocket_navdata.csv"}:
        if name in launch["files"]:
            require(
                sha(replay / "receiver" / name) == launch["files"][name], f"Changed file {name}"
            )
    return run, launch


def check_run(case, source, replay, save=None):
    run, launch = check_input(case, source, replay)
    cfg = Settings.load(case)
    scene = Scene(cfg)
    prns = sorted(e.prn for e in scene.stars)
    require(prns == run["prns"], "Inconsistent satellite selection")
    records, nmea, ephemerides = extract(replay / "receiver")
    data = (records, nmea, ephemerides)
    examples = [f"{case}.json", "brdc1560.25n"] + (["motion.csv"] if case == "motion" else [])
    texts = {name: "\n".join(rows) + "\n" for name, rows in zip(FILES, data, strict=True)}
    summary = dict(
        case=case,
        prns=prns,
        input_bytes=launch["input_bytes"],
        signal_sha256=run["signal_sha256"],
        receiver_sha256=launch["binary_sha256"],
        arguments=launch["arguments"],
        examples_sha256={f: sha(EXAMPLES / f) for f in examples},
        evidence_sha256={
            f: hashlib.sha256(s.encode("ascii")).hexdigest() for f, s in texts.items()
        },
        position=summarize(asdict(cfg), prns, records, nmea),
        navigation=compare_nav(scene, records, ephemerides),
    )
    if save:
        # This is an export of a user's own run. Never publish unreviewed logs.
        save.mkdir(parents=True, exist_ok=False)
        for f, text in texts.items():
            (save / f).write_text(text, encoding="ascii", newline="\n")
        (save / "summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    return summary


def check_archive(case):
    audit(case)
    meta = json.loads(load(ARCHIVE / case / "summary.json"))
    scene = Scene(Settings.load(case))
    records, _, eph = evidence(ARCHIVE / case)
    require(meta["prns"] == sorted(e.prn for e in scene.stars), "Wrong simulated PRNs")
    require(
        meta["input_bytes"] == scene.cfg.byte_count
        and meta["arguments"] == receiver_args(scene.cfg.fs_mhz),
        "Replay metadata differs",
    )
    require(compare_nav(scene, records, eph) == meta["navigation"], "Navigation summary differs")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", choices=CASES)
    parser.add_argument("--run", type=Path, help="generator output directory")
    parser.add_argument("--replay", type=Path, help="directory containing launch.json")
    parser.add_argument("--save", type=Path, help="new directory for the compact evidence")
    args = parser.parse_args(argv)
    if (args.run or args.replay or args.save) and not (args.case and args.run and args.replay):
        parser.error("New runs require a case, --run and --replay")
    try:
        for case in [args.case] if args.case else CASES:
            if args.run:
                print(json.dumps(check_run(case, args.run, args.replay, args.save), indent=2))
            else:
                meta = check_archive(case)
                nav = meta["navigation"]
                print(
                    f"{case:8} {meta['position']['fixes']} fixes, {nav['decoded_subframes']} decoded subframes, {nav['matched_ephemerides']} ephemerides"
                )
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
