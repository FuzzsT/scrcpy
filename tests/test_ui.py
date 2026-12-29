import os
import tkinter as tk
import unittest
from unittest.mock import patch
from aio_core import Device
from aio_ui import preferred_selection, display_state
from aio import App


class SelectionTests(unittest.TestCase):
    def test_auto_select_only_new_single_ready_device(self):
        a = Device("a", "device", "TV", "TCP / other")
        b = Device("b", "offline", "Phone", "USB")
        self.assertEqual(preferred_selection([], {"a": a, "b": b}, {"a"}), ["a"])
        self.assertEqual(preferred_selection([], {"a": a}, set()), [])
        self.assertEqual(preferred_selection(["b"], {"a": a, "b": b}, {"a"}), ["b"])
        self.assertEqual(preferred_selection([], {"a": a, "b": Device("b", "device", "Phone", "USB")}, {"a", "b"}), [])
        self.assertEqual(display_state("unauthorized"), "Approve USB")


class DesktopSmokeTests(unittest.TestCase):
    def test_main_window_and_selection(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            if os.name == "nt":
                raise
            self.skipTest(f"No graphical display: {exc}")
        app = None
        try:
            with patch.object(App, "refresh"), patch.object(App, "auto_refresh"), patch.object(App, "tick"):
                app = App(root)
                root.update()
                self.assertEqual(len(app.pages), 6)
                self.assertTrue(all(b.instate(["disabled"]) for b in app.device_buttons))
                dev = Device("192.168.1.25:5555", "device", "V_BOX14", "TCP / other")
                app.show_devices([dev])
                root.update()
                self.assertEqual(app.tree.selection(), (dev.serial,))
                self.assertEqual(app.selection_status.get(), dev.model)
                self.assertTrue(all(b.instate(["!disabled"]) for b in app.device_buttons))
                for name in ("mirror", "tv", "network", "tools", "home"):
                    app.show_page(name)
                    root.update()
                    self.assertEqual(app.notebook.select(), str(app.pages[name]))
                app.toggle_logs(True)
                root.update()
                self.assertTrue(app.log_area.winfo_ismapped())
                app.toggle_logs(False)
                app.open_video_dialog()
                root.update()
                self.assertTrue(app.video_dialog.win.winfo_exists())
                app.video_dialog.close()
                app.show_devices([])
                root.update()
                self.assertTrue(all(b.instate(["disabled"]) for b in app.device_buttons))
        finally:
            if app is not None:
                app.pool.shutdown(wait=False, cancel_futures=True)
            root.destroy()
