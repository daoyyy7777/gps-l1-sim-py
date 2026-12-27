"""Entry point for the Windows desktop executable."""

import json
import multiprocessing
import os
import sys
import time
import traceback
from pathlib import Path


def assets():
    return Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).parent


def show_licenses(root):
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText

    dialog = tk.Toplevel(root)
    dialog.title("GPS L1 C/A  ·  Licenses / 许可与致谢")
    box = ScrolledText(dialog, wrap="word", width=88, height=28, padx=14, pady=14)
    box.pack(fill="both", expand=True)
    box.insert("1.0", (assets() / "NOTICES.txt").read_text(encoding="utf-8"))
    box.configure(state="disabled")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    dialog.transient(root)


def desktop():
    from gpsl1.window import make_window

    app = make_window()
    app.root.iconbitmap(default=str(assets() / "signal.ico"))
    app.root.bind("<F1>", lambda _event: show_licenses(app.root))
    return app


def verify(folder, preset):
    """Exercise the packaged UI, background worker and disk readback in a new folder."""
    folder.mkdir(parents=True, exist_ok=False)
    report = folder / "check.json"
    app = None
    result = {"preset": preset, "ok": False}

    def log():
        report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def require(ok, message):
        if not ok:
            raise RuntimeError(message)

    try:
        log()
        from gpsl1 import VERSION
        from gpsl1.scene import BUILTINS, Settings, digest

        require(preset in BUILTINS, "Unknown example")
        app = desktop()
        root = app.root
        errors = []
        root.report_callback_exception = lambda _typ, exc, _tb: errors.append(str(exc))
        root.withdraw()
        root.update()
        require("MITNC-1.0" in (assets() / "NOTICES.txt").read_text("utf-8"), "No notices")
        app.lang_btn.invoke()
        root.update()
        app.lang_btn.invoke()
        root.update()
        preview = {}
        for name in BUILTINS:
            app.load_config(name)
            root.update()
            require(app.preview_scene is not None and app.parse() == Settings.load(name), name)
            preview[name] = len(app.preview_scene.stars)
        result.update(version=VERSION, previews=preview, languages=["en", "zh"])
        log()
        cfg = Settings.load(preset)
        cfg.output = str(folder)
        app.set_form(cfg)
        app.start_btn.invoke()
        require(app.busy, app.status.cget("text"))
        while app.busy:
            root.update()
            time.sleep(0.025)
        root.update()
        require(app.result == cfg.target, app.status.cget("text"))
        app.load_config("short")
        app.show_result(cfg.target, restore=True)
        root.update()
        require(app.result == cfg.target and app.active == 1, "Failed to reload run")
        require(app.psd.data is not None and not errors, f"Display error {errors}")
        iq = cfg.target / "signal.iq"
        meta = json.loads((cfg.target / "run.json").read_text(encoding="utf-8"))
        require(meta["status"] == "complete", "Incomplete run")
        require(iq.stat().st_size == cfg.byte_count, "Unexpected size")
        require(digest(iq) == meta["signal_sha256"], "Digest mismatch")
        result.update(ok=True, bytes=cfg.byte_count, sha256=meta["signal_sha256"], reloaded=True)
        return 0
    except Exception:
        result["error"] = traceback.format_exc()
        return 1
    finally:
        if app is not None:
            app.root.destroy()
        log()


def main():
    multiprocessing.freeze_support()
    # The windowed PyInstaller bootloader has no stdout/stderr streams.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if sys.argv[1:2] == ["--self-test"]:
        if len(sys.argv) not in (3, 4):
            return 2
        preset = sys.argv[3] if len(sys.argv) == 4 else "short"
        return verify(Path(sys.argv[2]).resolve(), preset)
    # Keep relative output paths stable even when launched via a shortcut.
    os.chdir(Path(sys.executable).resolve().parent)
    app = desktop()
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
