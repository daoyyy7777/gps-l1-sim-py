"""Tk styles shared by the editor, the sky plot and the file inspector."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from .i18n import tr
from .lnav import ca
from .ui_charts import BG, BORDER, HEADER, INK, MUTED, PALE, PAPER, PRESSED, RULE, TEAL, TEXT, WASH


def choose_fonts(root):
    installed = set(tkfont.families(root))

    def pick(names, fallback):
        return next((f for f in names if f in installed), fallback)

    latin = pick(("Segoe UI", "SF Pro Text", "DejaVu Sans"), "TkDefaultFont")
    cjk = pick(("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei"), latin)
    mono = pick(("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono"), "Courier")
    return latin, cjk, mono


def rounded(root, fill, line, radius):
    """Stretchable bitmap for a native ttk button. No image dependency."""
    side = radius * 2 + 4
    img = tk.PhotoImage(master=root, width=side, height=side)
    for y in range(side):
        for x in range(side):
            dx = max(radius - x - 0.5, x + 0.5 - (side - radius), 0)
            dy = max(radius - y - 0.5, y + 0.5 - (side - radius), 0)
            if dx * dx + dy * dy <= radius * radius:
                outer = (
                    min(x, y, side - x - 1, side - y - 1) < 1
                    or dx * dx + dy * dy > (radius - 1) ** 2
                )
                img.put(line if outer else fill, (x, y))
    return img


class Style:
    def __init__(self, root):
        self.root = root
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.latin, self.cjk, self.mono = choose_fonts(root)
        self.scale = max(
            0.88,
            min(
                root.winfo_fpixels("1i") / 96,
                (root.winfo_screenwidth() - 32) / 1040,
                (root.winfo_screenheight() - 92) / 644,
                2.0,
            ),
        )
        self.images = []
        variants = {
            "Plain": (PAPER, BORDER, INK, WASH, "#e6ebef"),
            "Primary": (TEAL, TEAL, PAPER, "#00695f", PRESSED),
            "Top": ("#203f53", "#466073", PAPER, "#2e5168", "#0c2333"),
            "Tab": (PAPER, PAPER, MUTED, WASH, BG),
            "Current": (PAPER, PAPER, TEAL, PALE, PALE),
            "Stop": (PAPER, "#d1a29c", "#9d3329", "#fbefec", "#fee1db"),
        }
        for name, (fill, border, fg, hover, pressed) in variants.items():
            self.variant(name, fill, border, fg, hover, pressed)
        self.setup()

    def px(self, size):
        return round(size * self.scale)

    def font(self, size, strong=False, mono=False):
        # Keep Chinese text in a CJK family with complete glyphs.
        family = self.mono if mono else tr(self.latin, self.cjk)
        return (family, -self.px(size), "bold" if strong else "normal")

    def variant(self, name, fill, border, fg, hover, pressed):
        st = self.style
        radius = self.px(7)
        edge = TEAL if name != "Primary" else INK
        if name == "Top":
            edge = "#b6ece5"
        base, active, down, focus, off = [
            rounded(self.root, bg, stroke, radius)
            for bg, stroke in [
                (fill, border),
                (hover, edge),
                (pressed, edge),
                (fill, edge),
                (HEADER, HEADER) if name == "Top" else (WASH, RULE),
            ]
        ]
        self.images.extend((base, active, down, focus, off))
        element = name + ".surface"
        st.element_create(
            element,
            "image",
            base,
            ("disabled", off),
            ("pressed", down),
            ("active", active),
            ("focus", focus),
            border=radius + 1,
            padding=0,
            sticky="nsew",
        )
        style = name + ".TButton"
        st.layout(
            style,
            [
                (
                    element,
                    {
                        "sticky": "nsew",
                        "children": [
                            (
                                "Button.padding",
                                {
                                    "sticky": "nsew",
                                    "children": [("Button.label", {"sticky": "nsew"})],
                                },
                            )
                        ],
                    },
                )
            ],
        )
        st.configure(
            style,
            foreground=fg,
            borderwidth=0,
            anchor="center",
            background=HEADER if name == "Top" else PAPER,
            width=0,
            padding=(self.px(14), self.px(8)),
            focuscolor=edge,
        )
        st.map(style, foreground=[("disabled", "#8899a4")], background=[])

    def setup(self):
        st, px = self.style, self.px
        for name in ("Plain", "Primary", "Stop", "Top", "Tab", "Current"):
            st.configure(name + ".TButton", font=self.font(14, name in ("Primary", "Current")))
        for name in ("TEntry", "TCombobox"):
            st.configure(
                name,
                fieldbackground=PAPER,
                background=WASH,
                bordercolor=BORDER,
                darkcolor=PAPER,
                lightcolor=PAPER,
                arrowcolor=TEXT,
                arrowsize=px(14),
                foreground=INK,
                insertcolor=INK,
                padding=(px(7), px(5)),
            )
            st.map(
                name,
                fieldbackground=[("disabled", WASH), ("readonly", PAPER)],
                foreground=[("disabled", MUTED)],
                bordercolor=[("focus", TEAL), ("active", MUTED)],
                lightcolor=[("focus", PALE)],
                darkcolor=[("focus", PALE)],
                selectbackground=[("readonly", PAPER), ("focus", TEAL)],
                selectforeground=[("readonly", INK), ("focus", PAPER)],
            )
        for name in ("TRadiobutton", "TCheckbutton"):
            st.configure(
                name,
                background=PAPER,
                foreground=TEXT,
                font=self.font(13),
                focuscolor=TEAL,
                indicatorbackground=PAPER,
                indicatorforeground=TEAL,
                indicatormargin=(0, 0, px(5), 0),
                padding=0,
            )
            st.map(
                name,
                background=[("active", PAPER)],
                foreground=[("disabled", MUTED), ("active", TEAL)],
                indicatorbackground=[("selected", PALE)],
            )
        st.configure(
            "Treeview",
            font=self.font(14, mono=True),
            rowheight=px(28),
            background=PAPER,
            fieldbackground=PAPER,
            borderwidth=0,
            foreground=INK,
            lightcolor=PAPER,
            darkcolor=PAPER,
        )
        st.configure(
            "Treeview.Heading",
            font=self.font(12, True),
            background=BG,
            foreground=TEXT,
            padding=(px(6), px(5)),
            borderwidth=0,
            relief="flat",
        )
        st.map(
            "Treeview",
            background=[("selected", "focus", "#ccece8"), ("selected", PALE)],
            foreground=[("selected", PRESSED)],
        )
        st.map("Treeview.Heading", background=[("active", BG)])
        st.configure(
            "Vertical.TScrollbar",
            background=BORDER,
            arrowcolor=MUTED,
            troughcolor=WASH,
            bordercolor=WASH,
            lightcolor=BORDER,
            darkcolor=BORDER,
            gripcount=0,
            arrowsize=px(12),
            borderwidth=0,
        )
        st.configure(
            "Horizontal.TProgressbar",
            troughcolor=RULE,
            background=TEAL,
            lightcolor=TEAL,
            darkcolor=TEAL,
            borderwidth=0,
            bordercolor=RULE,
        )
        self.root.option_add("*TCombobox*Listbox.font", self.font(14))


def waveform(parent, ui):
    """The header mark uses real chips from G01 rather than a decorative icon."""
    px = ui.px
    cv = tk.Canvas(
        parent, width=px(48), height=px(36), bg=HEADER, borderwidth=0, highlightthickness=0
    )
    for y, color, prn in [(22, "#76c7bf", 2), (11, "#f1fbfa", 1)]:
        coords = []
        for i, chip in enumerate(ca(prn)[:8]):
            level = px(y - 5 * int(chip))
            coords.extend([px(2 + 5.5 * i), level, px(2 + 5.5 * (i + 1)), level])
        cv.create_line(*coords, fill=color, width=px(2), joinstyle=tk.MITER)
    return cv
