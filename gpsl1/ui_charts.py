"""Resize-aware instrument plots. All marks are calculated from the active data."""

import math
import tkinter as tk

import numpy as np

from .i18n import tr
from .physics import enu_basis

INK = "#172d40"
TEXT = "#3f5363"
MUTED = "#596b79"
HEADER = "#122d40"
PAPER = "#ffffff"
BG = "#f0f3f5"
WASH = "#f5f8fa"
RULE = "#dce4e9"
BORDER = "#c7d2da"
TEAL = "#007468"
PRESSED = "#005e55"
PALE = "#e2f3f1"
LOW = "#33679a"
ALERT = "#a6322a"
WARN = "#8b5308"


def spectrum(path, fs):
    """Two-sided Hann periodogram averaged over at most 65,536 complex samples."""
    raw = np.fromfile(path, dtype=np.int8, count=2 * 65536)
    if len(raw) < 8 or len(raw) % 2:
        raise ValueError(tr("Incomplete sample pairs", "复样点数据不完整"))
    pair = raw.reshape(-1, 2)
    size = min(1024, len(pair))
    samples = (pair[:, 0] + 1j * pair[:, 1])[: len(pair) // size * size].reshape(-1, size)
    window = np.hanning(size)
    psd = np.abs(np.fft.fft(samples * window, axis=1)) ** 2
    power = np.fft.fftshift(np.mean(psd, axis=0)) / (np.sum(window**2) * fs)
    freq = np.fft.fftshift(np.fft.fftfreq(size, 1 / fs)) / 1e6
    return freq, 10 * np.log10(power + 1e-25)


class Chart(tk.Canvas):
    """A canvas that redraws from data on resize, never from scaled screenshots."""

    def __init__(self, parent, ui, kind, bg=PAPER):
        super().__init__(parent, bg=bg, width=1, height=1, borderwidth=0, highlightthickness=0)
        self.ui = ui
        self.kind = kind
        self.data = None
        self.selected = None
        self.centers = []
        self.bind("<Configure>", self.render)
        if kind == "sky":
            self.bind("<Button-1>", self.pick)
            self.bind("<Motion>", self.point_cursor)

    def point_cursor(self, event):
        found = self.hit(event.x, event.y)
        self.configure(cursor="hand2" if found else "")

    def hit(self, x, y):
        for key, u, v, r in self.centers:
            if math.hypot(x - u, y - v) <= r:
                return key
        return None

    def pick(self, event):
        found = self.hit(event.x, event.y)
        if found:
            self.ui.select_prn(found)

    def show(self, data):
        self.data = data
        self.render()

    def render(self, _event=None):
        self.delete("all")
        self.centers = []
        w, h = self.winfo_width(), self.winfo_height()
        if w < 40 or h < 40:
            return
        if self.data is None:
            if self.kind == "spectrum":
                self.text(
                    w / 2,
                    h / 2,
                    tr(
                        "Generate or open a run to see its spectrum", "生成或打开样点文件后显示频谱"
                    ),
                    14,
                    MUTED,
                )
            return
        getattr(self, "draw_" + self.kind)(w, h)

    def text(self, x, y, content, size=13, color=TEXT, anchor="center", mono=False, strong=False):
        return self.create_text(
            x, y, text=content, fill=color, anchor=anchor, font=self.ui.font(size, strong, mono)
        )

    def circle(self, x, y, r, outline=RULE, fill="", width=1, **attrs):
        return self.create_oval(
            x - r, y - r, x + r, y + r, outline=outline, fill=fill, width=width, **attrs
        )

    def draw_sky(self, w, h):
        px = self.ui.px
        rows, mask = self.data
        cx, cy = w / 2, h / 2
        compact = min(cx, cy) < px(112)
        margin = px(17 if compact else 26)
        compass = px(10 if compact else 15)
        radius = min(cx, cy) - margin
        if radius < px(23):
            return

        def point(az, ratio):
            a = math.radians(az)
            return cx + radius * ratio * math.sin(a), cy - radius * ratio * math.cos(a)

        self.circle(cx, cy, radius, BORDER, WASH)
        self.circle(cx, cy, radius * (1 - mask / 90), "#c3d8dd", PAPER, dash=(3, 3))
        for angle in range(0, 360, 30):
            self.create_line(cx, cy, *point(angle, 1), fill=RULE)
        for angle in range(0, 360, 5):
            tick = px(7 if angle % 30 == 0 else 3)
            self.create_line(*point(angle, 1 - tick / radius), *point(angle, 1), fill=BORDER)
        for angle, name in enumerate(tr(["N", "E", "S", "W"], ["北", "东", "南", "西"])):
            self.text(
                *point(angle * 90, 1 + compass / radius),
                name,
                11 if compact else 13,
                INK,
                strong=True,
            )
        for elevation in (30, 60):
            self.circle(cx, cy, radius * (1 - elevation / 90), BORDER)
        self.circle(cx, cy, px(2), MUTED, MUTED)
        # Place identifiers near the actual projected satellite. A short line
        # preserves the true position when two labels would otherwise overlap.
        labels = []
        r = px(16) if radius >= px(136) else px(14)
        if compact:
            r = min(px(10), max(px(6), round(radius * 0.165)))
        for item in rows:
            sat = f"G{item['prn']:02}"
            x, y = point(item["az"], 1 - item["el"] / 90)
            color = TEAL if item["el"] >= 30 else LOW
            u, v = x, y
            for step in range(80):
                if (
                    r + 2 < u < w - r - 2
                    and r + 2 < v < h - r - 2
                    and all(math.hypot(u - a, v - b) > 2 * r + px(4) for a, b in labels)
                    and all(
                        math.hypot(u - a, v - b) > r + px(8)
                        for a, b in (point(deg, 1 + compass / radius) for deg in range(0, 360, 90))
                    )
                ):
                    break
                distance = px(6) * math.sqrt(step + 1)
                u, v = x + distance * math.cos(step * 2.4), y + distance * math.sin(step * 2.4)
            if (u, v) != (x, y):
                self.create_line(x, y, u, v, fill=color, width=px(1))
                self.circle(x, y, px(2), color, color)
            labels.append((u, v))
            self.centers.append((sat, u, v, r))
            if self.selected == sat:
                self.circle(u, v, r + px(4), color, PAPER, px(2))
            self.circle(u, v, r, PAPER, color)
            if compact:
                self.text(
                    u, v, str(item["prn"]), 9 if r >= px(8) else 8, PAPER, mono=True, strong=True
                )
            else:
                self.text(u, v, sat, 12 if r >= px(15) else 11, PAPER, mono=True, strong=True)
        if compact:
            return
        for elevation in (30, 60):
            for angle in (320, 40, 140, 220):
                u, v = point(angle, 1 - elevation / 90)
                if all(math.hypot(u - a, v - b) > r + px(15) for a, b in labels):
                    self.text(u, v - px(6), f"{elevation}°", 11, MUTED, mono=True)
                    break

    def draw_route(self, w, h):
        px = self.ui.px
        track = self.data
        times = np.linspace(0, track.duration, 401)
        local = (track(times) - track(0.0)) @ enu_basis(track.start).T
        spans = np.ptp(local[:, :2], axis=0)
        if max(spans) < 0.001:
            x, y = w / 2, h / 2
            self.create_line(x - px(42), y, x + px(42), y, fill=BORDER)
            self.create_line(x, y - px(30), x, y + px(30), fill=BORDER)
            self.circle(x, y, px(20), "#a7d3ce")
            self.circle(x, y, px(6), PAPER, TEAL)
            self.text(w - px(12), px(10), tr("Stationary", "静态坐标"), 12, MUTED, "ne")
            return
        e, n = local[:, 0], local[:, 1]
        f = min((w - px(56)) / max(0.001, spans[0]), (h - px(52)) / max(0.001, spans[1]))
        x = w / 2 + f * (e - (e.max() + e.min()) / 2)
        y = h / 2 - f * (n - (n.max() + n.min()) / 2)
        for i in range(1, 6):
            self.create_line(w * i / 6, 0, w * i / 6, h, fill=RULE, dash=(2, 4))
        for i in range(1, 4):
            self.create_line(0, h * i / 4, w, h * i / 4, fill=RULE, dash=(2, 4))
        self.create_line(
            *np.column_stack((x, y)).ravel(), fill=TEAL, width=px(3), joinstyle="round"
        )
        for index, label, shade in ((0, tr("Start", "起点"), TEAL), (-1, tr("End", "终点"), LOW)):
            self.circle(x[index], y[index], px(5), PAPER, shade, px(2))
            self.text(
                x[index], y[index] + (px(14) if y[index] < h - px(22) else -px(14)), label, 12, TEXT
            )
        self.text(w - px(10), px(8), "N ↑   E →", 11, MUTED, "ne", mono=True)

    def draw_spectrum(self, w, h):
        px = self.ui.px
        x, y = self.data
        left, right, top, bottom = px(60), w - px(24), px(32), h - px(48)
        if right <= left or bottom <= top:
            return
        min_y, max_y = float(min(y)), float(max(y))
        margin = max((max_y - min_y) * 0.12, 0.1)
        lo, hi = min_y - margin, max_y + margin
        half = abs(float(x[0]))
        self.text(
            0,
            px(4),
            tr("Power spectral density", "功率谱密度") + "   dB (count²/Hz)",
            12,
            MUTED,
            "nw",
        )
        self.text(right, px(4), tr("Hann window", "汉宁窗"), 12, MUTED, "ne")
        for i in range(5):
            yy = top + (bottom - top) * i / 4
            self.create_line(left, yy, right, yy, fill=RULE)
            self.text(left - px(8), yy, f"{hi - (hi - lo) * i / 4:.1f}", 12, MUTED, "e", mono=True)
            xx = left + (right - left) * i / 4
            self.create_line(xx, top, xx, bottom, fill=BORDER if i == 2 else RULE, dash=(3, 4))
            self.text(xx, bottom + px(14), f"{(i - 2) * half / 2:g}", 12, MUTED, mono=True)
        self.text(
            (left + right) / 2,
            h - px(8),
            tr("Baseband frequency (MHz)", "基带频率（MHz）"),
            12,
            MUTED,
        )
        xx = left + (right - left) * (x + half) / (2 * half)
        yy = bottom - (bottom - top) * (y - lo) / (hi - lo)
        points = np.column_stack((xx, yy)).ravel().tolist()
        self.create_polygon(left, bottom, *points, right, bottom, outline="", fill="#e1f3f1")
        self.create_line(*points, fill=TEAL, width=max(1, self.ui.scale * 1.25))
