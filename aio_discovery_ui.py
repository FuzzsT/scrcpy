"""LAN scanner window: all socket/ADB discovery work stays off the Tk thread."""
from threading import Event
import tkinter as tk
from tkinter import ttk, messagebox
from aio_discovery import local_scopes, parse_mdns, merge_findings, scan_scope


class DiscoveryDialog:
    def __init__(self, app):
        self.app = app
        self.closed = False
        self.busy = False
        self.cancel = Event()
        self.scopes = []
        self.hits = []
        self.win = tk.Toplevel(app.root)
        self.win.title('ADB Network Discovery | Scrcpy AIO')
        self.win.geometry('820x470')
        self.win.minsize(630, 400)
        self.win.transient(app.root)
        self.win.protocol('WM_DELETE_WINDOW', self.close)
        outer = ttk.Frame(self.win, padding=12)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='Local network discovery', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(outer, text='Select a local adapter for TCP 5555 scanning. mDNS finds modern wireless ADB ports.').pack(anchor='w', pady=(3, 10))
        adapter = ttk.Frame(outer)
        adapter.pack(fill='x')
        self.combo = ttk.Combobox(adapter, state='readonly')
        self.combo.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.reload = ttk.Button(adapter, text='Reload adapters', command=self.load_scopes)
        self.reload.pack(side='left')
        bar = ttk.Frame(outer)
        bar.pack(fill='x', pady=8)
        self.scan = ttk.Button(bar, text='Scan LAN: TCP 5555 + mDNS', command=lambda: self.start(True))
        self.scan.pack(side='left')
        self.mdns = ttk.Button(bar, text='mDNS only', command=lambda: self.start(False))
        self.mdns.pack(side='left', padx=5)
        self.stop = ttk.Button(bar, text='Cancel scan', command=self.cancel_scan, state='disabled')
        self.stop.pack(side='left')
        columns = ('endpoint', 'type', 'service')
        result = ttk.Frame(outer)
        result.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(result, columns=columns, show='headings', selectmode='browse')
        for key, title, size in [('endpoint', 'Address / port', 185), ('type', 'Discovery method', 235), ('service', 'mDNS service', 230)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=size, minwidth=100)
        scroll = ttk.Scrollbar(result, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self.update_actions())
        actions = ttk.Frame(outer)
        actions.pack(fill='x', pady=(8, 2))
        self.connect = ttk.Button(actions, text='Connect selected', command=self.connect_selected, state='disabled')
        self.connect.pack(side='left')
        self.pair = ttk.Button(actions, text='Pair selected', command=self.pair_selected, state='disabled')
        self.pair.pack(side='left', padx=5)
        ttk.Button(actions, text='Close', command=self.close).pack(side='right')
        self.status = tk.StringVar(value='Loading network adapters...')
        ttk.Label(outer, textvariable=self.status, wraplength=670).pack(anchor='w', pady=2)
        ttk.Label(outer, text='TCP 5555 open is only a candidate, not confirmed ADB. Connect only to your devices. No auto-connect.').pack(anchor='w')
        self.load_scopes()

    def alive(self):
        return not self.closed

    def set_busy(self, busy):
        if not self.alive():
            return
        self.busy = busy
        self.reload.configure(state='disabled' if busy else 'normal')
        self.combo.configure(state='disabled' if busy else 'readonly')
        self.scan.configure(state='normal' if self.scopes and not busy else 'disabled')
        self.mdns.configure(state='disabled' if busy else 'normal')
        self.stop.configure(state='normal' if busy else 'disabled')
        self.update_actions()

    def load_scopes(self):
        self.set_busy(True)
        self.status.set('Reading connected private IPv4 adapters...')
        def task():
            try:
                return local_scopes(), ''
            except Exception as exc:
                return [], f'Adapter detection failed: {exc}'
        def done(data):
            if not self.alive():
                return
            self.scopes, warning = data
            self.combo.configure(values=[s.label for s in self.scopes])
            if self.scopes:
                self.combo.current(0)
                self.status.set('Select an adapter, then scan. Large networks are limited to the local /24.')
            else:
                self.combo.set('')
                self.status.set(warning or 'No connected private IPv4 adapter found. mDNS discovery is still available.')
        self.app.submit('LAN adapters', task, done, lambda: self.set_busy(False))

    def start(self, tcp):
        if self.busy or not self.app.ready():
            return
        scope = None
        if tcp:
            idx = self.combo.current()
            if idx < 0 or idx >= len(self.scopes):
                self.status.set('Select an active private network adapter first.')
                return
            scope = self.scopes[idx]
        self.cancel = Event()
        cancel = self.cancel
        local_ips = [s.address for s in self.scopes]
        self.set_busy(True)
        self.status.set(f'Scanning {scope.network}:5555 and mDNS...' if scope else 'Discovering ADB mDNS services...')
        def task():
            found, warnings = [], []
            if scope:
                try:
                    found = scan_scope(scope, local_ips, cancel=cancel)
                except Exception as exc:
                    warnings.append(f'TCP scan: {exc}')
            mdns = []
            if not cancel.is_set():
                try:
                    mdns = parse_mdns(self.app.run(self.app.adb, ['mdns', 'services'], timeout=10))
                except Exception as exc:
                    warnings.append(f'mDNS: {exc}')
            return merge_findings(found, mdns), warnings, cancel.is_set()
        self.app.submit('ADB LAN discovery', task, self.show, lambda: self.set_busy(False))

    def show(self, data):
        if not self.alive():
            return
        self.hits, warnings, cancelled = data
        for row in self.tree.get_children():
            self.tree.delete(row)
        for idx, hit in enumerate(self.hits):
            self.tree.insert('', 'end', iid=str(idx), values=(hit.endpoint, hit.description, hit.name))
        status = f'{len(self.hits)} result(s)' + (' (scan cancelled)' if cancelled else '')
        if warnings:
            status += ' | ' + ' | '.join(warnings)
        elif not self.hits:
            status += ' | Check device Wireless debugging / USB TCP mode and LAN isolation.'
        self.status.set(status)
        self.update_actions()

    def selected(self):
        sel = self.tree.selection()
        return self.hits[int(sel[0])] if sel else None

    def update_actions(self):
        if not self.alive():
            return
        hit = self.selected()
        self.connect.configure(state='normal' if hit and hit.kind != 'pair' and not self.busy else 'disabled')
        self.pair.configure(state='normal' if hit and hit.kind == 'pair' and not self.busy else 'disabled')

    def connect_selected(self):
        hit = self.selected()
        if not hit or hit.kind == 'pair' or self.busy:
            return
        if hit.kind == 'tcp' and not messagebox.askyesno('ADB candidate', f'{hit.endpoint} has an open TCP port, not verified as ADB. Is this your authorized Android device?', parent=self.win):
            return
        self.app.connect_target(hit.endpoint)
        self.status.set(f'Connection requested for {hit.endpoint}. See the main log and authorize on Android if prompted.')

    def pair_selected(self):
        hit = self.selected()
        if hit and hit.kind == 'pair' and not self.busy:
            self.app.pair_target(hit.endpoint, parent=self.win)

    def cancel_scan(self):
        self.cancel.set()
        self.status.set('Cancelling; waiting for outstanding TCP probes / mDNS command...')

    def close(self):
        self.cancel.set()
        self.closed = True
        self.win.destroy()
        self.app.discovery = None
