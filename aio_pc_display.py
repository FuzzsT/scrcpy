"""PC-to-Android helpers. Windows owns display extension; Moonlight receives Sunshine streams."""
import ctypes
import os
import webbrowser
from tkinter import ttk
from aio_apps import android_user, activity_query, parse_activities, activity_start
from aio_ui import section, two_columns
from aio_stream_ui import MODES

MOONLIGHT_PACKAGE = 'com.limelight'


def windows_shortcut(key):
    if os.name != 'nt':
        raise OSError('Windows display controls are available on Windows only')
    if key not in ('K', 'P'):
        raise ValueError('Unsupported Windows display shortcut')
    user32 = ctypes.windll.user32
    vk = ord(key)
    user32.keybd_event(0x5B, 0, 0, 0)  # left Windows key
    try:
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)
    finally:
        user32.keybd_event(0x5B, 0, 2, 0)


class PcDisplayPanel:
    def __init__(self, app, frame):
        self.app = app
        ttk.Label(frame, text="Send your PC to Android TV", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        left, right = two_columns(frame)
        live = section(left, "Stream media", "VLC on Android receives video over your local network.")
        live.pack(fill="x", pady=(0, 10))
        for label, mode in zip(("Stream entire desktop", "Stream Chrome / app window", "Play video or VLC playlist"), MODES):
            app.action_button(live, label, lambda m=mode: app.open_stream_dialog(m), primary=True)
        app.action_button(live, "Open stream controls / stop", app.open_stream_dialog)
        miracast = section(right, "Wireless second screen", "Use a Miracast-compatible TV receiver, then select Extend in Windows.")
        miracast.pack(fill="x", pady=(0, 10))
        app.action_button(miracast, "Find wireless displays (Win + K)", lambda: self.shortcut("K"), primary=True)
        app.action_button(miracast, "Choose Extend (Win + P)", lambda: self.shortcut("P"))
        app.action_button(miracast, "Windows display settings", self.open_settings)
        stream = section(right, "Sunshine / Moonlight", "Pair Moonlight with Sunshine. An extended desktop requires a separate real or virtual monitor.")
        stream.pack(fill="x")
        app.action_button(stream, "Open Sunshine control panel", lambda: webbrowser.open("https://localhost:47990"))
        app.action_button(stream, "Launch Moonlight on Android", self.open_moonlight, requires=True)
        app.action_button(stream, "Get Moonlight / setup", lambda: webbrowser.open("https://moonlight-stream.org/"))
        app.action_button(stream, "Get Sunshine", lambda: webbrowser.open("https://github.com/LizardByte/Sunshine"))
        ttk.Label(left, text="For protected video, use the app's supported Cast or renderer option. AIO does not install a virtual display driver.", style="Hint.TLabel", wraplength=265).pack(anchor="w", pady=5)

    def shortcut(self, key):
        try:
            windows_shortcut(key)
        except OSError as exc:
            self.app.log(exc)

    def open_settings(self):
        try:
            os.startfile('ms-settings:display')
        except (OSError, AttributeError) as exc:
            self.app.log(f'Display settings: {exc}')

    def open_moonlight(self):
        if not self.app.ready():
            return
        def task(device):
            user = android_user(self.app.run(self.app.adb, ['-s', device, 'shell', 'am', 'get-current-user']))
            for category in ('android.intent.category.LEANBACK_LAUNCHER', 'android.intent.category.LAUNCHER'):
                try:
                    raw = self.app.run(self.app.adb, ['-s', device, *activity_query(user, MOONLIGHT_PACKAGE, category)])
                    matches = parse_activities(raw, MOONLIGHT_PACKAGE)
                    if matches:
                        result = self.app.run(self.app.adb, ['-s', device, *activity_start(user, MOONLIGHT_PACKAGE, matches[0])])
                        if 'Error:' not in result and 'Exception' not in result:
                            return result
                except RuntimeError:
                    continue
            raise RuntimeError('Moonlight launcher unavailable. Install the official Moonlight app on this Android user first.')
        for device in self.app.selected():
            self.app.submit(f'{device} Moonlight', lambda d=device: task(d))
