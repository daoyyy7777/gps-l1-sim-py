"""Build the 64-bit Windows executable from a source checkout."""

import argparse
import hashlib
import importlib.metadata as metadata
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "gps-l1-sim-py-1.1.0-windows-x64"


def icon(file):
    """Draw the two C/A chip traces from the application's header as an ICO."""
    import numpy as np

    sys.path.insert(0, str(ROOT))
    from gpsl1.lnav import ca

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    def bitmap(n):
        # Sample a normalized 64-unit square at 4x resolution.
        y, x = (np.indices((n * 4, n * 4)) + 0.5) * (16 / n)
        shape = np.hypot(np.maximum(abs(x - 32) - 19, 0), np.maximum(abs(y - 32) - 19, 0)) <= 13
        pixels = np.zeros((*shape.shape, 4), np.uint8)
        pixels[:, :, :3] = (18, 45, 64)
        pixels[:, :, 3] = shape * 255
        for prn, center, color in ((1, 23, (241, 251, 250)), (2, 41, (118, 216, 205))):
            heights = center - 5.5 * ca(prn)[:8]
            mask = np.zeros_like(shape)
            for i, h in enumerate(heights):
                left = 8 + i * 6
                mask |= (x >= left - 1.6) & (x <= left + 7.6) & (abs(y - h) <= 1.8)
                if i:
                    mask |= (
                        (abs(x - left) <= 1.7) & (abs(y - center) <= 5.5) & (h != heights[i - 1])
                    )
            pixels[mask, :3] = color
        image = pixels.reshape(n, 4, n, 4, 4).mean(axis=(1, 3)).round().astype(np.uint8)
        rows = b"".join(b"\0" + row.tobytes() for row in image)
        header = struct.pack(">2I5B", n, n, 8, 6, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, 9))
            + chunk(b"IEND", b"")
        )

    sizes = [16, 24, 32, 48, 64, 128, 256]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    content = b""
    for n in sizes:
        data = bitmap(n)
        offset = 6 + 16 * len(sizes) + len(content)
        header += struct.pack("<4B2H2I", n % 256, n % 256, 0, 0, 1, 32, len(data), offset)
        content += data
    file.write_bytes(header + content)


def notices(file):
    base = Path(sys.base_prefix)
    texts = ["GPS L1 C/A Simulator 1.1.0\nhttps://github.com/daoyyy7777/gps-l1-sim-py"]

    def include(name, path):
        texts.append(f"{name}\n{'-' * len(name)}\n{path.read_text(encoding='utf-8-sig')}")

    include("Project license", ROOT / "LICENSE")
    include("Credits and data sources", ROOT / "NOTICE.md")
    include("CPython", base / "LICENSE.txt")
    include("Tcl", HERE / "Tcl-license.txt")
    include("Tk", base / "tcl" / "tk8.6" / "license.terms")
    for name in ("numpy", "scipy", "numba", "llvmlite", "packaging", "setuptools", "pyinstaller"):
        dist = metadata.distribution(name)
        licenses = [
            p
            for p in dist.files
            if ".dist-info/" in str(p).replace("\\", "/")
            and p.name.lower().startswith(("license", "copying"))
        ]
        if not licenses:
            raise FileNotFoundError(f"License not found in {name} metadata")
        for path in licenses:
            include(f"{name} {dist.version} / {path.name}", Path(dist.locate_file(path)))
    file.write_text("\n\n".join(texts), encoding="utf-8", newline="\n")


def main():
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise SystemExit("Run with 64-bit Python on Windows.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT / "build" / "windows")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    work, out = args.work.resolve(), args.out.resolve()
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    art = work / "signal.ico"
    terms = work / "NOTICES.txt"
    icon(art)
    notices(terms)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--noupx",
        "--name",
        NAME,
        "--distpath",
        str(out),
        "--workpath",
        str(work),
        "--specpath",
        str(work),
        "--paths",
        str(ROOT),
        "--icon",
        str(art),
        "--version-file",
        str(HERE / "version.txt"),
        "--add-data",
        f"{art};.",
        "--add-data",
        f"{terms};.",
        "--add-data",
        f"{ROOT / 'gpsl1' / 'examples'};gpsl1/examples",
        "--hidden-import",
        "numba.np.ufunc.workqueue",
        "--hidden-import",
        "numba.np.ufunc.omppool",
        "--hidden-import",
        "scipy.special._ufuncs_cxx",
    ]
    # The run manifest hashes the actual generator sources, and Numba looks up
    # the source file for its cache locator. Bytecode alone is insufficient.
    for source in sorted((ROOT / "gpsl1").glob("*.py")):
        command.extend(["--add-data", f"{source};gpsl1"])
    subprocess.run([*command, str(HERE / "launcher.py")], cwd=ROOT, check=True)
    exe = out / (NAME + ".exe")
    with exe.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    (out / "SHA256SUMS.txt").write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
    print(f"{digest}  {exe.name}")


if __name__ == "__main__":
    main()
