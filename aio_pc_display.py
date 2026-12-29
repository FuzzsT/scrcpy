"""PC-to-Android helpers. Windows owns display extension; Moonlight receives Sunshine streams."""
import ctypes
import os
import webbrowser
from tkinter import ttk
from aio_apps import android_user, activity_query, parse_activities, activity_start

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
        ttk.Label(frame, text='PC → Android / second screen', font=('Segoe UI', 13, 'bold')).pack(anchor='w')
        ttk.Button(frame, text='Stream screen / Chrome / VLC playlist',
                   command=app.open_stream_dialog).pack(fill='x', pady=(5, 0))
        miracast = ttk.LabelFrame(frame, text='Windows wireless display (Miracast)', padding=7)
        miracast.pack(fill='x', pady=(8, 4))
        ttk.Label(miracast, text='Enable a compatible Miracast receiver on your TV or phone. Connect in Windows, then choose Extend.', wraplength=355).pack(anchor='w')
        ttk.Button(miracast, text='Find wireless displays (Win + K)', command=lambda: self.shortcut('K')).pack(fill='x', pady=2)
        ttk.Button(miracast, text='Choose Extend (Win + P)', command=lambda: self.shortcut('P')).pack(fill='x', pady=2)
        ttk.Button(miracast, text='Windows display settings', command=lambda: self.open_settings()).pack(fill='x', pady=2)
        stream = ttk.LabelFrame(frame, text='LAN / Wi-Fi streaming', padding=7)
        stream.pack(fill='x', pady=(4, 4))
        ttk.Label(stream, text='Sunshine on PC + Moonlight on Android. Pair in Moonlight, then select Desktop. For a separate desktop, Sunshine needs a real or virtual second Windows display.', wraplength=355).pack(anchor='w')
        ttk.Button(stream, text='Open Sunshine control panel', command=lambda: webbrowser.open('https://localhost:47990')).pack(fill='x', pady=2)
        ttk.Button(stream, text='Launch Moonlight on selected Android', command=self.open_moonlight).pack(fill='x', pady=2)
        ttk.Button(stream, text='Get Moonlight / setup instructions', command=lambda: webbrowser.open('https://moonlight-stream.org/')).pack(fill='x', pady=2)
        ttk.Button(stream, text='Get Sunshine (PC host)', command=lambda: webbrowser.open('https://github.com/LizardByte/Sunshine')).pack(fill='x', pady=2)
        ttk.Label(frame, text='Scrcpy does not create a Windows virtual monitor. No display driver or receiver is installed automatically.', wraplength=355).pack(anchor='w', pady=5)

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
