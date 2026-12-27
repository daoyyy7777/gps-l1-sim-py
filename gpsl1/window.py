"""Desktop GPS signal simulator. Only the Tk thread touches widgets."""

import ctypes
import json
import locale
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from contextvars import copy_context
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, ttk

from .i18n import language, tr
from .rinex import L1
from .scene import BUILTINS, Scene, Settings, relative
from .storage import Cancelled, generate, measure
from .ui_charts import ALERT, BG, INK, PAPER, TEAL, WARN, spectrum
from .ui_layout import Layout
from .ui_style import Style


def size_text(n):
    """Use decimal units, consistent with the sample-rate labels."""
    for size, unit in [(10**12, "TB"), (10**9, "GB"), (10**6, "MB"), (1000, "kB")]:
        if n >= size:
            return f"{n / size:.2f} {unit}"
    return f"{n} B"


def read_result(folder):
    """Validate the sample descriptor and read the actual file for the spectra."""
    meta = json.loads((folder / "run.json").read_text(encoding="utf-8-sig"))
    cfg = Settings.load(folder / "config.json")
    if not isinstance(meta, dict) or meta.get("status") != "complete":
        raise ValueError(tr("Run is incomplete", "任务尚未完成"))
    if (
        meta.get("format") != "INT8X2"
        or meta.get("order") != "I,Q"
        or meta.get("fs_hz") != cfg.fs
        or meta.get("lo_hz") != L1
    ):
        raise ValueError(
            tr("Inconsistent sample format, rate or LO", "样点格式、采样率或本振不一致")
        )
    iq = folder / "signal.iq"
    stats = measure(iq, cfg.fs)
    if stats["bytes"] != meta.get("expected_bytes") or stats["bytes"] != cfg.byte_count:
        raise ValueError(tr("File length differs from the configuration", "样点文件长度与配置不符"))
    return cfg, stats, spectrum(iq, cfg.fs)


class Window(Layout):
    def __init__(self, root, config=None):
        self.root = root
        style = self.style = Style(root)
        self.px, self.font, self.scale = style.px, style.font, style.scale
        self.q = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.closing = False
        self.resetting = False
        self.result = None
        self.preview_scene = None
        self.active = 0
        self.status_kind = "ok"
        self.form = {}
        for key, default in asdict(Settings()).items():
            var_type = tk.BooleanVar if isinstance(default, bool) else tk.StringVar
            self.form[key] = var_type(root, value=default)
            self.form[key].trace_add("write", self.edited)
        root.configure(bg=BG)
        w = min(self.px(1264), root.winfo_screenwidth() - 36)
        h = min(self.px(852), root.winfo_screenheight() - 92)
        root.minsize(min(w, self.px(1040)), min(h, self.px(640)))
        x = max(0, (root.winfo_screenwidth() - w) // 2)
        y = max(0, (root.winfo_screenheight() - h) // 2 - 32)
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda _e: self.load_btn.invoke())
        root.bind("<Control-s>", lambda _e: self.save_btn.invoke())
        root.bind("<F5>", lambda _e: self.refresh.invoke())
        root.bind("<Escape>", lambda _e: self.cancel())
        self.title()
        self.build()
        self.set_form(config or Settings.load("short"))
        self.preview()
        root.after(80, self.poll)

    def title(self):
        self.root.title(tr("GPS L1 C/A signal simulator", "GPS L1 C/A 数字信号源"))

    def toggle_language(self):
        if self.busy:
            return
        current, active = self.result, self.active
        self.result = None
        language.set("zh" if language.get() == "en" else "en")
        self.shell.destroy()
        self.style.setup()
        self.title()
        self.build()
        self.mode_view()
        self.noise_view()
        self.preset_name()
        self.enabled()
        self.preview()
        if current:
            self.show_result(current)
        self.switch(active)

    def switch(self, index):
        self.active = index
        other = 1 - index
        self.panels[other].grid_remove()
        self.panels[index].grid()
        for i, button in enumerate(self.tabs):
            button.configure(style="Current.TButton" if i == index else "Tab.TButton")
            self.tab_rules[i].configure(bg=TEAL if i == index else PAPER)
        self.update_badge()

    def update_badge(self):
        if self.active:
            name = self.result.name if self.result else tr("No file loaded", "未载入样点")
            self.badge.configure(text=name[:26] + ("…" if len(name) > 26 else ""))
        elif self.preview_scene:
            c = self.preview_scene.cfg
            self.badge.configure(text=f"{c.start}  GPST  /  {c.seconds:g} s")
        else:
            self.badge.configure(text=tr("Preview out of date", "预览待更新"))

    def message(self, text, kind="ok"):
        self.status_kind = kind
        self.status.configure(
            text=text, fg={"ok": TEAL, "warn": WARN, "error": ALERT}.get(kind, INK)
        )

    def enabled(self):
        for widget in self.controls:
            if self.busy:
                widget.configure(state="disabled")
            else:
                widget.configure(state="readonly" if isinstance(widget, ttk.Combobox) else "normal")
        self.cancel_btn.configure(
            state="normal" if self.busy and not self.stop.is_set() else "disabled"
        )
        for b in (self.open_result, self.copy_path):
            b.configure(state="normal" if self.result and not self.busy else "disabled")
        if self.busy:
            self.progress.grid()
        else:
            self.progress.grid_remove()
        self.noise_view()

    def mode_view(self):
        motion = self.form["mode"].get() == "motion"
        self.static_panel.grid_remove() if motion else self.static_panel.grid()
        self.motion_panel.grid() if motion else self.motion_panel.grid_remove()

    def noise_view(self):
        enabled = self.form["noise"].get() and not self.busy
        for key in ("cn0", "seed"):
            self.fields[key].configure(state="normal" if enabled else "disabled")

    def preset_name(self):
        try:
            cfg = self.parse()
            for alias, label in zip(BUILTINS, self.presets, strict=True):
                if cfg == Settings.load(alias):
                    self.sample.set(label)
                    return
        except (OSError, ValueError):
            pass
        self.sample.set(tr("Custom", "自定义"))

    def edited(self, *_):
        if self.resetting or self.busy:
            return
        self.clear_result()
        self.clear_preview()
        self.sample.set(tr("Custom", "自定义"))
        self.switch(0)
        self.message(
            tr(
                "Settings changed. Press F5 to refresh the preview.", "参数已更改，按 F5 更新预览。"
            ),
            "warn",
        )

    def clear_preview(self):
        self.preview_scene = None
        self.sky.selected = None
        self.sky.show(None)
        self.route.show(None)
        self.table.delete(*self.table.get_children())
        for widget in self.metrics:
            widget.configure(text="—")
        for widget in [self.mask_label, self.prn_label, self.scene_title, *self.details]:
            widget.configure(text="")
        self.update_badge()

    def set_form(self, cfg):
        self.clear_result()
        self.clear_preview()
        self.resetting = True
        try:
            for key, value in asdict(cfg).items():
                self.form[key].set(value)
        finally:
            self.resetting = False
        self.mode_view()
        self.preset_name()
        self.enabled()

    def parse(self):
        fields = {key: v.get() for key, v in self.form.items()}
        for key, value in asdict(Settings()).items():
            if type(value) not in (int, float):
                continue
            try:
                fields[key] = type(value)(fields[key])
            except (TypeError, ValueError):
                raise ValueError(tr(f"Enter a number for {key}", f"请检查 {key} 的数值")) from None
        return Settings(**fields).validate()

    def choose(self, key):
        if key == "output":
            path = filedialog.askdirectory(parent=self.root, title=tr("Output folder", "输出目录"))
        else:
            track = key == "track"
            path = filedialog.askopenfilename(
                parent=self.root,
                title=tr("Trajectory CSV", "轨迹 CSV")
                if track
                else tr("GPS navigation file", "GPS 广播星历"),
                filetypes=[
                    ("Trajectory", "*.csv") if track else ("RINEX NAV", "*.??n *.??N *.nav"),
                    (tr("All files", "全部文件"), "*"),
                ],
            )
        if path:
            self.form[key].set(relative(path))
            self.preview()

    def load_dialog(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title=tr("Open configuration", "载入配置"),
            filetypes=[("JSON", "*.json")],
        )
        if path:
            self.load_config(path)

    def load_config(self, path):
        try:
            self.set_form(Settings.load(path))
            self.preview()
        except (OSError, ValueError, ArithmeticError) as exc:
            self.message(str(exc), "error")

    def save_dialog(self):
        try:
            cfg = self.parse()
            path = filedialog.asksaveasfilename(
                parent=self.root,
                initialfile=cfg.name + ".json",
                defaultextension=".json",
                filetypes=[("JSON", "*.json")],
                title=tr("Save configuration", "保存配置"),
            )
            if path:
                cfg.save(path)
                self.message(tr(f"Saved {Path(path).name}", f"已保存 {Path(path).name}"))
        except (OSError, ValueError, ArithmeticError) as exc:
            self.message(str(exc), "error")

    def select_prn(self, prn):
        if self.table.exists(prn):
            self.table.selection_set(prn)
            self.table.focus(prn)
            self.table.see(prn)

    def table_changed(self, _event=None):
        ids = self.table.selection()
        if not ids or self.preview_scene is None:
            return
        prn = ids[0]
        row = next(r for r in self.preview_scene.table if f"G{r['prn']:02}" == prn)
        self.sky.selected = prn
        self.sky.render()
        self.prn_label.configure(
            text=f"{prn}    {row['fd']:+.1f} Hz    /    "
            + tr("Min. elevation", "最低仰角")
            + f" {row['el_min']:.1f}°"
        )

    def preview(self):
        if self.busy:
            return None
        self.switch(0)
        self.clear_preview()
        try:
            c = self.parse()
            scene = Scene(c)
            self.preview_scene = scene
            rows = sorted((r for r in scene.table if r["used"]), key=lambda r: -r["el"])
            self.sky.show((rows, c.mask_deg))
            self.route.show(scene.track)
            for i, r in enumerate(rows):
                key = f"G{r['prn']:02}"
                self.table.insert(
                    "",
                    "end",
                    iid=key,
                    values=(key, f"{r['az']:.1f}", f"{r['el']:.1f}", f"{r['fd']:+.1f}"),
                    tags=("alt",) if i % 2 else (),
                )
            if rows:
                self.select_prn(f"G{rows[0]['prn']:02}")
            self.mask_label.configure(
                text=tr("North clockwise  /  Mask", "自北顺时针  /  截止仰角") + f" {c.mask_deg:g}°"
            )
            pdop = "—" if scene.pdop is None else f"{scene.pdop:.2f}"
            for label, content in zip(
                self.metrics,
                (len(rows), pdop, size_text(c.byte_count), size_text(scene.free)),
                strict=True,
            ):
                label.configure(text=content)
            lat, lon, height = scene.track.start
            label = (
                tr("Static receiver", "静态接收点")
                if c.mode == "static"
                else tr("Local trajectory", "局部轨迹")
            )
            self.scene_title.configure(text=label + "   /   WGS 84")
            text = (
                f"{lat:.6f}°,  {lon:.6f}°,  {height:.2f} m",
                tr(
                    f"GPS week {scene.week}    ·    {scene.sow:.3f} s",
                    f"GPS 周 {scene.week}    ·    周内秒 {scene.sow:.3f} s",
                ),
                tr(
                    f"{len(scene.nav.records)} records    ·    {len(scene.selected)} healthy SVs",
                    f"{len(scene.nav.records)} 条星历    ·    {len(scene.selected)} 颗健康星覆盖全段",
                ),
            )
            for label, content in zip(self.details, text, strict=True):
                label.configure(text=content)
            self.update_badge()
            scene.require_ready()
            if c.seconds < 30:
                self.message(
                    tr(
                        "Short run for sample inspection. Use 120 s for a position fix.",
                        "短样例用于检查样点。需要定位时请选择 120 秒示例。",
                    )
                )
            else:
                self.message(
                    tr(
                        f"Ready to write {size_text(c.byte_count)} from {len(rows)} satellites",
                        f"预览就绪，{len(rows)} 颗卫星，预计写入 {size_text(c.byte_count)}",
                    )
                )
            return scene
        except (OSError, ValueError, ArithmeticError) as exc:
            self.message(str(exc), "error")
            return None

    def start(self):
        if self.busy:
            return
        scene = self.preview()
        if scene is None:
            return
        self.clear_result()
        self.busy = True
        self.stop.clear()
        self.progress.configure(value=0)
        self.enabled()
        self.message(tr("Preparing signal…", "正在准备信号…"), "busy")

        def worker():
            try:
                folder = generate(
                    scene,
                    lambda pct, msg: self.q.put(("status", pct, msg)),
                    self.stop.is_set,
                    source="Tk",
                )
                self.q.put(("done", folder))
            except Cancelled as exc:
                self.q.put(("cancelled", str(exc)))
            except Exception as exc:
                self.q.put(("error", str(exc), traceback.format_exc()))

        threading.Thread(
            target=copy_context().run, args=(worker,), name="GPS-IQ", daemon=False
        ).start()

    def cancel(self):
        if self.busy:
            self.stop.set()
            self.cancel_btn.configure(state="disabled")
            self.message(
                tr("Cancelling after the current block…", "当前分块处理完成后取消…"), "warn"
            )

    def poll(self):
        while True:
            try:
                item = self.q.get_nowait()
            except queue.Empty:
                break
            if item[0] == "status":
                if not self.stop.is_set():
                    self.progress.configure(value=item[1])
                    self.message(item[2], "busy")
                continue
            self.busy = False
            self.enabled()
            if self.closing:
                self.root.destroy()
                return
            if item[0] == "done":
                self.show_result(item[1])
            elif item[0] == "cancelled":
                self.message(item[1], "warn")
            else:
                try:
                    folder = Path.cwd() / "logs"
                    folder.mkdir(exist_ok=True)
                    with (folder / "errors.log").open("a", encoding="utf-8") as stream:
                        stream.write(item[2] + "\n")
                except OSError:
                    pass
                self.message(item[1], "error")
        self.root.after(80, self.poll)

    def close(self):
        if self.busy:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()

    def result_dialog(self):
        p = filedialog.askopenfilename(
            parent=self.root,
            title=tr("Open run.json or signal.iq", "载入 run.json 或 signal.iq"),
            filetypes=[("Run", "run.json signal.iq"), ("JSON", "*.json"), ("I/Q", "*.iq")],
        )
        if p:
            path = Path(p)
            if path.name.lower() not in ("run.json", "signal.iq"):
                self.message(
                    tr("Choose run.json or signal.iq", "请选择 run.json 或 signal.iq"), "error"
                )
                return
            self.show_result(path.parent, restore=True)

    def show_result(self, folder, restore=False):
        folder = Path(folder).resolve()
        try:
            cfg, stats, values = read_result(folder)
            if restore:
                self.set_form(cfg)
                self.preview()
            self.result = folder
            self.file_path.set(relative(folder / "signal.iq"))
            self.file_entry.xview_moveto(1)
            self.file_note.configure(
                text=tr("Length verified  ·  I, Q", "长度核对通过  ·  I、Q 顺序")
            )
            for widget, value in zip(
                self.file_values, ("CS8", f"{cfg.fs_mhz:g}", f"{L1 / 1e6:.2f}"), strict=True
            ):
                widget.configure(text=value)
            metrics = (
                f"{stats['complex_samples']:,}",
                f"{stats['std_iq'][0]:.3f}",
                f"{stats['std_iq'][1]:.3f}",
                f"{stats['rail_fraction'] * 100:.5f}%",
            )
            for widget, txt in zip(self.sample_metrics, metrics, strict=True):
                widget.configure(text=txt)
            self.sample_desc.configure(
                text=f"{cfg.seconds:g} s   /   {stats['bytes']:,} B   /   int8 × 2"
            )
            self.psd.show(values)
            self.switch(1)
            self.enabled()
            verb = tr("Opened", "已载入") if restore else tr("Generated", "已生成")
            self.message(verb + f"  signal.iq    /    {cfg.fs_mhz} MS/s    /    CS8")
        except (OSError, ValueError, ArithmeticError) as exc:
            self.clear_result()
            self.message(tr("Cannot open run. ", "无法载入。") + str(exc), "error")

    def clear_result(self):
        self.result = None
        self.file_path.set("")
        self.file_note.configure(text="")
        self.sample_desc.configure(text="")
        for widget in self.file_values + self.sample_metrics:
            widget.configure(text="—")
        self.psd.show(None)
        self.copy_path.configure(state="disabled")
        self.open_result.configure(state="disabled")

    def copy_file_path(self):
        if self.result:
            self.root.clipboard_clear()
            self.root.clipboard_append(str(self.result / "signal.iq"))
            self.message(tr("Copied the full signal.iq path", "已复制 signal.iq 的完整路径"))

    def open_folder(self):
        if not self.result:
            return
        try:
            if sys.platform == "win32":
                os.startfile(self.result)
            else:
                subprocess.Popen(
                    ["open" if sys.platform == "darwin" else "xdg-open", str(self.result)]
                )
        except OSError as exc:
            self.message(str(exc), "error")


def make_window(config=None, lang=None):
    if sys.platform == "win32":
        ctypes.windll.user32.SetProcessDPIAware()
    if lang is None:
        lang = "zh" if (locale.getlocale()[0] or "").lower().startswith(("zh", "chinese")) else "en"
    language.set(lang)
    return Window(tk.Tk(), config)


def main(config=None, lang=None):
    try:
        app = make_window(config, lang)
    except tk.TclError as exc:
        print(f"Tk failed to open a desktop window: {exc}", file=sys.stderr)
        return 2
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
