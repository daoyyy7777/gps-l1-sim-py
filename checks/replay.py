"""Replay one complex int8 file with stock Pocket SDR, without supplying truth.

Only the public file interface is used. There is no hardware mode. The new
working directory starts with one untagged file and one two-line options file.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

OPTIONS = b"epoch = 1.0\nel_mask = 10.0\n"
FREQUENCIES = (4, 5, 6, 8, 10, 12, 16)


def sha256(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def receiver_args(rate):
    # Single-channel CS8 preserves I+jQ on the tested upstream build.
    # Its INT8X2 decoder conjugates the signal. Do not change the saved bytes.
    return [
        "-sig",
        "L1CA",
        "-prn",
        "1-32",
        "-fmt",
        "CS8",
        "-f",
        str(rate),
        "-fo",
        "1575.42",
        "-IQ",
        "2",
        "-ti",
        "0",
        "-opt",
        "options.conf",
        "-log",
        "receiver.log",
        "-nmea",
        "solution.nmea",
        "input.iq",
    ]


def replay(iq, output, rate=8, exe=None):
    if rate not in FREQUENCIES:
        raise ValueError("Unsupported sample rate in MS/s")
    executable = str(exe or os.environ.get("POCKET_TRK") or "pocket_trk")
    which = shutil.which(executable)
    if not which:
        raise FileNotFoundError("Specify the path to pocket_trk with --exe or POCKET_TRK.")
    binary = Path(which).resolve(strict=True)
    iq = Path(iq).resolve(strict=True)
    size = iq.stat().st_size
    if not iq.is_file() or not size or size % (rate * 2000):
        raise ValueError("Expected a nonempty complex int8 file containing whole milliseconds.")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    receiver = output / "receiver"
    receiver.mkdir()
    sample = receiver / "input.iq"
    args = receiver_args(rate)
    record = dict(
        status="running",
        program=binary.name,
        binary_sha256=sha256(binary),
        input_bytes=size,
        input_sha256=sha256(iq),
        arguments=args,
        rate_msps=rate,
    )

    def save():
        (output / "launch.json").write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    save()
    try:
        # Copy rather than sharing an inode with the original waveform.
        shutil.copyfile(iq, sample)
        if sha256(sample) != record["input_sha256"]:
            raise OSError("Copied samples differ from the input file.")
        (receiver / "options.conf").write_bytes(OPTIONS)
        record["initial_files"] = sorted(p.name for p in receiver.iterdir())
        if record["initial_files"] != ["input.iq", "options.conf"]:
            raise ValueError("Expected an empty receiver cache.")
        with (output / "stdout.txt").open("xb") as out, (output / "stderr.txt").open("xb") as err:
            result = subprocess.run(
                [str(binary), *args],
                cwd=receiver,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                timeout=max(120, 30 + 6 * size / (2e6 * rate)),
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        record["returncode"] = result.returncode
        record["input_sha256_after"] = sha256(sample)
        if record["input_sha256_after"] != record["input_sha256"]:
            raise OSError("Sample file changed during replay.")
        if result.returncode or not (receiver / "receiver.log").is_file():
            raise RuntimeError(f"pocket_trk exited with {result.returncode}. See stderr.txt.")
        record["files"] = {
            p.name: sha256(p)
            for p in receiver.iterdir()
            if p.name in ("options.conf", "receiver.log", "solution.nmea", ".pocket_navdata.csv")
            and p.is_file()
        }
        record["status"] = "completed"
    except BaseException:
        record["status"] = "failed"
        raise
    finally:
        sample.unlink(missing_ok=True)
        save()
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iq", type=Path)
    parser.add_argument("output", type=Path, help="new directory for an independent run")
    parser.add_argument(
        "--exe", type=Path, help="path to a trusted Pocket SDR pocket_trk executable"
    )
    parser.add_argument("--msps", type=int, choices=FREQUENCIES, default=8)
    args = parser.parse_args(argv)
    try:
        folder = replay(args.iq, args.output, args.msps, args.exe)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Replay failed: {exc}", file=sys.stderr)
        return 1
    print(f"Receiver exited. Inspect the logs in {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
