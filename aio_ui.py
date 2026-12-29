"""Shared desktop theme and scrollable workspaces (no external GUI dependencies)."""
import tkinter as tk
from tkinter import ttk

BG = "#f1f5f9"
PANEL = "#ffffff"
INK = "#172b40"
MUTED = "#546779"
BLUE = "#1769a8"
LINE = "#d8e2eb"


def configure_theme(root):
    root.configure(background=BG)
    root.option_add("*Font", ("Segoe UI", 10))
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL, bordercolor=LINE, relief="solid", borderwidth=1)
    style.configure("TLabel", background=BG, foreground=INK)
    style.configure("Card.TLabel", background=PANEL, foreground=INK)
    style.configure("CardTitle.TLabel", background=PANEL, font=("Segoe UI", 12, "bold"), foreground=INK)
    style.configure("CardHint.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"), foreground=INK)
    style.configure("Section.TLabel", font=("Segoe UI", 16, "bold"), foreground=INK)
    style.configure("Hint.TLabel", foreground=MUTED)
    style.configure("Status.TLabel", font=("Segoe UI", 10, "bold"), foreground=BLUE)
    style.configure("TButton", padding=(10, 7), background=PANEL, foreground=INK,
                    bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL, relief="flat")
    style.map("TButton", background=[("disabled", "#e7edf3"), ("pressed", "#d9e7f2"), ("active", "#e2edf7")],
              foreground=[("disabled", "#8392a0")])
    style.configure("Primary.TButton", background=BLUE, foreground="white",
                    bordercolor=BLUE, lightcolor=BLUE, darkcolor=BLUE, font=("Segoe UI", 10, "bold"))
    style.map("Primary.TButton", background=[("disabled", "#dce5ed"), ("pressed", "#0f5083"), ("active", "#1a7abc")],
              foreground=[("disabled", "#8392a0"), ("!disabled", "white")])
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 4))
    style.configure("TNotebook.Tab", padding=(13, 9), background="#e3eaf1", foreground=MUTED)
    style.map("TNotebook.Tab", background=[("selected", PANEL), ("active", "#d3e4f2")],
              foreground=[("selected", BLUE)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=INK, rowheight=32, bordercolor=LINE)
    style.map("Treeview", background=[("selected", "#d6e8fa")], foreground=[("selected", "#123e65")])
    style.configure("Treeview.Heading", background="#e7eef5", foreground=INK,
                    font=("Segoe UI", 9, "bold"), relief="flat", padding=(5, 6))
    style.configure("TLabelframe", background=BG, bordercolor=LINE, relief="solid")
    style.configure("TLabelframe.Label", foreground=INK, font=("Segoe UI", 10, "bold"))
    style.configure("TEntry", fieldbackground=PANEL, padding=5)
    style.configure("TCombobox", fieldbackground=PANEL, padding=5)
    style.configure("TCheckbutton", padding=2)
    return style


class ScrollPage(ttk.Frame):
    """Vertical overflow for workspaces, including smaller Windows displays."""
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, background=BG, takefocus=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = ttk.Frame(self.canvas, padding=(12, 12, 10, 12))
        self.window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", self.resize_region)
        self.canvas.bind("<Configure>", self.resize_width)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.content.bind("<MouseWheel>", self.wheel)

    def resize_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def resize_width(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self.resize_region()

    def wheel(self, event):
        if event.delta:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"


def section(parent, title, hint=None):
    frame = ttk.LabelFrame(parent, text=title, padding=12)
    if hint:
        ttk.Label(frame, text=hint, style="Hint.TLabel", wraplength=265).pack(anchor="w", pady=(0, 7))
    return frame


def two_columns(parent):
    row = ttk.Frame(parent)
    row.pack(fill="x", expand=False)
    row.columnconfigure(0, weight=1, uniform="columns")
    row.columnconfigure(1, weight=1, uniform="columns")
    left = ttk.Frame(row)
    right = ttk.Frame(row)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
    right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
    return left, right


DEVICE_STATES = {"device": "Ready", "offline": "Offline", "unauthorized": "Approve USB",
                 "authorizing": "Authorizing", "no permissions": "No access"}


def display_state(state):
    return DEVICE_STATES.get(state, state.title())


def preferred_selection(previous, devices, newly_online):
    """Preserve existing explicit selection; choose the only newly ready device."""
    retained = [d for d in previous if d in devices]
    if retained:
        return retained
    online = [d for d, device in devices.items() if device.state == "device"]
    return online if len(online) == 1 and online[0] in newly_online else []
