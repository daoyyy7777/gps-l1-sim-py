"""Responsive forms and plots for the desktop application."""

import tkinter as tk
from tkinter import ttk

from . import VERSION
from .i18n import language, tr
from .scene import BUILTINS
from .ui_charts import BG, HEADER, INK, MUTED, PAPER, RULE, TEAL, TEXT, WASH, Chart
from .ui_style import waveform


class Layout:
    def label(
        self, parent, text="", size=13, *, color=TEXT, strong=False, mono=False, anchor="w", **kw
    ):
        return tk.Label(
            parent,
            text=text,
            anchor=anchor,
            justify="left",
            font=self.font(size, strong, mono),
            fg=color,
            bg=parent.cget("background"),
            padx=0,
            pady=0,
            bd=0,
            **kw,
        )

    def button(self, parent, label, action, kind="Plain", lock=True):
        b = ttk.Button(
            parent,
            text=label,
            style=kind + ".TButton",
            command=action,
            cursor="hand2",
            takefocus=True,
        )
        if lock:
            self.controls.append(b)
        return b

    def line(self, parent):
        return tk.Frame(parent, bg=RULE, height=1)

    def input(self, parent, key, values=None):
        opts = dict(
            textvariable=self.form[key],
            width=1,
            font=self.font(14, mono=key not in ("nav", "output", "track", "name")),
        )
        if values:
            control = ttk.Combobox(parent, values=values, state="readonly", **opts)
            control.bind("<MouseWheel>", lambda _e: "break")
        else:
            control = ttk.Entry(parent, **opts)
            control.bind("<Return>", lambda _e: self.preview())
        self.controls.append(control)
        self.fields[key] = control
        return control

    def build(self):
        px = self.px
        self.controls = []
        self.fields = {}
        self.shell = tk.Frame(self.root, bg=BG)
        self.shell.pack(fill="both", expand=True)
        self.shell.columnconfigure(0, weight=1)
        self.shell.rowconfigure(1, weight=1)
        self.header()
        self.mid = tk.Frame(self.shell, bg=BG)
        self.mid.grid(row=1, column=0, sticky="nsew", padx=px(16), pady=px(16))
        self.mid.rowconfigure(0, weight=1)
        self.mid.columnconfigure(0, minsize=px(400), weight=1)
        self.mid.columnconfigure(1, minsize=px(588), weight=5)
        self.editor()
        self.views()
        self.footer()

    def header(self):
        px = self.px
        top = tk.Frame(self.shell, bg=HEADER, padx=px(20), pady=px(12))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(2, weight=1)
        waveform(top, self).grid(row=0, column=0, padx=(0, px(12)))
        self.label(top, "GPS L1 C/A", 21, color=PAPER, strong=True).grid(row=0, column=1)
        self.label(
            top, tr("Signal simulator", "数字信号源") + "   /   " + VERSION, 13, color="#c2d5df"
        ).grid(row=0, column=2, sticky="w", padx=px(12))
        self.label(top, tr("Preset", "示例"), 13, color="#c2d5df").grid(row=0, column=3, padx=px(8))
        self.presets = tr(
            ("Quick check · 3 s", "Static · 120 s", "Motion · 120 s", "Revisit · 120 s"),
            ("快速检查 · 3 秒", "静态定位 · 120 秒", "动态轨迹 · 120 秒", "异地异时 · 120 秒"),
        )
        self.sample = ttk.Combobox(
            top, state="readonly", font=self.font(13), width=18, values=self.presets
        )
        self.sample.grid(row=0, column=4, sticky="ns", padx=(0, px(8)))
        self.sample.bind(
            "<<ComboboxSelected>>", lambda _e: self.load_config(BUILTINS[self.sample.current()])
        )
        self.sample.bind("<MouseWheel>", lambda _e: "break")
        self.controls.append(self.sample)
        self.load_btn = self.button(top, tr("Open config", "载入配置"), self.load_dialog, "Top")
        self.load_btn.grid(row=0, column=5, sticky="ns", padx=(0, px(8)))
        self.save_btn = self.button(top, tr("Save config", "保存配置"), self.save_dialog, "Top")
        self.save_btn.grid(row=0, column=6, sticky="ns")
        self.lang_btn = self.button(
            top, "中文" if language.get() == "en" else "English", self.toggle_language, "Top"
        )
        self.lang_btn.grid(row=0, column=7, sticky="ns", padx=(px(16), 0))

    def editor(self):
        px = self.px
        left = tk.Frame(self.mid, bg=PAPER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(16)))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self.scroll = tk.Frame(left, bg=PAPER, width=1, height=1)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        panel = tk.Frame(self.scroll, bg=PAPER, padx=px(20), pady=px(12))
        panel.columnconfigure(0, weight=1)
        panel.place(x=0, y=0, relwidth=1)
        self.offset = 0

        def update(_event=None):
            available = self.scroll.winfo_height()
            if available < 2:
                return
            height = max(panel.winfo_reqheight(), available)
            if height > available:
                self.bar.grid(row=0, column=1, sticky="ns")
            else:
                self.bar.grid_remove()
            self.offset = min(max(0, self.offset), height - available)
            if panel.winfo_y() != -self.offset:
                panel.place_configure(y=-self.offset)
            self.bar.set(self.offset / height, (self.offset + available) / height)

        def scroll_to(action, value, unit=None):
            if action == "moveto":
                self.offset = round(float(value) * panel.winfo_reqheight())
            else:
                step = px(44) if unit == "units" else max(1, self.scroll.winfo_height() - px(44))
                self.offset += int(value) * step
            update()

        def reveal(event):
            field = event.widget
            if not str(field).startswith(str(panel) + "."):
                return
            top = field.winfo_rooty() - self.scroll.winfo_rooty()
            bottom = top + field.winfo_height()
            if top < 0:
                self.offset += top - px(24)
            elif bottom > self.scroll.winfo_height():
                self.offset += bottom - self.scroll.winfo_height() + px(8)
            update()

        self.scroll_to = scroll_to
        self.bar = ttk.Scrollbar(left, orient="vertical", command=scroll_to)
        panel.bind("<Configure>", update)
        self.scroll.bind("<Configure>", update)
        self.root.bind("<FocusIn>", reveal)
        self.root.bind("<MouseWheel>", self.mousewheel)
        self.root.bind("<Button-4>", self.mousewheel)
        self.root.bind("<Button-5>", self.mousewheel)

        def group(i, title, meta=""):
            if i:
                self.line(panel).grid(row=i * 3 - 1, column=0, sticky="ew", pady=(px(12), px(8)))
            heading = tk.Frame(panel, bg=PAPER)
            heading.grid(row=i * 3, column=0, sticky="ew", pady=(0, px(4)))
            self.label(heading, title, 16, color=INK, strong=True).pack(side="left")
            if meta:
                self.label(heading, meta, 12, color=MUTED).pack(side="right")
            body = tk.Frame(panel, bg=PAPER)
            body.grid(row=i * 3 + 1, column=0, sticky="ew")
            body.columnconfigure(0, weight=1)
            return heading, body

        def row(body, index, fields, pad=4):
            host = tk.Frame(body, bg=PAPER)
            host.grid(row=index, column=0, sticky="ew", pady=(px(pad), 0))
            for col, (key, name, weight, vals) in enumerate(fields):
                host.columnconfigure(col, weight=weight, uniform="cols")
                space = (px(6) if col else 0, px(6) if col < len(fields) - 1 else 0)
                self.label(host, name, 12, color=MUTED).grid(
                    row=0, column=col, padx=space, sticky="w", pady=(0, px(4))
                )
                self.input(host, key, vals).grid(row=1, column=col, padx=space, sticky="ew")
            return host

        def file_row(body, index, key):
            host = tk.Frame(body, bg=PAPER)
            host.grid(row=index, column=0, sticky="ew", pady=(px(4), 0))
            host.columnconfigure(0, weight=1)
            self.input(host, key).grid(row=0, column=0, sticky="ew")
            self.button(host, tr("Browse", "浏览"), lambda: self.choose(key)).grid(
                row=0, column=1, sticky="ns", padx=(px(8), 0)
            )
            return host

        _, a = group(0, tr("Ephemeris and time", "星历与时间"), "RINEX 2.x  GPS NAV")
        file_row(a, 0, "nav")
        row(
            a,
            1,
            [
                ("start", tr("Start (GPS time)", "起点（GPS 时）"), 2, None),
                ("seconds", tr("Duration (s)", "时长（s）"), 1, None),
            ],
            8,
        )
        heading, b = group(1, tr("Receiver", "接收机位置"))
        for key, title in [
            ("motion", tr("Track CSV", "导入轨迹")),
            ("static", tr("Static", "静态坐标")),
        ]:
            btn = ttk.Radiobutton(
                heading, variable=self.form["mode"], value=key, text=title, command=self.mode_view
            )
            btn.pack(side="right", padx=(px(12), 0))
            self.controls.append(btn)
            setattr(self, "mode_" + key, btn)
        self.static_panel = row(
            b,
            0,
            [
                ("lat", tr("Latitude (°)", "纬度（°）"), 1, None),
                ("lon", tr("Longitude (°)", "经度（°）"), 1, None),
                ("height", tr("Height (m)", "椭球高（m）"), 1, None),
            ],
        )
        self.motion_panel = tk.Frame(b, bg=PAPER)
        self.motion_panel.columnconfigure(0, weight=1)
        self.motion_panel.grid(row=0, column=0, sticky="ew", pady=(px(4), 0))
        self.label(
            self.motion_panel, "t_s, lat_deg, lon_deg, h_m", 12, color=MUTED, mono=True
        ).grid(row=0, column=0, sticky="w")
        file_row(self.motion_panel, 1, "track")
        _, c = group(
            2,
            tr("Signal model", "采样与传播"),
            tr("I/Q   ·   8 bits each", "I/Q 交织   ·   各 8 位"),
        )
        row(
            c,
            0,
            [
                ("fs_mhz", tr("Rate (MS/s)", "采样率（MS/s）"), 1, (4, 5, 6, 8, 10, 12, 16)),
                ("step_ms", tr("Step (ms)", "插值间隔（ms）"), 1, (1, 2, 5, 10, 20)),
                ("mask_deg", tr("Mask (°)", "截止仰角（°）"), 1, None),
            ],
        )
        options = tk.Frame(c, bg=PAPER)
        options.grid(row=1, column=0, pady=(px(8), px(4)), sticky="ew")
        for i, (key, label) in enumerate(
            [
                ("noise", tr("White noise", "高斯白噪声")),
                ("atmosphere", tr("Atmospheric delay", "电离层与对流层延迟")),
            ]
        ):
            options.columnconfigure(i, weight=1, uniform="option")
            btn = ttk.Checkbutton(
                options, text=label, variable=self.form[key], command=self.noise_view
            )
            btn.grid(row=0, column=i, sticky="w", padx=(px(4 * i), 0))
            self.controls.append(btn)
            setattr(self, "check_" + key, btn)
        row(
            c,
            2,
            [
                ("cn0", tr("C/N₀ per SV (dB-Hz)", "单星载噪比（dB-Hz）"), 1, None),
                ("seed", tr("Noise seed", "随机种子"), 1, None),
            ],
        )
        _, d = group(
            3, tr("Output folder", "输出目录"), tr("Existing runs are kept", "同名任务自动编号")
        )
        file_row(d, 0, "output")
        name = tk.Frame(d, bg=PAPER)
        name.grid(row=1, column=0, sticky="ew", pady=(px(8), 0))
        name.columnconfigure(1, weight=1)
        self.label(name, tr("Run name", "任务名称"), 13, color=MUTED).grid(
            row=0, column=0, padx=(0, px(12))
        )
        self.input(name, "name").grid(row=0, column=1, sticky="ew")
        self.label(
            d,
            tr("Saves signal.iq, truth tables and SHA-256", "保存 signal.iq、仿真真值表和校验值"),
            12,
            color=MUTED,
        ).grid(row=2, column=0, sticky="w", pady=(px(8), 0))

    def mousewheel(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if (
            not widget
            or not str(widget).startswith(str(self.scroll))
            or not self.bar.winfo_ismapped()
        ):
            return
        direction = -1 if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0 else 1
        self.scroll_to("scroll", direction, "units")

    def metrics_row(self, parent, labels, row=0, size=23):
        px = self.px
        holder = tk.Frame(parent, bg=PAPER)
        holder.grid(row=row, column=0, sticky="ew", pady=(px(12), px(12)))
        result = []
        for i, label in enumerate(labels):
            holder.columnconfigure(i, weight=1, uniform="metric")
            cell = tk.Frame(holder, bg=PAPER)
            cell.grid(row=0, column=i, sticky="nsew")
            if i:
                tk.Frame(cell, width=1, bg=RULE).pack(
                    side="left", fill="y", pady=px(4), padx=(0, px(16))
                )
            self.label(cell, label, 13, color=MUTED).pack(anchor="w")
            number = self.label(
                cell, "—", size, color=TEAL if i == 0 else INK, strong=True, mono=True
            )
            number.pack(anchor="w", pady=(px(4), 0))
            result.append(number)
        return result

    def views(self):
        px = self.px
        host = tk.Frame(self.mid, bg=PAPER, padx=px(20), pady=px(12))
        host.grid(row=0, column=1, sticky="nsew")
        host.rowconfigure(2, weight=1)
        host.columnconfigure(0, weight=1)
        tabbar = tk.Frame(host, bg=PAPER)
        tabbar.grid(row=0, column=0, sticky="ew")
        tabbar.columnconfigure(2, weight=1)
        self.tabs = []
        self.tab_rules = []
        self.panels = []
        for i, title in enumerate([tr("Scenario", "仿真预览"), tr("Samples", "样点检查")]):
            tab = self.button(tabbar, title, lambda idx=i: self.switch(idx), "Tab", lock=False)
            tab.grid(row=0, column=i, sticky="ew", ipadx=px(4))
            self.tabs.append(tab)
            rule = tk.Frame(tabbar, bg=PAPER, height=px(3))
            rule.grid(row=1, column=i, sticky="ew", padx=px(8))
            self.tab_rules.append(rule)
            panel = tk.Frame(host, bg=PAPER)
            panel.grid(row=2, column=0, sticky="nsew")
            panel.columnconfigure(0, weight=1)
            panel.grid_propagate(False)
            self.panels.append(panel)
        self.badge = self.label(tabbar, color=MUTED)
        self.badge.grid(row=0, column=2, sticky="e")
        self.line(host).grid(row=1, column=0, sticky="ew")
        self.scenario_tab(self.panels[0])
        self.samples_tab(self.panels[1])

    def scenario_tab(self, parent):
        px = self.px
        parent.rowconfigure(3, weight=1)
        self.metrics = self.metrics_row(
            parent,
            tr(
                ("Satellites", "Start PDOP", "File size", "Free space"),
                ("可用卫星", "起点 PDOP", "预计大小", "可用空间"),
            ),
        )
        self.line(parent).grid(row=1, column=0, sticky="ew")
        cap = tk.Frame(parent, bg=PAPER)
        cap.grid(row=2, column=0, sticky="ew", pady=(px(12), px(8)))
        self.label(cap, tr("Sky at start", "起点卫星分布"), 16, color=INK, strong=True).pack(
            side="left"
        )
        self.mask_label = self.label(cap, color=MUTED, size=12)
        self.mask_label.pack(side="right")
        data = tk.Frame(parent, bg=PAPER)
        data.grid(row=3, column=0, sticky="nsew")
        data.rowconfigure(0, weight=1)
        data.columnconfigure(0, weight=3, minsize=px(214))
        data.columnconfigure(1, weight=2, minsize=px(304))
        self.sky = Chart(data, self, "sky")
        self.sky.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        table_holder = tk.Frame(data, bg=PAPER)
        table_holder.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        table_holder.columnconfigure(0, weight=1)
        table_holder.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(
            table_holder,
            columns=("prn", "az", "el", "fd"),
            show="headings",
            height=1,
            selectmode="browse",
            takefocus=True,
        )
        for key, title, width, anchor in [
            ("prn", "PRN", 52, "center"),
            ("az", tr("Az (°)", "方位（°）"), 70, "e"),
            ("el", tr("El (°)", "仰角（°）"), 70, "e"),
            ("fd", tr("Doppler (Hz)", "多普勒（Hz）"), 104, "e"),
        ]:
            self.table.column(
                key, width=px(width), anchor=anchor, minwidth=px(width - 8), stretch=True
            )
            self.table.heading(key, text=title, anchor=anchor)
        self.table.tag_configure("alt", background=WASH)
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.bind("<<TreeviewSelect>>", self.table_changed)
        self.sat_bar = ttk.Scrollbar(table_holder, orient="vertical", command=self.table.yview)
        self.sat_bar.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=self.sat_bar.set)
        legend = tk.Frame(parent, bg=PAPER)
        legend.grid(row=4, column=0, sticky="ew", pady=(px(8), px(12)))
        from .ui_charts import LOW

        self.label(legend, tr("Teal ≥ 30°", "青绿 ≥ 30°"), 12, color=TEAL).pack(
            side="left", padx=(px(16), px(12))
        )
        self.label(legend, tr("Blue < 30°", "蓝色 < 30°"), 12, color=LOW).pack(side="left")
        self.prn_label = self.label(
            legend, tr("Select a satellite to locate it", "选择卫星以核对天图"), 12, color=MUTED
        )
        self.prn_label.pack(side="right")
        self.line(parent).grid(row=5, column=0, sticky="ew")
        lower = tk.Frame(parent, bg=PAPER, height=px(124))
        lower.grid(row=6, column=0, sticky="ew", pady=(px(12), 0))
        lower.grid_propagate(False)
        lower.rowconfigure(0, weight=1)
        lower.columnconfigure(0, weight=2, minsize=px(184))
        lower.columnconfigure(1, weight=3, minsize=px(320))
        self.route = Chart(lower, self, "route", WASH)
        self.route.grid(row=0, column=0, sticky="nsew", padx=(0, px(16)))
        detail = tk.Frame(lower, bg=PAPER)
        detail.grid(row=0, column=1, sticky="ew")
        self.scene_title = self.label(detail, "", 15, color=INK, strong=True)
        self.scene_title.pack(anchor="w")
        self.details = []
        for _ in range(3):
            val = self.label(detail, size=13, color=TEXT)
            val.pack(anchor="w", pady=(px(4), 0))
            self.details.append(val)

    def samples_tab(self, parent):
        px = self.px
        parent.rowconfigure(8, weight=1)
        head = tk.Frame(parent, bg=PAPER)
        head.grid(row=0, column=0, sticky="ew", pady=(px(16), 0))
        self.label(
            head, tr("Receiver settings", "接收机输入参数"), 16, strong=True, color=INK
        ).pack(side="left")
        self.file_note = self.label(head, "", 12, color=TEAL)
        self.file_note.pack(side="right")
        self.file_values = self.metrics_row(
            parent,
            tr(
                ("Data format", "Rate (MS/s)", "LO (MHz)"),
                ("样点格式", "采样率（MS/s）", "本振（MHz）"),
            ),
            row=1,
        )
        path = tk.Frame(parent, bg=PAPER)
        path.grid(row=2, column=0, sticky="ew", pady=(0, px(16)))
        path.columnconfigure(0, weight=1)
        self.file_path = tk.StringVar(self.root)
        self.file_entry = ttk.Entry(
            path, state="readonly", width=2, textvariable=self.file_path, font=self.font(13)
        )
        self.file_entry.grid(row=0, column=0, sticky="ew")
        self.copy_path = self.button(path, tr("Copy path", "复制路径"), self.copy_file_path)
        self.copy_path.grid(row=0, column=1, sticky="ns", padx=(px(8), 0))
        self.line(parent).grid(row=3, column=0, sticky="ew")
        cap = tk.Frame(parent, bg=PAPER)
        cap.grid(row=4, column=0, sticky="ew", pady=(px(16), 0))
        self.label(cap, tr("Sample statistics", "样点统计"), 16, color=INK, strong=True).pack(
            side="left"
        )
        self.sample_desc = self.label(cap, "", 12, color=MUTED)
        self.sample_desc.pack(side="right")
        self.sample_metrics = self.metrics_row(
            parent,
            tr(
                ("Complex samples", "I std. dev.", "Q std. dev.", "Rail fraction"),
                ("复样点数", "I 标准差", "Q 标准差", "边界占比"),
            ),
            row=5,
            size=18,
        )
        self.label(
            parent,
            tr(
                "Statistics use up to 50 ms from the start, middle and end.",
                "统计值取自文件首、中、尾各不超过 50 ms 的样点。",
            ),
            12,
            color=MUTED,
        ).grid(row=6, column=0, sticky="w", pady=(0, px(12)))
        self.line(parent).grid(row=7, column=0, sticky="ew")
        self.psd = Chart(parent, self, "spectrum")
        self.psd.grid(row=8, column=0, sticky="nsew", pady=(px(12), 0))

    def footer(self):
        px = self.px
        footer = tk.Frame(self.shell, bg=PAPER, padx=px(20), pady=px(12))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self.status = self.label(footer, "", 13, color=TEXT, width=1)
        self.status.grid(row=0, column=0, sticky="ew", padx=(0, px(12)))
        self.status.bind(
            "<Configure>", lambda e: self.status.configure(wraplength=max(e.width - 2, 1))
        )
        self.progress = ttk.Progressbar(
            footer, orient="horizontal", maximum=100, mode="determinate"
        )
        self.progress.grid(row=1, column=0, sticky="ew", padx=(0, px(20)), pady=(px(4), 0))
        self.progress.grid_remove()
        self.refresh = self.button(footer, tr("Preview", "更新预览"), self.preview)
        self.load_result = self.button(footer, tr("Open run", "载入结果"), self.result_dialog)
        self.open_result = self.button(footer, tr("Open folder", "打开目录"), self.open_folder)
        self.cancel_btn = self.button(footer, tr("Cancel", "取消"), self.cancel, "Stop", lock=False)
        self.start_btn = self.button(footer, tr("Generate I/Q", "开始生成"), self.start, "Primary")
        for i, button in enumerate(
            (self.refresh, self.load_result, self.open_result, self.cancel_btn, self.start_btn), 1
        ):
            button.grid(
                row=0,
                column=i,
                rowspan=2,
                sticky="ns",
                padx=(px(8), 0),
                ipadx=px(12 if i == 5 else 4),
                ipady=px(4),
            )
