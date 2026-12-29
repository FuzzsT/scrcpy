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
        root.geometry("1160x740")
        root.minsize(910, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.tick()
        self.refresh()
        self.auto_refresh()

    def build(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Scrcpy AIO", font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Android devices | screen, audio, input and networking").pack(anchor="w", pady=(0, 12))
        main = ttk.Panedwindow(outer, orient="horizontal")
        main.pack(fill="both", expand=True)
        left = ttk.Frame(main, padding=(0, 0, 10, 0))
        right = ttk.Frame(main)
        main.add(left, weight=3)
        main.add(right, weight=2)
        toolbar = ttk.Frame(left)
        toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(toolbar, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Checkbutton(toolbar, text="Auto refresh", variable=self.refresh_auto).pack(side="left", padx=8)
        ttk.Button(toolbar, text="Pair Wi-Fi", command=self.pair).pack(side="right")
        ttk.Button(toolbar, text="Connect", command=self.connect).pack(side="right", padx=4)
        self.tree = ttk.Treeview(left, columns=("state", "model", "transport", "session"),
                                 show="tree headings", selectmode="extended", height=12)
        self.tree.heading("#0", text="Serial")
        self.tree.column("#0", width=170)
        for column, width in [("state", 95), ("model", 125), ("transport", 95), ("session", 100)]:
            self.tree.heading(column, text=column.title())
            self.tree.column(column, width=width, minwidth=65)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        notebook = ttk.Notebook(right)
        notebook.pack(fill="both", expand=True)
        mirror = ttk.Frame(notebook, padding=12)
        network = ttk.Frame(notebook, padding=12)
        utils = ttk.Frame(notebook, padding=12)
        apps = ttk.Frame(notebook, padding=10)
        pc_display = ttk.Frame(notebook, padding=10)
        notebook.add(mirror, text="Mirror")
        notebook.add(network, text="Network")
        notebook.add(utils, text="ADB")
        notebook.add(apps, text="Installed Apps")
        notebook.add(pc_display, text="PC → TV")
        self.apps_panel = AppsPanel(self, apps)
        self.pc_display_panel = PcDisplayPanel(self, pc_display)

        ttk.Label(mirror, text="Performance profile").pack(anchor="w")
        ttk.Combobox(mirror, state="readonly", textvariable=self.profile,
                     values=list(PROFILES)).pack(fill="x", pady=(3, 10))
        ttk.Label(mirror, text="Video codec").pack(anchor="w")
        ttk.Combobox(mirror, state="readonly", values=("h264", "h265", "av1"),
                     textvariable=self.codec).pack(fill="x", pady=(3, 8))
        ttk.Checkbutton(mirror, text="Forward audio (if supported)", variable=self.audio).pack(anchor="w")
        ttk.Checkbutton(mirror, text="UHID physical keyboard + mouse", variable=self.uhid).pack(anchor="w", pady=(0, 8))
        self.buttons(mirror, [
            ("Start mirror", lambda: self.start_sessions("mirror")),
            ("Record MP4", lambda: self.start_sessions("record")),
            ("Audio only", lambda: self.start_sessions("audio")),
            ("Control only", lambda: self.start_sessions("control")),
            ("USB OTG (no video)", self.otg),
            ("Stop selected sessions", self.stop_sessions),
        ])
        ttk.Button(mirror, text="Black screen / video troubleshooting",
                   command=self.open_video_dialog).pack(fill="x", pady=(5, 0))
        ttk.Button(mirror, text="PC second screen / Wi-Fi",
                   command=lambda: notebook.select(pc_display)).pack(fill="x", pady=(3, 0))
        ttk.Label(mirror, text=f"Up to {MAX_SESSIONS} managed sessions. Select multiple rows.",
                  wraplength=330).pack(anchor="w", pady=8)
        self.buttons(network, [
            ("Discover LAN devices / TCP 5555", self.discover_network),
            ("Connect to paired device", self.connect),
            ("Pair wireless debugging", self.pair),
            ("Disconnect selected TCP devices", self.disconnect),
            ("Internet PC → Android (start)", self.tether_start),
            ("Stop reverse tethering", self.tether_stop),
            ("Stop relay", self.relay_stop),
            ("Open Android VPN settings", lambda: self.adb_action("VPN settings", ["shell", "am", "start", "-a", "android.settings.VPN_SETTINGS"])),
        ])
        ttk.Label(network, text="Gnirehtet: IPv4 only. Android VPN approval is required; another VPN may conflict.",
                  wraplength=330).pack(anchor="w", pady=8)
        self.buttons(utils, [
            ("ADB shell", lambda: self.console(["shell"])),
            ("Logcat console", lambda: self.console(["logcat"])),
            ("Install APK...", self.install_apk),
            ("Save screenshot", self.screenshot),
            ("Device diagnostics", self.diagnostics),
            ("Launch installed Android app...", self.launch_app),
            ("Open output folder", self.open_output),
        ])
        ttk.Label(utils, text="Launch your installed KeyMapper or SOCKS5 client by package name. Configure it on Android.",
                  wraplength=330).pack(anchor="w", pady=8)
        ttk.Label(outer, textvariable=self.status).pack(anchor="w", pady=(10, 2))
        area = ttk.Frame(outer)
        area.pack(fill="x")
        self.log_box = tk.Text(area, height=7, state="disabled", wrap="word", font=("Consolas", 9))
        sc = ttk.Scrollbar(area, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")
        self.log_box.pack(fill="x", expand=True)

    def buttons(self, frame, actions):
        for title, action in actions:
            ttk.Button(frame, text=title, command=action).pack(fill="x", pady=2)

    def log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", time.strftime("%H:%M:%S ") + str(message) + "\n")
        if int(self.log_box.index("end-1c").split(".")[0]) > 1200:
            self.log_box.delete("1.0", "300.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def ready(self):
        if not (self.adb.is_file() and self.scrcpy.is_file()):
            self.log("Missing runtime. Run py -3.12 setup_tools.py in source checkout.")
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
            finally:
                if final:
                    final()
        for d, (proc, mode, logfile) in list(self.sessions.items()):
            code = proc.poll()
            if code is not None:
                self.log(f"{d}: {mode} exited ({code}); log: {logfile}")
                del self.sessions[d]
                self.update_row(d)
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
        self.status.set(f"Online: {sum(d.state == 'device' for d in self.devices.values())} | Sessions: {len(self.sessions)} | Relay: {'running' if self.relay else 'off'}")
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
        selected = set(self.tree.selection())
        self.devices = {d.serial: d for d in rows}
        for item in self.tree.get_children():
            if item not in self.devices:
                self.tree.delete(item)
        for d in rows:
            if not self.tree.exists(d.serial):
                self.tree.insert("", "end", iid=d.serial, text=d.serial)
            self.update_row(d.serial)
        self.tree.selection_set([s for s in selected if self.tree.exists(s)])

    def update_row(self, d):
        if d in self.devices and self.tree.exists(d):
            device = self.devices[d]
            session = self.sessions[d][1] if d in self.sessions else ""
            self.tree.item(d, values=(device.state, device.model, device.transport, session))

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

    def open_stream_dialog(self):
        if self.stream_dialog is None:
            self.stream_dialog = StreamDialog(self, ROOT, DATA, unique_file)
        else:
            self.stream_dialog.show()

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
        os.startfile(str(DATA))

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

