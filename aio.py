"""Scrcpy AIO desktop controller. Python 3.12+, Windows."""
from __future__ import annotations

import os
import sys
import subprocess as sp
import queue
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

from aio_core import (PROFILES, MAX_SESSIONS, parse_devices, endpoint, serial,
                      package, mirror_args, safe_filename)
from aio_discovery_ui import DiscoveryDialog
from aio_video_ui import VideoDialog
from aio_apps_ui import AppsPanel
from aio_pc_display import PcDisplayPanel
from aio_stream_ui import StreamDialog
from aio_ui import configure_theme, ScrollPage, section, two_columns, display_state, preferred_selection, PANEL, INK

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
DATA = Path(os.getenv("LOCALAPPDATA", str(ROOT))) / "ScrcpyAIO"
NO_WINDOW = getattr(sp, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(sp, "CREATE_NEW_CONSOLE", 0)


def tool(group, name):
    return ROOT / "tools" / group / name


def unique_file(folder, device, suffix):
    directory = DATA / folder
    directory.mkdir(parents=True, exist_ok=True)
    label = time.strftime("%Y%m%d-%H%M%S")
    return directory / f"{safe_filename(device)}-{label}-{uuid.uuid4().hex[:6]}{suffix}"


class App:
    def __init__(self, root):
        self.root = root
        self.adb = tool("scrcpy", "adb.exe")
        self.scrcpy = tool("scrcpy", "scrcpy.exe")
        self.gnirehtet = tool("gnirehtet", "gnirehtet.exe")
        self.env = os.environ.copy()
        self.env["ADB"] = str(self.adb)
        self.env["GNIREHTET_APK"] = str(tool("gnirehtet", "gnirehtet.apk"))
        self.env["PATH"] = str(self.adb.parent) + os.pathsep + self.env.get("PATH", "")
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.completed = queue.Queue()
        self.sessions = {}
        self.restart_pending = {}
        self.last_session_logs = {}
        self.relay = None
        self.network_busy = False
        self.discovery = None
        self.video_dialog = None
        self.stream_dialog = None
        self.refreshing = False
        self.devices = {}
        self.profile = tk.StringVar(value="Balanced")
        self.audio = tk.BooleanVar(value=True)
        self.uhid = tk.BooleanVar(value=False)
        self.codec = tk.StringVar(value="h264")
        self.video_settings = {
            "hwdec": tk.StringVar(value="auto"),
            "renderer": tk.StringVar(value="auto"),
            "display_id": tk.StringVar(value=""),
            "video_encoder": tk.StringVar(value=""),
        }
        self.status = tk.StringVar(value="Starting...")
        self.refresh_auto = tk.BooleanVar(value=True)
        root.title("Scrcpy AIO | Android Control Center")
        root.geometry("1200x780")
        root.minsize(1000, 650)
        configure_theme(root)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.tick()
        self.refresh()
        self.auto_refresh()

    def build(self):
        self.selection_status = tk.StringVar(value="No device selected")
        self.device_details = tk.StringVar(value="Connect via USB or find a device on your network.")
        self.last_message = tk.StringVar(value="Waiting for devices...")
        self.device_buttons = []
        self.stop_buttons = []
        self.logs_visible = False
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        brand = ttk.Frame(header)
        brand.pack(side="left")
        ttk.Label(brand, text="Scrcpy AIO", style="Title.TLabel").pack(anchor="w")
        ttk.Label(brand, text="Android control center", style="Hint.TLabel").pack(anchor="w")
        ttk.Label(header, textvariable=self.status, style="Status.TLabel").pack(side="right", anchor="n", pady=9)

        main = ttk.Frame(outer)
        main.pack(fill="both", expand=True)
        sidebar = ttk.Frame(main, style="Card.TFrame", padding=12, width=310)
        sidebar.pack(side="left", fill="y", padx=(0, 14))
        sidebar.pack_propagate(False)
        side_header = ttk.Frame(sidebar, style="Card.TFrame")
        side_header.pack(fill="x", pady=(0, 7))
        ttk.Label(side_header, text="Devices", style="CardTitle.TLabel").pack(side="left")
        ttk.Button(side_header, text="Refresh", command=self.refresh).pack(side="right")
        self.device_count = ttk.Label(sidebar, text="0 connected", style="CardHint.TLabel")
        self.device_count.pack(anchor="w", pady=(0, 6))
        table = ttk.Frame(sidebar)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("state", "model", "transport", "session"),
                                 displaycolumns=("state",), show="tree headings", selectmode="extended", height=7)
        self.tree.heading("#0", text="Device / address")
        self.tree.column("#0", width=172, minwidth=115)
        self.tree.heading("state", text="Status")
        self.tree.column("state", width=85, minwidth=70, stretch=False)
        self.tree.tag_configure("ready", foreground="#116140")
        self.tree.tag_configure("unavailable", foreground="#947019")
        y = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        x = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        y.pack(side="right", fill="y")
        x.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_device_change)
        self.tree.bind("<Double-1>", self.device_double_click)
        ttk.Label(sidebar, textvariable=self.selection_status, style="CardTitle.TLabel",
                  wraplength=270).pack(anchor="w", pady=(10, 3))
        ttk.Label(sidebar, textvariable=self.device_details, style="CardHint.TLabel",
                  wraplength=270).pack(anchor="w", pady=(0, 9))
        ttk.Button(sidebar, text="Find devices on Wi-Fi / LAN", style="Primary.TButton",
                   command=self.discover_network).pack(fill="x", pady=(0, 5))
        connect_row = ttk.Frame(sidebar)
        connect_row.pack(fill="x")
        ttk.Button(connect_row, text="Connect IP", command=self.connect).pack(side="left", fill="x", expand=True, padx=(0, 3))
        ttk.Button(connect_row, text="Pair Wi-Fi", command=self.pair).pack(side="left", fill="x", expand=True, padx=(3, 0))
        ttk.Checkbutton(sidebar, text="Auto refresh", variable=self.refresh_auto).pack(anchor="w", pady=(7, 0))

        workspace = ttk.Frame(main)
        workspace.pack(side="left", fill="both", expand=True)
        self.notebook = notebook = ttk.Notebook(workspace)
        notebook.pack(fill="both", expand=True)
        self.pages = {}
        def page(key, title, scroll=True):
            container = ScrollPage(notebook) if scroll else ttk.Frame(notebook, padding=12)
            notebook.add(container, text=title)
            self.pages[key] = container
            return container.content if scroll else container

        home = page("home", "Home")
        mirror = page("mirror", "Mirror")
        pc_display = page("tv", "PC → TV")
        apps = page("apps", "Installed apps", False)
        network = page("network", "Network")
        utils = page("tools", "Tools")
        self.apps_panel = AppsPanel(self, apps)
        self.pc_display_panel = PcDisplayPanel(self, pc_display)
        notebook.bind("<<NotebookTabChanged>>", self.on_page_change)

        ttk.Label(home, text="What would you like to do?", style="Section.TLabel").pack(anchor="w")
        ttk.Label(home, textvariable=self.selection_status, style="Status.TLabel").pack(anchor="w", pady=(3, 12))
        cards = ttk.Frame(home)
        cards.pack(fill="x")
        cards.columnconfigure(0, weight=1, uniform="home")
        cards.columnconfigure(1, weight=1, uniform="home")
        def card(row, col, title, hint, actions):
            box = ttk.Frame(cards, style="Card.TFrame", padding=14)
            box.grid(row=row, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0), pady=(0, 12))
            ttk.Label(box, text=title, style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(box, text=hint, style="CardHint.TLabel", wraplength=270).pack(anchor="w", pady=(4, 9))
            for label, command, requires, primary in actions:
                self.action_button(box, label, command, requires=requires, primary=primary)
        card(0, 0, "Android → PC", "View the Android screen and control it with keyboard and mouse.", [
            ("Start mirroring", lambda: self.start_sessions("mirror"), True, True),
            ("Quality & controls", lambda: self.show_page("mirror"), False, False)])
        card(0, 1, "PC → TV", "Send the desktop, a Chrome window or a VLC video playlist.", [
            ("Stream to TV", self.open_stream_dialog, False, True),
            ("Second screen / Miracast", lambda: self.show_page("tv"), False, False)])
        card(1, 0, "Manage Android apps", "Open apps, inspect activities, back up APKs or uninstall.", [
            ("Installed apps", lambda: self.show_page("apps"), False, True),
            ("Install an APK", self.install_apk, True, False)])
        card(1, 1, "Black screen?", "Test Android capture and switch to a compatibility profile.", [
            ("Video troubleshooting", self.open_video_dialog, False, True),
            ("Capture Android screenshot", self.video_screenshot, True, False)])
        self.stop_buttons.append(self.action_button(home, "Stop selected mirror / control sessions", self.stop_sessions))

        ttk.Label(mirror, text="Mirror Android to PC", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        a, b = two_columns(mirror)
        quality = section(a, "Video & audio")
        quality.pack(fill="x", pady=(0, 9))
        ttk.Label(quality, text="Performance profile").pack(anchor="w")
        ttk.Combobox(quality, state="readonly", textvariable=self.profile,
                     values=list(PROFILES)).pack(fill="x", pady=(3, 8))
        ttk.Label(quality, text="Video codec").pack(anchor="w")
        ttk.Combobox(quality, state="readonly", values=("h264", "h265", "av1"),
                     textvariable=self.codec).pack(fill="x", pady=(3, 8))
        ttk.Checkbutton(quality, text="Forward audio (if supported)", variable=self.audio).pack(anchor="w")
        ttk.Checkbutton(quality, text="UHID keyboard + mouse", variable=self.uhid).pack(anchor="w")
        advanced = section(a, "Video help")
        advanced.pack(fill="x")
        self.action_button(advanced, "Black screen / advanced video", self.open_video_dialog)
        self.action_button(advanced, "Capture Android screenshot", self.video_screenshot, requires=True)
        sessions = section(b, "Start a session", f"Select one or more ready devices (up to {MAX_SESSIONS} sessions).")
        sessions.pack(fill="x", pady=(0, 9))
        self.action_button(sessions, "Start mirroring", lambda: self.start_sessions("mirror"), requires=True, primary=True)
        self.action_button(sessions, "Record MP4", lambda: self.start_sessions("record"), requires=True)
        self.action_button(sessions, "Audio only", lambda: self.start_sessions("audio"), requires=True)
        self.action_button(sessions, "Control only", lambda: self.start_sessions("control"), requires=True)
        self.action_button(sessions, "USB OTG (no video)", self.otg)
        self.stop_buttons.append(self.action_button(sessions, "Stop selected sessions", self.stop_sessions))
        ttk.Label(sessions, text="Close a recording window normally to finalize MP4.", style="Hint.TLabel", wraplength=260).pack(anchor="w", pady=(5, 0))

        ttk.Label(network, text="Connections & internet", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        a, b = two_columns(network)
        connection = section(a, "Wireless debugging", "Discover authorized devices on your own local network.")
        connection.pack(fill="x")
        self.action_button(connection, "Discover LAN devices / TCP 5555", self.discover_network, primary=True)
        self.action_button(connection, "Connect to paired device", self.connect)
        self.action_button(connection, "Pair wireless debugging", self.pair)
        self.action_button(connection, "Disconnect selected TCP devices", self.disconnect, requires=True)
        tether = section(b, "PC internet → Android", "USB reverse tethering via Gnirehtet. IPv4 only; VPN approval is required.")
        tether.pack(fill="x")
        self.action_button(tether, "Start reverse tethering", self.tether_start, requires=True, primary=True)
        self.action_button(tether, "Stop reverse tethering", self.tether_stop, requires=True)
        self.action_button(tether, "Stop relay", self.relay_stop)
        self.action_button(tether, "Open Android VPN settings", lambda: self.adb_action("VPN settings", ["shell", "am", "start", "-a", "android.settings.VPN_SETTINGS"]), requires=True)

        ttk.Label(utils, text="Device tools & diagnostics", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        a, b = two_columns(utils)
        capture = section(a, "Files & applications")
        capture.pack(fill="x")
        self.action_button(capture, "Install APK...", self.install_apk, requires=True)
        self.action_button(capture, "Save screenshot", self.screenshot, requires=True)
        self.action_button(capture, "Launch app by package...", self.launch_app, requires=True)
        self.action_button(capture, "Open output folder", self.open_output)
        debug = section(b, "Developer tools")
        debug.pack(fill="x")
        self.action_button(debug, "ADB shell", lambda: self.console(["shell"]), requires=True)
        self.action_button(debug, "Logcat console", lambda: self.console(["logcat"]), requires=True)
        self.action_button(debug, "Device diagnostics", self.diagnostics, requires=True)
        self.action_button(debug, "Latest session log", self.open_session_log)

        footer = ttk.Frame(outer)
        footer.pack(fill="x", side="bottom", pady=(9, 0))
        self.log_toggle = ttk.Button(footer, text="Show activity log", command=self.toggle_logs)
        self.log_toggle.pack(side="right")
        ttk.Button(footer, text="Open files", command=self.open_output).pack(side="right", padx=5)
        self.message_label = ttk.Label(footer, textvariable=self.last_message, style="Hint.TLabel", wraplength=640)
        self.message_label.pack(side="left", fill="x", expand=True)
        self.log_area = ttk.Frame(outer)
        self.log_box = tk.Text(self.log_area, height=6, state="disabled", wrap="word",
                               font=("Consolas", 9), background=PANEL, foreground=INK,
                               relief="flat", padx=8, pady=5)
        sc = ttk.Scrollbar(self.log_area, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")
        self.log_box.pack(fill="x", expand=True)
        self.root.bind("<F5>", lambda _e: self.refresh())
        self.root.bind("<Control-l>", lambda _e: self.toggle_logs())
        self.update_selection()

    def action_button(self, parent, text, command, *, requires=False, primary=False):
        button = ttk.Button(parent, text=text, command=command,
                            style="Primary.TButton" if primary else "TButton")
        button.pack(fill="x", pady=2)
        if requires:
            self.device_buttons.append(button)
        return button

    def show_page(self, name):
        self.notebook.select(self.pages[name])
    def on_device_change(self, _event=None):
        self.update_selection()
        self.on_page_change()

    def on_page_change(self, _event=None):
        if self.notebook.select() == str(self.pages["apps"]):
            rows = self.tree.selection()
            if (len(rows) == 1 and rows[0] in self.devices
                    and self.devices[rows[0]].state == "device"
                    and not self.apps_panel.matching_device()):
                self.apps_panel.refresh()

    def toggle_logs(self, show=None):
        self.logs_visible = not self.logs_visible if show is None else bool(show)
        if self.logs_visible:
            self.log_area.pack(fill="x", side="bottom", pady=(6, 0))
        else:
            self.log_area.pack_forget()
        self.log_toggle.configure(text="Hide activity log" if self.logs_visible else "Show activity log")

    def device_double_click(self, event):
        row = self.tree.identify_row(event.y)
        if row and row in self.devices and self.devices[row].state == "device":
            self.tree.selection_set(row)
            self.start_sessions("mirror")

    def update_selection(self):
        rows = [self.devices[d] for d in self.tree.selection() if d in self.devices]
        online = [d for d in rows if d.state == "device"]
        self.device_count.configure(text=f"{sum(d.state == 'device' for d in self.devices.values())} ready · {len(self.devices)} detected")
        if not rows:
            self.selection_status.set("No device selected")
            self.device_details.set("Connect via USB or find a device on your network.")
        elif len(rows) == 1:
            d = rows[0]
            self.selection_status.set(d.model or d.serial)
            mode = self.sessions[d.serial][1] if d.serial in self.sessions else "No active session"
            detail = f"{d.serial} · {d.transport}\n{display_state(d.state)} · {mode}"
            if d.state == "unauthorized":
                detail += "\nApprove debugging on Android."
            self.device_details.set(detail)
        else:
            self.selection_status.set(f"{len(online)} ready / {len(rows)} selected")
            self.device_details.set("Ctrl / Shift to change the selection.")
        if self.notebook.select() == str(self.pages["apps"]):
            self.apps_panel.update_actions()
        for button in self.device_buttons:
            button.configure(state="normal" if online else "disabled")
        can_stop = any(d.serial in self.sessions for d in rows) or "auto-usb" in self.sessions
        for button in self.stop_buttons:
            button.configure(state="normal" if can_stop else "disabled")

    def log(self, message):
        brief = " ".join(str(message).split())
        self.last_message.set(brief[:180] + ("…" if len(brief) > 180 else ""))
        self.log_box.configure(state="normal")
        self.log_box.insert("end", time.strftime("%H:%M:%S ") + str(message) + "\n")
        if int(self.log_box.index("end-1c").split(".")[0]) > 1200:
            self.log_box.delete("1.0", "300.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def ready(self):
        if not (self.adb.is_file() and self.scrcpy.is_file()):
            self.log("Missing runtime. Extract the full Windows package, including tools and _internal.")
            return False
        return True

    def run(self, exe, args, *, timeout=30, input_text=None, binary=False,
            include_stderr=False):
        result = sp.run([str(exe), *args], cwd=str(exe.parent), env=self.env,
                        capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                        text=not binary, input=input_text,
                        **({"encoding": "utf-8", "errors": "replace"} if not binary else {}))
        if result.returncode:
            error = result.stderr.decode("utf-8", "replace") if binary else result.stderr
            if not binary and not error:
                error = result.stdout
            raise RuntimeError(f"{exe.name} exited {result.returncode}: {(error or '').strip()[-600:]}")
        if include_stderr and not binary:
            return result.stdout + "\n" + result.stderr
        return result.stdout

    def submit(self, title, action, callback=None, final=None):
        future = self.pool.submit(action)
        future.add_done_callback(lambda f: self.completed.put((title, f, callback, final)))

    def tick(self):
        while True:
            try:
                title, future, callback, final = self.completed.get_nowait()
            except queue.Empty:
                break
            try:
                value = future.result()
                if callback:
                    callback(value)
                else:
                    self.log(f"{title}: {str(value).strip() or 'OK'}")
            except Exception as exc:
                self.log(f"{title}: {exc}")
                self.toggle_logs(True)
            finally:
                if final:
                    final()
        for d, (proc, mode, logfile) in list(self.sessions.items()):
            code = proc.poll()
            if code is not None:
                self.log(f"{d}: {mode} exited ({code}); log: {logfile}")
                del self.sessions[d]
                self.update_row(d)
                self.update_selection()
                pending = self.restart_pending.pop(d, None)
                if pending:
                    device = self.devices.get(d)
                    if device and device.state == "device":
                        self.session(d, "mirror", pending)
                    else:
                        self.log(f"{d}: recovery cancelled (device offline)")
                elif code != 0:
                    try:
                        with logfile.open("rb") as stream:
                            stream.seek(max(0, logfile.stat().st_size - 2500))
                            tail = stream.read().decode("utf-8", "replace").strip()
                        if tail:
                            self.log(tail)
                    except OSError:
                        pass
        if self.relay and self.relay.poll() is not None:
            self.log(f"Gnirehtet relay exited ({self.relay.returncode})")
            self.relay = None
        streaming = self.stream_dialog is not None and self.stream_dialog.session is not None
        self.status.set(f"Online: {sum(d.state == 'device' for d in self.devices.values())}   |   Sessions: {len(self.sessions)}   |   Relay: {'on' if self.relay else 'off'}   |   TV stream: {'on' if streaming else 'off'}")
        self.root.after(200, self.tick)

    def refresh(self):
        if self.refreshing or not self.ready():
            return
        self.refreshing = True
        self.submit("Refresh", lambda: parse_devices(self.run(self.adb, ["devices", "-l"])),
                    self.show_devices, lambda: setattr(self, "refreshing", False))

    def auto_refresh(self):
        if self.refresh_auto.get():
            self.refresh()
        self.root.after(4000, self.auto_refresh)

    def show_devices(self, rows):
        selected = self.tree.selection()
        was_online = {d.serial for d in self.devices.values() if d.state == "device"}
        self.devices = {d.serial: d for d in rows}
        newly_online = {d.serial for d in rows if d.state == "device"} - was_online
        for item in self.tree.get_children():
            if item not in self.devices:
                self.tree.delete(item)
        for d in rows:
            if not self.tree.exists(d.serial):
                self.tree.insert("", "end", iid=d.serial, text=d.serial)
            self.update_row(d.serial)
        next_selection = preferred_selection(selected, self.devices, newly_online)
        if tuple(next_selection) != self.tree.selection():
            self.tree.selection_set(next_selection)
        self.update_selection()

    def update_row(self, d):
        if d in self.devices and self.tree.exists(d):
            device = self.devices[d]
            session = self.sessions[d][1] if d in self.sessions else ""
            self.tree.item(d, values=(display_state(device.state), device.model, device.transport, session),
                           tags=("ready" if device.state == "device" else "unavailable",))

    def selected(self):
        rows = [s for s in self.tree.selection() if s in self.devices and self.devices[s].state == "device"]
        if not rows:
            self.log("Select at least one authorized, online device.")
        return rows

    def open_process(self, exe, args, *, console=False):
        return sp.Popen([str(exe), *args], cwd=str(exe.parent), env=self.env,
                        creationflags=NEW_CONSOLE if console else NO_WINDOW)

    def session(self, device, mode, args):
        if device in self.sessions:
            self.log(f"{device}: close the existing session first")
            return
        if len(self.sessions) >= MAX_SESSIONS:
            self.log("Session limit reached.")
            return
        logfile = unique_file("logs", device, ".log")
        try:
            with logfile.open("wb") as stream:
                proc = sp.Popen([str(self.scrcpy), *args], cwd=str(self.scrcpy.parent),
                                env=self.env, stdout=stream, stderr=sp.STDOUT,
                                creationflags=NO_WINDOW)
        except OSError as exc:
            self.log(f"{device}: {exc}")
            return
        self.sessions[device] = (proc, mode, logfile)
        self.last_session_logs[device] = logfile
        self.update_row(device)
        self.update_selection()
        self.log(f"{device}: {mode} launched; log: {logfile}")
        if mode in ("mirror", "record"):
            self.log(sp.list2cmdline(args))

    def make_mirror_args(self, device, profile=None, record=None):
        opts = {name: var.get() for name, var in self.video_settings.items()}
        return mirror_args(device, profile or self.profile.get(),
                           audio=self.audio.get(), uhid=self.uhid.get(),
                           codec=self.codec.get(), record=record, **opts)

    def start_sessions(self, mode):
        if not self.ready():
            return
        for d in self.selected():
            if mode == "audio":
                args = ["-s", d, "--no-video", "--no-control", "--require-audio"]
            elif mode == "control":
                args = ["-s", d, "--no-video", "--no-audio", "--keyboard=uhid", "--mouse=uhid"]
            else:
                record = unique_file("recordings", d, ".mp4") if mode == "record" else None
                try:
                    args = self.make_mirror_args(d, record=record)
                except ValueError as exc:
                    self.log(f"{d}: {exc}")
                    continue
            self.session(d, mode, args)

    def open_video_dialog(self):
        if self.video_dialog:
            self.video_dialog.win.lift()
            return
        self.video_dialog = VideoDialog(self)

    def open_stream_dialog(self, mode=None):
        if self.stream_dialog is None:
            self.stream_dialog = StreamDialog(self, ROOT, DATA, unique_file)
        else:
            self.stream_dialog.show()
        if mode is not None:
            self.stream_dialog.select_mode(mode)

    def recover_video(self, profile):
        if not self.ready():
            return
        devices = self.selected()
        if not devices:
            return
        self.profile.set(profile)
        self.codec.set("h264")
        for d in devices:
            if d in self.restart_pending:
                self.log(f"{d}: recovery is already pending")
                continue
            try:
                args = self.make_mirror_args(d, profile)
            except ValueError as exc:
                self.log(f"{d}: {exc}")
                continue
            if d not in self.sessions:
                self.session(d, "mirror", args)
                continue
            proc, mode, _ = self.sessions[d]
            if mode != "mirror":
                self.log(f"{d}: close the existing {mode} session before video recovery")
                continue
            self.restart_pending[d] = args
            try:
                if proc.poll() is None:
                    proc.terminate()
                self.log(f"{d}: restarting mirror with {profile}")
            except OSError as exc:
                self.restart_pending.pop(d, None)
                self.log(f"{d}: recovery failed: {exc}")

    def otg(self):
        if not self.ready():
            return
        value = simpledialog.askstring("USB OTG", "USB serial (optional if only one USB device):", parent=self.root)
        if value is None:
            return
        try:
            value = value.strip()
            args = ["--otg"]
            if value:
                args.extend(["-s", serial(value)])
            self.session(value or "auto-usb", "otg", args)
        except ValueError as exc:
            self.log(exc)

    def stop_sessions(self):
        for d in self.tree.selection():
            self.restart_pending.pop(d, None)
            if d not in self.sessions:
                continue
            proc, mode, _ = self.sessions[d]
            if mode == "record":
                self.log(f"{d}: close the scrcpy window normally to finalize MP4.")
            else:
                try:
                    proc.terminate()
                except OSError as exc:
                    self.log(exc)
        if "auto-usb" in self.sessions and messagebox.askyesno("OTG", "Stop unassigned USB OTG session?"):
            self.sessions["auto-usb"][0].terminate()

    def connect(self):
        if not self.ready():
            return
        value = simpledialog.askstring("ADB connect", "Device host:connection port", parent=self.root)
        if not value:
            return
        self.connect_target(value)

    def discover_network(self):
        if not self.ready():
            return
        if self.discovery is not None and self.discovery.alive():
            self.discovery.win.lift()
            return
        self.discovery = DiscoveryDialog(self)

    def connect_target(self, value):
        if not self.ready():
            return
        try:
            target = endpoint(value)
            self.submit("Connect", lambda: self.run(self.adb, ["connect", target]),
                        lambda answer: (self.log(answer.strip()), self.refresh()))
        except ValueError as exc:
            self.log(exc)

    def pair(self):
        if not self.ready():
            return
        value = simpledialog.askstring("Wireless debugging", "Pairing host:port shown on Android", parent=self.root)
        if not value:
            return
        self.pair_target(value)

    def pair_target(self, value, *, parent=None):
        if not self.ready():
            return
        try:
            target = endpoint(value)
        except ValueError as exc:
            self.log(exc)
            return
        code = simpledialog.askstring("Pairing code", "Six-digit pairing code", show="*", parent=parent or self.root)
        if code is None:
            return
        try:
            if len(code) != 6 or not code.isascii() or not code.isdigit():
                raise ValueError("Expected six digits")
            def task():
                try:
                    answer = self.run(self.adb, ["pair", target], input_text=code + "\n")
                    return answer.replace(code, "******")
                except Exception:
                    raise RuntimeError("Pairing failed. Check pairing address and code.") from None
            self.submit("Pair", task)
        except ValueError as exc:
            self.log(exc)

    def disconnect(self):
        for d in self.selected():
            try:
                target = endpoint(d)
            except ValueError:
                continue
            self.submit("Disconnect", lambda t=target: self.run(self.adb, ["disconnect", t]))

    def adb_action(self, title, args):
        if not self.ready():
            return
        for d in self.selected():
            self.submit(f"{d} {title}", lambda d=d: self.run(self.adb, ["-s", d, *args]))

    def console(self, args):
        if not self.ready():
            return
        for d in self.selected():
            try:
                self.open_process(self.adb, ["-s", d, *args], console=True)
            except OSError as exc:
                self.log(exc)

    def install_apk(self):
        if not self.ready():
            return
        rows = self.selected()
        if not rows:
            return
        path = filedialog.askopenfilename(filetypes=[("Android APK", "*.apk")])
        if path and messagebox.askyesno("Install APK", f"Install or update this APK on {len(rows)} selected device(s)?"):
            for d in rows:
                self.submit(f"{d} install", lambda d=d: self.run(self.adb, ["-s", d, "install", "-r", path], timeout=180))

    def capture_screenshot(self, d):
        data = self.run(self.adb, ["-s", d, "exec-out", "screencap", "-p"], binary=True)
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("Invalid PNG response")
        path = unique_file("screenshots", d, ".png")
        path.write_bytes(data)
        return path

    def screenshot(self):
        if not self.ready():
            return
        for d in self.selected():
            self.submit(f"{d} screenshot", lambda d=d: self.capture_screenshot(d))

    def video_screenshot(self):
        if not self.ready():
            return
        devices = self.selected()
        def result(path):
            self.log(f"Android screenshot (default display): {path}")
            self.log("Compare with the Android display. Black in a single app may indicate protected content or a capture restriction.")
            if len(devices) == 1:
                try:
                    os.startfile(str(path))
                except OSError as exc:
                    self.log(f"Cannot open screenshot: {exc}")
        for d in devices:
            self.submit(f"{d} video screenshot", lambda d=d: self.capture_screenshot(d), result)

    def video_diagnostics(self):
        if not self.ready():
            return
        for d in self.selected():
            for label, prop in (("Android SDK API", "ro.build.version.sdk"),
                                ("Android release", "ro.build.version.release"),
                                ("Device model", "ro.product.model")):
                self.submit(f"{d} {label}", lambda d=d, prop=prop:
                            self.run(self.adb, ["-s", d, "shell", "getprop", prop]))
            for flag in ("--list-displays", "--list-encoders"):
                self.submit(f"{d} {flag}", lambda d=d, flag=flag:
                            self.run(self.scrcpy, ["-s", d, flag], timeout=30, include_stderr=True))

    def open_session_log(self):
        devices = self.tree.selection()
        for d in devices:
            path = self.last_session_logs.get(d)
            if path and path.is_file():
                try:
                    os.startfile(str(path))
                except OSError as exc:
                    self.log(f"Cannot open session log: {exc}")
                return
        self.log("Select a device with a launched session; logs are in the output folder.")

    def diagnostics(self):
        if not self.ready():
            return
        self.submit("ADB version", lambda: self.run(self.adb, ["--version"]))
        self.submit("Scrcpy version", lambda: self.run(self.scrcpy, ["--version"]))
        self.adb_action("Android version", ["shell", "getprop", "ro.build.version.release"])
        self.adb_action("Android SDK API", ["shell", "getprop", "ro.build.version.sdk"])
        self.adb_action("Display", ["shell", "wm", "size"])

    def launch_app(self):
        value = simpledialog.askstring("Android app", "Installed package name (e.g. io.example.app)", parent=self.root)
        if value:
            try:
                self.adb_action("Launch", ["shell", "monkey", "-p", package(value.strip()),
                                            "-c", "android.intent.category.LAUNCHER", "1"])
            except ValueError as exc:
                self.log(exc)

    def tether_start(self):
        if not self.ready() or self.network_busy:
            return
        rows = [d for d in self.selected() if self.devices[d].transport == "USB"]
        if not rows:
            self.log("Select online USB devices for reverse tethering.")
            return
        if not (self.gnirehtet.is_file() and Path(self.env["GNIREHTET_APK"]).is_file()):
            self.log("Gnirehtet runtime unavailable on this build.")
            return
        if not messagebox.askyesno("Reverse tethering", "Install Gnirehtet and request Android VPN permission on selected USB devices?"):
            return
        try:
            if not self.relay:
                logfile = unique_file("logs", "relay", ".log")
                with logfile.open("wb") as stream:
                    self.relay = sp.Popen([str(self.gnirehtet), "relay"], cwd=str(self.gnirehtet.parent),
                                         env=self.env, stdout=stream, stderr=sp.STDOUT, creationflags=NO_WINDOW)
                self.log(f"Relay launched; log: {logfile}")
        except OSError as exc:
            self.log(exc)
            return
        relay = self.relay
        self.network_busy = True
        def task():
            time.sleep(0.7)
            if relay.poll() is not None:
                raise RuntimeError("Relay failed to start, see relay log.")
            report = []
            for d in rows:
                try:
                    self.run(self.gnirehtet, ["install", d], timeout=120)
                    self.run(self.gnirehtet, ["start", d])
                    report.append(f"{d}: start requested (approve VPN on device)")
                except Exception as exc:
                    report.append(f"{d}: {exc}")
            return "\n".join(report)
        self.submit("Reverse tethering", task, final=lambda: setattr(self, "network_busy", False))

    def tether_stop(self):
        if not self.gnirehtet.is_file() or self.network_busy:
            return
        rows = self.selected()
        if not rows:
            return
        self.network_busy = True
        def task():
            report = []
            for d in rows:
                try:
                    self.run(self.gnirehtet, ["stop", d])
                    report.append(f"{d}: stop requested")
                except Exception as exc:
                    report.append(f"{d}: {exc}")
            return "\n".join(report)
        self.submit("Stop tethering", task, final=lambda: setattr(self, "network_busy", False))

    def relay_stop(self):
        if self.network_busy:
            self.log("Wait for the current network operation.")
            return
        if self.relay and messagebox.askyesno("Stop relay", "Stop relay? Stop VPN clients first to restore their normal network."):
            try:
                self.relay.terminate()
            except OSError as exc:
                self.log(exc)

    def open_output(self):
        DATA.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(DATA))
        except (OSError, AttributeError) as exc:
            self.log(f"Open output folder: {exc}")

    def close(self):
        if self.network_busy:
            messagebox.showwarning("Network busy", "Wait for the network operation to finish.")
            return
        if (self.sessions or self.relay) and not messagebox.askyesno("Exit", "Running sessions and relay will remain open. Close active recordings normally and stop VPN clients before quitting. Exit anyway?"):
            return
        if self.stream_dialog is not None and not self.stream_dialog.close_for_app():
            self.log("Wait for the PC streaming operation to finish, or stop the stream.")
            return
        if self.discovery is not None:
            self.discovery.close()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

