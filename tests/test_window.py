"""Set GPSL1_GUI_TESTS=1 on a machine with a display and Tk."""

import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from gpsl1.i18n import language
from gpsl1.scene import Settings


@unittest.skipUnless(os.environ.get("GPSL1_GUI_TESTS") == "1", "requires a Tk display")
class Desktop(unittest.TestCase):
    def test_window(self):
        from gpsl1.window import make_window, read_result

        previous = language.get()
        self.addCleanup(language.set, previous)
        app = make_window(Settings.load("short"), "en")
        root = app.root
        self.addCleanup(root.destroy)
        errors = []
        root.report_callback_exception = lambda _type, value, _trace: errors.append(str(value))

        def pump():
            root.update_idletasks()
            root.update()
            self.assertEqual(errors, [])

        def finish():
            timeout = time.monotonic() + 120
            while app.busy and time.monotonic() < timeout:
                pump()
                time.sleep(0.015)
            self.assertFalse(app.busy)
            pump()

        pump()
        self.assertTrue(app.fields["nav"].winfo_ismapped())
        self.assertEqual(len(app.table.get_children()), 10)
        app.select_prn("G04")
        pump()
        self.assertEqual(app.sky.selected, "G04")
        self.assertEqual(len(app.sky.centers), 10)
        prn, x, y, _ = app.sky.centers[0]
        self.assertEqual(app.sky.hit(x, y), prn)
        root.geometry(f"{app.px(1040)}x{app.px(648)}")
        pump()
        if app.bar.winfo_ismapped():
            app.scroll_to("moveto", 1)
            pump()
            self.assertGreater(app.offset, 0)
            app.scroll_to("moveto", 0)
        app.mode_motion.invoke()
        pump()
        self.assertTrue(app.motion_panel.winfo_ismapped())
        app.check_noise.invoke()
        self.assertTrue(app.fields["seed"].instate(["disabled"]))
        app.load_config("motion")
        app.lang_btn.invoke()
        pump()
        self.assertEqual(language.get(), "zh")
        self.assertEqual(app.parse(), Settings.load("motion"))
        app.form["seconds"].set("0")
        self.assertIsNone(app.preview_scene)
        app.refresh.invoke()
        self.assertEqual(app.status_kind, "error")
        self.assertIsNone(app.result)

        with tempfile.TemporaryDirectory() as work:
            cfg = replace(Settings.load("short"), output=work, seconds=0.021)
            app.set_form(cfg)
            app.start_btn.invoke()
            self.assertTrue(app.busy)
            app.cancel_btn.invoke()
            finish()
            self.assertIsNone(app.result)
            self.assertEqual(list(Path(work).rglob("*.part")), [])
            self.assertEqual(list(Path(work).rglob("signal.iq")), [])
            app.start_btn.invoke()
            finish()
            self.assertEqual(app.status_kind, "ok", app.status.cget("text"))
            self.assertEqual(app.active, 1)
            self.assertEqual((app.result / "signal.iq").stat().st_size, cfg.byte_count)
            self.assertIsNotNone(app.psd.data)
            folder = app.result
            app.lang_btn.invoke()
            pump()
            self.assertEqual(app.result, folder)
            self.assertEqual(app.active, 1)
            app.load_config("short")
            self.assertIsNone(app.result)
            app.show_result(folder, restore=True)
            self.assertEqual(app.parse(), cfg)
            self.assertEqual(app.result, folder)
            (folder / "signal.iq").write_bytes(b"\x00")
            with self.assertRaises(ValueError):
                read_result(folder)
            app.show_result(folder)
            self.assertIsNone(app.result)
            self.assertEqual(app.status_kind, "error")
            pump()
