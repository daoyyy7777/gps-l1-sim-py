"""Recompute the three archived position checks with the standard library.

This script has no simulator, hardware, network or third-party imports. For a
fresh replay or a comparison of the navigation words, see checks.validate.
"""

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta
from functools import reduce
from operator import xor
from pathlib import Path
from statistics import fmean, quantiles

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "gpsl1" / "examples"
ARCHIVE = ROOT / "validation"
CASES = ("static", "motion", "revisit")
FILES = ("receiver.txt", "nmea.txt", "ephemeris.csv")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path):
    return Path(path).read_text(encoding="utf-8-sig")


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def xyz(deg, lon, height):
    """Convert geodetic latitude, longitude and ellipsoid height to WGS 84 ECEF."""
    a = 6378137.0
    b = a * (1 - 1 / 298.257223563)
    lat, lon = math.radians(deg), math.radians(lon)
    den = math.hypot(a * math.cos(lat), b * math.sin(lat))
    radius = (a * a / den + height) * math.cos(lat)
    return radius * math.cos(lon), radius * math.sin(lon), (b * b / den + height) * math.sin(lat)


def curve(values):
    """Natural cubic spline for the supplied trajectory's one-second knots."""
    n = len(values)
    diag, second = [4.0] * n, [0.0] * n
    for i in range(1, n - 1):
        rhs = 6 * ((values[i + 1] - values[i]) - (values[i] - values[i - 1]))
        inv = 1 / diag[i - 1] if i > 1 else 0
        diag[i] -= inv
        second[i] = rhs - inv * second[i - 1]
    for i in range(n - 2, 0, -1):
        second[i] = (second[i] - second[i + 1]) / diag[i]

    def solve(t):
        require(0 <= t <= n - 1, "Time outside reference track")
        j = min(int(t), n - 2)
        u = t - j
        v = 1 - u
        bend = ((v**3 - v) * second[j] + (u**3 - u) * second[j + 1]) / 6
        return values[j] + u * (values[j + 1] - values[j]) + bend

    return solve


def reference(config):
    if config["mode"] == "static":
        fixed = xyz(config["lat"], config["lon"], config["height"])
        return lambda t: fixed
    require(config["track"] == "@demo/motion.csv", "Only the example track is supported")
    rows = list(csv.DictReader(load(EXAMPLES / "motion.csv").splitlines()))
    require([float(r["t_s"]) for r in rows] == list(range(121)), "Unexpected track spacing")
    positions = [xyz(*(float(r[key]) for key in ("lat_deg", "lon_deg", "h_m"))) for r in rows]
    axes = list(map(curve, zip(*positions, strict=True)))
    return lambda t: tuple(f(t) for f in axes)


def enu(ref, obs):
    """Project the difference onto east, north and the ellipsoid normal at ref."""
    x, y, z = ref
    radius = math.hypot(x, y)
    ratio = (1 - 1 / 298.257223563) ** 2
    lat = math.atan2(z, radius * ratio)
    for _ in range(6):
        h = radius / math.cos(lat) - 6378137 / math.hypot(
            math.cos(lat), math.sqrt(ratio) * math.sin(lat)
        )
        lat = math.atan2(z - (1 - ratio) * h * math.sin(lat), radius * ratio)
    dx, dy, dz = (a - b for a, b in zip(obs, ref, strict=True))
    radial = (x * dx + y * dy) / radius
    return (
        (x * dy - y * dx) / radius,
        dz * math.cos(lat) - radial * math.sin(lat),
        radial * math.cos(lat) + dz * math.sin(lat),
    )


def nmea_deg(value, hemisphere):
    d, m = divmod(float(value), 100)
    require(0 <= m < 60 and hemisphere in ("N", "S", "E", "W"), "Invalid NMEA angle")
    return (d + m / 60) * (-1 if hemisphere in ("S", "W") else 1)


def read_nmea(lines):
    groups = []
    for line in lines:
        require(line.startswith("$") and line[-3:-2] == "*", "Invalid NMEA line")
        body, cs = line[1:].split("*")
        require(reduce(xor, body.encode("ascii")) == int(cs, 16), "NMEA checksum mismatch")
        w = body.split(",")
        if w[0] == "GNRMC":
            require(w[2] == "A", "Invalid RMC fix")
            utc = datetime.strptime(w[9] + w[1], "%d%m%y%H%M%S.%f")
            # All three fixtures refer to 2025-06-05, when GPS - UTC was 18 s.
            groups.append({"gps": utc + timedelta(seconds=18), "utc": w[1], "angles": w[3:7]})
        elif w[0] == "GNGGA":
            require(groups and w[6] == "1" and "xyz" not in groups[-1], "Invalid GGA")
            g = groups[-1]
            require(g["utc"] == w[1] and g["angles"] == w[2:6], "RMC/GGA mismatch")
            g["count"] = int(w[7])
            g["xyz"] = xyz(nmea_deg(w[2], w[3]), nmea_deg(w[4], w[5]), float(w[9]) + float(w[11]))
        elif w[0] == "GPGSA":
            sats = [int(p) for p in w[3:15] if p]
            require(groups and w[2] == "3" and len(sats) == len(set(sats)) >= 4, "Invalid GSA")
            require("sats" not in groups[-1], "Duplicate GSA")
            groups[-1]["sats"] = sats
        else:
            require(w[0] == "GPGSV", "Unexpected NMEA sentence")
    return groups


def position_rows(config, prns, records, nmea):
    truth = reference(config)
    start = datetime.fromisoformat(config["start"])
    require(start.date().isoformat() == "2025-06-05", "Check GPS-UTC offset for other dates")
    positions = [s.split(",") for s in records if s.startswith("$POS,")]
    groups = read_nmea(nmea)
    require(len(positions) == len(groups) >= 2, "Missing or unpaired positions")
    rows = []
    for f, group in zip(positions, groups, strict=True):
        t = float(f[1])
        require(0 <= t < config["seconds"] and abs(t - round(t)) < 0.1, "Off-grid position time")
        # Pocket SDR logs the calendar at sol.time + sol.dtr[0]. RMC uses sol.time.
        stamp = datetime(*map(int, f[2:7])) + timedelta(seconds=float(f[7]) - float(f[16]))
        require(abs((stamp - start).total_seconds() - t) <= 0.0011, "$POS and stream time differ")
        require(abs((stamp - group["gps"]).total_seconds()) <= 0.0056, "RMC and $POS time differ")
        require(
            int(f[11]) == 5 and int(f[12]) == group["count"] == len(group["sats"]),
            "Fix quality or satellite count differs",
        )
        require(set(group["sats"]).issubset(prns), "GSA lists an unsimulated PRN")
        obs = xyz(*map(float, f[8:11]))
        require(math.dist(obs, group["xyz"]) < 0.004, "NMEA and $POS coordinates differ")
        ref = truth(t)
        e, n, u = enu(ref, obs)
        rows.append(
            dict(
                time=t,
                slot=round(t),
                used=len(group["sats"]),
                truth=ref,
                receiver=obs,
                horizontal=math.hypot(e, n),
                vertical=abs(u),
                spatial=math.dist(ref, obs),
            )
        )
    slots = [r["slot"] for r in rows]
    require(
        slots == sorted(set(slots)) and slots[-1] < config["seconds"],
        "Invalid or duplicate fix slots",
    )
    return rows


def stats(values):
    return {
        k: round(v, 6)
        for k, v in {
            "mean": fmean(values),
            "p95": quantiles(values, n=100, method="inclusive")[94],
            "max": max(values),
        }.items()
    }


def summarize(config, prns, records, nmea):
    rows = position_rows(config, prns, records, nmea)
    slots = [r["slot"] for r in rows]
    used = [r["used"] for r in rows]
    warnings = [s for s in records if s.startswith("$LOG,")]
    losses = Counter(int(s.split(",")[3]) for s in warnings if "SIGNAL LOST" in s)
    parity = Counter(s.split(",")[2] for s in warnings if "PARITY ERROR" in s)
    failed = [s for s in warnings if "PNTPOS ERROR" in s]
    return dict(
        duration_s=int(config["seconds"]),
        fixes=len(rows),
        first_s=rows[0]["time"],
        last_s=rows[-1]["time"],
        missing_before_first=slots[0],
        missing_after_first=sorted(set(range(slots[0], int(config["seconds"]))) - set(slots)),
        used_sv_range=[min(used), max(used)],
        horizontal_m=stats([r["horizontal"] for r in rows]),
        absolute_vertical_m=stats([r["vertical"] for r in rows]),
        spatial_m=stats([r["spatial"] for r in rows]),
        nmea_lines=len(nmea),
        warnings=len(warnings),
        pntpos_errors=len(failed),
        pntpos_after_first=sum(float(s.split(",")[1]) >= rows[0]["time"] for s in failed),
        parity_errors=dict(parity),
        losses={f"G{k:02}": v for k, v in sorted(losses.items())},
    )


def evidence(folder):
    return tuple(load(Path(folder) / f).splitlines() for f in FILES)


def audit(case, folder=ARCHIVE):
    data = json.loads(load(folder / case / "summary.json"))
    for f in FILES:
        require(sha(folder / case / f) == data["evidence_sha256"][f], f"{case}: altered {f}")
    for filename in [f"{case}.json", "brdc1560.25n"] + (["motion.csv"] if case == "motion" else []):
        require(
            sha(EXAMPLES / filename) == data["examples_sha256"][filename],
            f"Changed example: {filename}",
        )
    config = json.loads(load(EXAMPLES / f"{case}.json"))
    records, nmea, ephemerides = evidence(folder / case)
    require(
        sorted(int(line[1:3]) for line in ephemerides) == data["prns"], "Ephemeris list differs"
    )
    result = summarize(config, data["prns"], records, nmea)
    require(result == data["position"], f"{case}: statistics differ from reference")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print full statistics")
    args = parser.parse_args()
    try:
        results = {case: audit(case) for case in CASES}
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
        print(f"Audit failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for name, r in results.items():
            print(
                f"{name:8} {r['fixes']}/{r['duration_s']} fixes   first {r['first_s']:6.3f} s"
                f"   gaps after first {len(r['missing_after_first'])}   horizontal P95 {r['horizontal_m']['p95']:.3f} m"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
