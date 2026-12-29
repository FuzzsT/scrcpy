"""Video compatibility controls for diagnosing black streams."""
import tkinter as tk
from tkinter import ttk, messagebox
from aio_ui import ScrollPage
from aio_core import COMPAT_PROFILE, SOFTWARE_PROFILE, DECODERS, RENDERERS, video_options


class VideoDialog:
    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title('Video compatibility / black screen')
        self.win.geometry('720x690')
        self.win.minsize(620, 470)
        self.win.transient(app.root)
        self.win.protocol('WM_DELETE_WINDOW', self.close)
        page = ScrollPage(self.win)
        page.pack(fill='both', expand=True)
        frame = page.content
        ttk.Label(frame, text='Video troubleshooting', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(frame, textvariable=app.selection_status, style='Status.TLabel').pack(anchor='w', pady=(3, 4))
        ttk.Label(frame, text='First check whether Android itself captures the image. Keep the affected app open on Android.', wraplength=600).pack(anchor='w', pady=(0, 5))
        ttk.Button(frame, text='Capture Android screenshot (PNG)', command=app.video_screenshot, style='Primary.TButton').pack(fill='x', pady=(0, 8))
        recovery = ttk.LabelFrame(frame, text='Compatibility recovery', padding=8)
        recovery.pack(fill='x')
        ttk.Button(recovery, text='1. Retry H.264 with CPU decoding', command=lambda: app.recover_video(COMPAT_PROFILE)).pack(fill='x', pady=2)
        ttk.Button(recovery, text='2. Retry H.264 with CPU decoding + software renderer', command=lambda: app.recover_video(SOFTWARE_PROFILE)).pack(fill='x', pady=2)
        ttk.Label(recovery, text='Restarts mirror sessions only. Safe profiles use 1280 px / 30 fps targets and override custom codec, decoder and encoder.', wraplength=595).pack(anchor='w', pady=(3, 1))
        settings = ttk.LabelFrame(frame, text='Advanced video settings (next session)', padding=8)
        settings.pack(fill='x', pady=(9, 0))
        settings.columnconfigure(1, weight=1)
        self.values = {name: tk.StringVar(value=var.get()) for name, var in app.video_settings.items()}
        for row, name, label, options in [
            (0, 'hwdec', 'Decoder', DECODERS),
            (1, 'renderer', 'Renderer', RENDERERS),
            (2, 'display_id', 'Display ID (blank = default)', ()),
            (3, 'video_encoder', 'Android encoder (blank = automatic)', ()),
        ]:
            ttk.Label(settings, text=label).grid(row=row, column=0, sticky='w', padx=(0, 7), pady=2)
            if options:
                widget = ttk.Combobox(settings, state='readonly', values=options, textvariable=self.values[name])
            else:
                widget = ttk.Entry(settings, textvariable=self.values[name])
            widget.grid(row=row, column=1, sticky='ew', pady=2)
        ttk.Button(settings, text='Apply settings', command=self.apply).grid(row=4, column=1, sticky='e', pady=(5, 0))
        diagnostics = ttk.LabelFrame(frame, text='Diagnostics', padding=8)
        diagnostics.pack(fill='x', pady=(9, 0))
        ttk.Button(diagnostics, text='List Android displays and encoders', command=app.video_diagnostics).pack(fill='x', pady=2)
        ttk.Button(diagnostics, text='Open latest session log', command=app.open_session_log).pack(fill='x', pady=2)
        ttk.Label(frame, text='If the Android screenshot is also black only in one app, Android capture restrictions or protected video may be responsible. These settings cannot remove such restrictions.', wraplength=620).pack(anchor='w', pady=(8, 3))
        ttk.Button(frame, text='Close', command=self.close).pack(anchor='e')

    def apply(self):
        options = {name: value.get().strip() for name, value in self.values.items()}
        try:
            video_options(**options)
        except ValueError as exc:
            messagebox.showerror('Video settings', str(exc), parent=self.win)
            return
        for name, value in options.items():
            self.app.video_settings[name].set(value)
        self.app.log('Video settings applied to the next normal mirror session. Compatibility profiles use fixed overrides.')

    def close(self):
        self.app.video_dialog = None
        self.win.destroy()
