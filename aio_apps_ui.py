"""Installed Apps tab: explicit device selection, per-user operations and APK export."""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from aio_apps import (android_user, installed_apps, activity_query, parse_activities,
                      activity_start, apk_paths, backup_apks)

LAUNCHER = 'android.intent.category.LAUNCHER'
LEANBACK = 'android.intent.category.LEANBACK_LAUNCHER'


class AppsPanel:
    def __init__(self, app, frame):
        self.app = app
        self.device = None
        self.user = None
        self.apps = {}
        self.busy = False
        self.filtered = tk.BooleanVar(value=False)
        self.search = tk.StringVar(value='')
        self.status = tk.StringVar(value='Select one device, then load its installed apps.')
        ttk.Label(frame, text='Installed Apps', font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(frame, textvariable=self.status, wraplength=355).pack(anchor='w', pady=(3, 5))
        bar = ttk.Frame(frame)
        bar.pack(fill='x')
        self.reload = ttk.Button(bar, text='Load / refresh', command=self.refresh)
        self.reload.pack(side='left')
        ttk.Checkbutton(bar, text='Show system apps', variable=self.filtered, command=self.render).pack(side='left', padx=4)
        ttk.Label(frame, text='Search by package name', style='Hint.TLabel').pack(anchor='w', pady=(6, 0))
        entry = ttk.Entry(frame, textvariable=self.search)
        entry.pack(fill='x', pady=(5, 5))
        self.search.trace_add('write', lambda *_: self.render())
        list_frame = ttk.Frame(frame)
        list_frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(list_frame, columns=('kind',), show='tree headings', selectmode='browse', height=7)
        self.tree.heading('#0', text='Package (filter above)')
        self.tree.heading('kind', text='Type')
        self.tree.column('#0', width=235, minwidth=140)
        self.tree.column('kind', width=75, minwidth=60, stretch=False)
        scrollbar = ttk.Scrollbar(list_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self.update_actions())
        self.tree.bind('<Double-1>', lambda _e: self.open_app())
        acts = ttk.Frame(frame)
        acts.pack(fill='x', pady=(5, 0))
        acts.columnconfigure(0, weight=1)
        acts.columnconfigure(1, weight=1)
        self.buttons = {}
        for i, (name, action) in enumerate([('Open app', self.open_app), ('Activities', self.activities),
                                             ('Backup APK / splits', self.backup), ('Uninstall', self.uninstall)]):
            button = ttk.Button(acts, text=name, command=action, state='disabled')
            button.grid(row=i//2, column=i%2, sticky='ew', padx=2, pady=2)
            self.buttons[name] = button
        self.menu = tk.Menu(frame, tearoff=False)
        for label, action in [('Open app', self.open_app), ('Activities', self.activities),
                              ('Backup APK / splits', self.backup), ('Uninstall', self.uninstall)]:
            self.menu.add_command(label=label, command=action)
        self.tree.bind('<Button-3>', self.context_menu)
        self.app.tree.bind('<<TreeviewSelect>>', lambda _e: self.update_actions(), add='+')

    def context_menu(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        self.update_actions()
        for index, name in enumerate(self.buttons):
            self.menu.entryconfigure(index, state=str(self.buttons[name].cget('state')))
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def set_busy(self, busy):
        self.busy = busy
        self.reload.configure(state='disabled' if busy else 'normal')
        self.update_actions()

    def current_app(self):
        selection = self.tree.selection()
        return self.apps.get(selection[0]) if selection else None

    def matching_device(self):
        if self.device is None or tuple(self.app.tree.selection()) != (self.device,):
            return False
        d = self.app.devices.get(self.device)
        return d is not None and d.state == 'device'

    def update_actions(self):
        selected = self.current_app()
        active = bool(selected and self.matching_device() and not self.busy)
        for name, button in self.buttons.items():
            enabled = active and (name != 'Uninstall' or selected.third_party)
            button.configure(state='normal' if enabled else 'disabled')

    def render(self):
        selected = self.tree.selection()
        text = self.search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)
        for pkg, info in self.apps.items():
            if text in pkg.lower() and (self.filtered.get() or info.third_party):
                self.tree.insert('', 'end', iid=pkg, text=pkg, values=('User' if info.third_party else 'System',))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        self.update_actions()

    def refresh(self):
        if self.busy or not self.app.ready():
            return
        rows = self.app.selected()
        if len(rows) != 1:
            self.status.set('Select exactly one online Android device.')
            return
        device = rows[0]
        self.device = None
        self.user = None
        self.apps = {}
        self.render()
        self.set_busy(True)
        self.status.set(f'Loading installed apps from {device}...')
        def task():
            user = android_user(self.app.run(self.app.adb, ['-s', device, 'shell', 'am', 'get-current-user']))
            base = ['-s', device, 'shell', 'pm', 'list', 'packages', '--user', user]
            all_raw = self.app.run(self.app.adb, base)
            third = self.app.run(self.app.adb, base + ['-3'])
            return user, installed_apps(all_raw, third)
        def done(data):
            self.user, apps = data
            self.device = device
            self.apps = {a.package: a for a in apps}
            self.status.set(f'{device} | Android user {self.user} | {len(apps)} packages')
            self.render()
        def finish():
            if self.device is None:
                self.status.set('Package loading failed. See the main log.')
            self.set_busy(False)
        self.app.submit('Installed apps', task, done, finish)

    def context(self):
        if self.busy or not self.matching_device() or not self.current_app():
            self.app.log('Load the selected online device and select an installed package.')
            return None
        return self.device, self.user, self.current_app()

    def _query(self, device, user, pkg, *, resolver=False):
        results = []
        for cat in (LEANBACK, LAUNCHER):
            try:
                raw = self.app.run(self.app.adb, ['-s', device, *activity_query(user, pkg, cat)])
                results.extend(parse_activities(raw, pkg))
            except RuntimeError as exc:
                # Other launcher category or the resolver table may still be available.
                if not resolver:
                    continue
        if resolver:
            try:
                raw = self.app.run(self.app.adb, ['-s', device, 'shell', 'dumpsys', 'package', pkg])
                results.extend(parse_activities(raw, pkg, resolver_only=True))
            except RuntimeError:
                pass
        return list(dict.fromkeys(results))

    def _start_activity(self, device, user, pkg, component):
        answer = self.app.run(self.app.adb, ['-s', device, *activity_start(user, pkg, component)])
        if 'Error:' in answer or 'Exception' in answer:
            raise RuntimeError(answer.strip())
        return answer

    def open_app(self):
        ctx = self.context()
        if not ctx:
            return
        device, user, info = ctx
        self.set_busy(True)
        def task():
            entries = self._query(device, user, info.package)
            if not entries:
                raise RuntimeError('No launcher or Android TV launcher activity found')
            return self._start_activity(device, user, info.package, entries[0])
        self.app.submit('Open ' + info.package, task, final=lambda: self.set_busy(False))

    def activities(self):
        ctx = self.context()
        if not ctx:
            return
        device, user, info = ctx
        self.set_busy(True)
        def done(entries):
            win = tk.Toplevel(self.app.root)
            win.title(info.package + ' | Activities')
            win.geometry('730x400')
            frame = ttk.Frame(win, padding=10)
            frame.pack(fill='both', expand=True)
            ttk.Label(frame, text='Launcher + resolver activities (Android may not expose every declared activity).', wraplength=680).pack(anchor='w')
            ttk.Label(frame, text=f'{device} | Android user {user}').pack(anchor='w')
            items = tk.Listbox(frame, font=('Consolas', 10))
            scroll = ttk.Scrollbar(frame, orient='vertical', command=items.yview)
            items.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right', fill='y')
            items.pack(fill='both', expand=True, pady=7)
            for item in entries:
                items.insert('end', item)
            def launch():
                selected = items.curselection()
                if not selected:
                    return
                component = items.get(selected[0])
                d = self.app.devices.get(device)
                if not d or d.state != 'device':
                    self.app.log('Activity launch cancelled: device is offline.')
                    return
                self.app.submit('Activity', lambda: self._start_activity(device, user, info.package, component))
            ttk.Button(frame, text='Open selected activity', command=launch).pack(anchor='w')
        self.app.submit('Activities', lambda: self._query(device, user, info.package, resolver=True), done, lambda: self.set_busy(False))

    def backup(self):
        ctx = self.context()
        if not ctx:
            return
        device, user, info = ctx
        dest = filedialog.asksaveasfilename(parent=self.app.root, title='Export APK and split APKs',
                    initialfile=info.package + '.zip', defaultextension='.zip', filetypes=[('APK backup ZIP', '*.zip')])
        if not dest:
            return
        self.set_busy(True)
        def task():
            paths = apk_paths(self.app.run(self.app.adb, ['-s', device, 'shell', 'pm', 'path', '--user', user, info.package]))
            def pull(src, local):
                self.app.run(self.app.adb, ['-s', device, 'pull', src, str(local)], timeout=180)
            return backup_apks(info.package, device, user, paths, Path(dest), pull)
        self.app.submit('APK / split backup', task, final=lambda: self.set_busy(False))

    def uninstall(self):
        ctx = self.context()
        if not ctx:
            return
        device, user, info = ctx
        if not info.third_party:
            return
        if not messagebox.askyesno('Uninstall app', f'Uninstall {info.package} from {device}, Android user {user}? App data for this user may be deleted.', parent=self.app.root):
            return
        self.set_busy(True)
        def task():
            # Recheck the per-user third-party classification before a destructive action.
            raw = self.app.run(self.app.adb, ['-s', device, 'shell', 'pm', 'list', 'packages', '--user', user, '-3'])
            if not any(a.package == info.package and a.third_party for a in installed_apps(raw, raw)):
                raise RuntimeError('Package is no longer listed as a third-party app for this user')
            result = self.app.run(self.app.adb, ['-s', device, 'shell', 'pm', 'uninstall', '--user', user, info.package], timeout=60)
            if not any(line.strip() == 'Success' for line in result.splitlines()):
                raise RuntimeError(result.strip() or 'Uninstall did not report success')
            return result
        def done(answer):
            self.app.log(f'{info.package}: {answer.strip()}')
            self.apps.pop(info.package, None)
            self.render()
        self.app.submit('Uninstall', task, done, lambda: self.set_busy(False))
