"""Command line interface. Preview, generation and the Tk app share one model."""

import argparse
import json
import sys
from pathlib import Path

from . import VERSION
from .scene import BUILTINS, Scene, Settings


def preview(scene):
    cfg = scene.cfg
    return {
        "name": cfg.name,
        "start_gpst": cfg.start,
        "gps_week": scene.week,
        "seconds_of_week": scene.sow,
        "fs_hz": cfg.fs,
        "duration_s": cfg.seconds,
        "bytes": cfg.byte_count,
        "pdop": scene.pdop,
        "rank": scene.rank,
        "satellites": [row for row in scene.table if row["used"]],
    }


def progress(pct, message):
    print(f"{pct:5.1f}%  {message}", file=sys.stderr, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="gpsl1",
        description="Synthesize GPS L1 C/A complex samples in an offline file.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("config", nargs="?", help=f"JSON path or one of {', '.join(BUILTINS)}")
    parser.add_argument("--gui", action="store_true", help="open the desktop app")
    parser.add_argument("--lang", choices=("en", "zh"), help="interface language")
    parser.add_argument(
        "--preview", action="store_true", help="print geometry without writing files"
    )
    parser.add_argument(
        "--json", action="store_true", help="write machine-readable output to stdout"
    )
    parser.add_argument("--output", type=Path, help="parent directory for this run")
    parser.add_argument("--name", help="name of the new run directory")
    args = parser.parse_args(argv)
    if args.gui and (args.preview or args.json):
        parser.error("--gui is incompatible with --preview and --json")
    if not (args.gui or args.config):
        parser.print_help()
        return 0

    from .i18n import language

    if args.lang:
        language.set(args.lang)
    try:
        cfg = Settings.load(args.config or "short")
        if args.output is not None:
            cfg.output = str(args.output)
        if args.name is not None:
            cfg.name = args.name
        if args.gui:
            try:
                from .window import main as gui_main
            except ImportError as exc:
                parser.error(
                    f"Tk is required for --gui ({exc}). See the desktop setup in README.md."
                )
            return gui_main(cfg, args.lang)

        scene = Scene(cfg)
        info = preview(scene)
        if args.preview:
            if args.json:
                print(json.dumps(info, indent=2, allow_nan=False))
            else:
                pdop = f"{scene.pdop:.2f}" if scene.pdop is not None else "n/a"
                print(
                    f"GPS {scene.week} / {scene.sow:.3f} s    {cfg.byte_count:,} bytes"
                    f"    {len(scene.stars)} satellites    PDOP {pdop}"
                )
                print("PRN     az (°)    el (°)   Doppler (Hz)    IODE")
                for s in info["satellites"]:
                    print(
                        f"G{s['prn']:02d}  {s['az']:9.2f} {s['el']:9.2f} {s['fd']:+14.1f} {s['iode']:7d}"
                    )
            if scene.rank < 4:
                print("Insufficient satellite geometry for a 3D solution.", file=sys.stderr)
                return 2
            return 0

        from .storage import generate

        directory = generate(scene, progress)
        if args.json:
            manifest = json.loads((directory / "run.json").read_text(encoding="utf-8"))
            print(
                json.dumps(
                    {
                        "path": str(directory.resolve()),
                        "sha256": manifest["signal_sha256"],
                        "bytes": cfg.byte_count,
                        "satellites": len(scene.stars),
                    },
                    indent=2,
                )
            )
        else:
            print(directory.resolve())
    except KeyboardInterrupt:
        print("Generation stopped.", file=sys.stderr)
        return 130
    except (OSError, ValueError, ArithmeticError) as exc:
        print(f"gpsl1: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
