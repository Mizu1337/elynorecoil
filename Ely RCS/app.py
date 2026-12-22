from __future__ import annotations
import copy
import ctypes
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from kmbox import Endpoint
from profiles import defaults, NAMES, validate_profile, import_backup, save_atomic
from engine import Worker

# AZEC_MENU_HOTKEY_V1
MENU_KEYS = {
    "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
    "Page Up": 0x21, "Page Down": 0x22,
    **{f"F{i}": 0x6F + i for i in range(1, 13)}
}

ATTACKERS = set("Ace Amaru Ash Blackbeard Blitz Brava Buck Capitao Deimos Dokkaebi Finka Flores Fuze Glaz Gridlock Grim Hibana Iana IQ Jackal Kali Lion Maverick Montagne Nokk Nomad Osa Ram Rauora Sens Sledge Striker Thatcher Thermite Twitch Ying Zero Zofia".split()) | {"Solid Snake"}
DEFENDERS = set(NAMES) - ATTACKERS

BASE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Azec-PC2"
CONFIG = BASE / "settings.json"

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Ely RCS – KMBox Net")
        self.geometry("820x640")
        self.minsize(735, 625)
        self.configure(bg="#111820")
        self.worker = Worker()
        self.profiles = defaults()
        self.current = ("Ace", "primary")
        self.rendering = False
        self.settings = {}
        self.load_error = ""
        self.load()
        self.ip = tk.StringVar(value=self.settings.get("ip", ""))
        self.port = tk.StringVar(value=self.settings.get("port", ""))
        self.uuid = tk.StringVar(value=self.settings.get("uuid", ""))
        self.monitor = tk.StringVar(value=self.settings.get("monitor_port", "8888"))
        self.operator = tk.StringVar(value=self.current[0])
        self.slot = tk.StringVar(value=self.current[1])
        self.aim = tk.BooleanVar(value=bool(self.settings.get("aim_only", True)))
        saved_menu_key = self.settings.get("menu_hotkey", "Insert")
        if saved_menu_key not in MENU_KEYS:
            saved_menu_key = "Insert"
        self.menu_key = tk.StringVar(value=saved_menu_key)
        self.secondary = tk.BooleanVar()
        self.v = {}
        self.conn_busy = False
        self._style()
        self._layout()
        self.read_profile()
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.bind("<Escape>", lambda _: self.disable())
        self._menu_down = self.menu_key_down()
        self.after(25, self.poll_menu_key)
        self._caps_down = False
        self.after(25, self.poll_caps_lock)
        self.after(100, self.update_status)
        if self.load_error:
            self.after(200, lambda: messagebox.showwarning("Settings not loaded", self.load_error))

    def load(self):
        if not CONFIG.exists():
            return
        try:
            if CONFIG.stat().st_size > 1024*1024:
                raise ValueError("Settings too large.")
            root = json.loads(CONFIG.read_text(encoding="utf-8"))
            if root["version"] != 1 or not isinstance(root["connection"], dict):
                raise ValueError("Unsupported settings version.")
            local = defaults()
            for name, item in root["profiles"].items():
                if name not in local:
                    continue
                if not isinstance(item["secondaryEnabled"], bool) or not isinstance(item["secondaryInitialized"], bool):
                    raise ValueError("Invalid slot state.")
                if item["secondaryEnabled"] and not item["secondaryInitialized"]:
                    raise ValueError("Uninitialized secondary.")
                local[name] = {"primary": validate_profile(item["primary"]), "secondary": validate_profile(item["secondary"]),
                               "secondaryEnabled": item["secondaryEnabled"], "secondaryInitialized": item["secondaryInitialized"]}
            name, slot = root.get("selection", ["Ace", "primary"])
            if name not in local or slot not in ("primary", "secondary"):
                name, slot = "Ace", "primary"
            if slot == "secondary" and not local[name]["secondaryEnabled"]:
                slot = "primary"
            self.current = name, slot
            self.settings = root["connection"]
            self.profiles = local
        except Exception as exc:
            self.load_error = f"Existing settings were left untouched. {exc}\nUse Save settings to replace them only if you intend to."

    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", font=("Segoe UI", 10), background="#111820", foreground="#e5edf5", bordercolor="#334657")
        st.configure("TFrame", background="#111820")
        st.configure("Panel.TFrame", background="#1b2530")
        st.configure("TLabel", background="#111820", foreground="#e5edf5")
        st.configure("Panel.TLabel", background="#1b2530", foreground="#e5edf5")
        st.configure("Muted.TLabel", foreground="#93a9bc", background="#111820")
        st.configure("PanelMuted.TLabel", foreground="#93a9bc", background="#1b2530")
        st.configure("Head.TLabel", font=("Segoe UI", 20, "bold"))
        st.configure("Section.TLabel", background="#1b2530", font=("Segoe UI", 12, "bold"))
        st.configure("TButton", background="#27394a", foreground="#edf5fc", padding=(9, 6))
        st.map("TButton", background=[("active", "#36526a"), ("disabled", "#24303b")], foreground=[("disabled", "#718391")])
        st.configure("Accent.TButton", background="#247e84", foreground="white")
        st.map("Accent.TButton", background=[("active", "#329fa5"), ("disabled", "#24303b")])
        st.configure("Stop.TButton", background="#913c42", foreground="white")
        st.map("Stop.TButton", background=[("active", "#b75157"), ("disabled", "#24303b")])
        st.configure("TEntry", fieldbackground="#121a23", foreground="#ffffff", insertcolor="#ffffff", padding=5)
        st.configure("TCombobox", fieldbackground="#121a23", padding=4, foreground="#e5edf5")
        st.map("TCombobox", fieldbackground=[("readonly", "#121a23")], foreground=[("readonly", "#e5edf5")])
        self.option_add("*TCombobox*Listbox.background", "#1b2530")
        self.option_add("*TCombobox*Listbox.foreground", "#e5edf5")
        st.configure("TCheckbutton", background="#1b2530", foreground="#e5edf5")
        st.map("TCheckbutton", background=[("active", "#1b2530")])
        st.configure("TNotebook", background="#111820", borderwidth=0)
        st.configure("TNotebook.Tab", background="#1b2530", padding=(15, 8))
        st.map("TNotebook.Tab", background=[("selected", "#247e84")])

    def _layout(self):
        shell = ttk.Frame(self, padding=19)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Ely RCS", style="Head.TLabel").pack(anchor="w")
        ttk.Label(shell, text="KMBox Net • driver-free movement output", style="Muted.TLabel").pack(anchor="w", pady=(1,12))
        status = ttk.Frame(shell, style="Panel.TFrame", padding=12)
        status.pack(fill="x", pady=(0, 12))
        self.state_label = ttk.Label(status, text="DISCONNECTED", style="Section.TLabel")
        self.state_label.pack(anchor="w")
        self.message = ttk.Label(status, text="Disconnected", style="PanelMuted.TLabel", wraplength=690)
        self.message.pack(anchor="w", pady=3)
        self.buttons = ttk.Label(status, text="No reports", style="Panel.TLabel")
        self.buttons.pack(anchor="w")
        tabs = ttk.Notebook(shell)
        tabs.pack(fill="both", expand=True)
        conn = ttk.Frame(tabs, style="Panel.TFrame", padding=14)
        prof = ttk.Frame(tabs, style="Panel.TFrame", padding=14)
        tabs.add(conn, text="Connection")
        tabs.add(prof, text="Movement profiles")
        conn.columnconfigure(1, weight=1)
        for i, (label, var) in enumerate((("Device IPv4", self.ip), ("Device port", self.port),
                                          ("Device UUID / MAC", self.uuid), ("Local monitor port", self.monitor))):
            ttk.Label(conn, text=label, style="Panel.TLabel").grid(row=i, column=0, sticky="w", pady=5, padx=(0, 12))
            ttk.Entry(conn, textvariable=var).grid(row=i, column=1, sticky="ew", pady=5)
        ttk.Label(conn, text="Read IP, port and the 8-digit hexadecimal UUID directly from the box.\nThe local monitor port receives physical button reports from the box.",
                  wraplength=640, style="PanelMuted.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(5, 13))
        row = ttk.Frame(conn, style="Panel.TFrame")
        row.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.connect_btn = ttk.Button(row, text="Connect", command=self.connect, style="Accent.TButton")
        self.connect_btn.pack(side="left", padx=(0,6))
        self.disconnect_btn = ttk.Button(row, text="Disconnect", command=lambda: self.worker.command("disconnect"))
        self.disconnect_btn.pack(side="left", padx=6)
        self.test_btn = ttk.Button(row, text="Test movement", command=self.test)
        self.test_btn.pack(side="left", padx=6)
        ttk.Button(row, text="Save settings", command=self.save).pack(side="right")
        hotkey = ttk.Frame(conn, style="Panel.TFrame")
        hotkey.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(4,0))
        ttk.Label(hotkey, text="Show / hide menu key", style="Panel.TLabel").pack(side="left", padx=(0,8))
        menu_selector = ttk.Combobox(hotkey, textvariable=self.menu_key, values=list(MENU_KEYS), state="readonly", width=12)
        menu_selector.pack(side="left", padx=(0,8))
        menu_selector.bind("<<ComboboxSelected>>", self.menu_key_changed)
        ttk.Button(hotkey, text="Hide menu", command=self.toggle_menu).pack(side="left")
        ttk.Label(hotkey, text="PC2 keyboard", style="PanelMuted.TLabel").pack(side="right")
        ttk.Label(conn, text="PC1: connect the box's USB output and physical mouse.\nPC2: connect to the same LAN as the box. Open this app only on PC2.",
                  style="PanelMuted.TLabel", wraplength=630).grid(row=6, column=0, columnspan=2, sticky="w", pady=15)

        self.side = tk.StringVar(value="Attackers" if self.operator.get() in ATTACKERS else "Defenders")
        team = ttk.Combobox(prof, textvariable=self.side, values=("Attackers", "Defenders"), state="readonly", width=20)
        team.pack(anchor="w", pady=(0,8))
        team.bind("<<ComboboxSelected>>", self.change_side)
        top = ttk.Frame(prof, style="Panel.TFrame")
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="Operator", style="Panel.TLabel").pack(side="left")
        sel = ttk.Combobox(top, textvariable=self.operator, values=self.team_names(), state="readonly", width=18)
        self.operator_selector = sel
        sel.pack(side="left", padx=8)
        sel.bind("<<ComboboxSelected>>", self.change_slot)
        slot = ttk.Combobox(top, textvariable=self.slot, values=("primary", "secondary"), state="readonly", width=11)
        slot.pack(side="left", padx=4)
        slot.bind("<<ComboboxSelected>>", self.change_slot)
        ttk.Checkbutton(top, text="Enable secondary", variable=self.secondary, command=self.toggle_secondary).pack(side="right")
        form = ttk.Frame(prof, style="Panel.TFrame")
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)
        def check(name, text, row, col, span=2):
            self.v[name] = tk.BooleanVar()
            ttk.Checkbutton(form, text=text, variable=self.v[name], command=self.disable).grid(row=row, column=col, columnspan=span, sticky="w", pady=3)
        def field(name, label, row, col):
            self.v[name] = tk.StringVar()
            ttk.Label(form, text=label, style="Panel.TLabel").grid(row=row, column=col, sticky="w", padx=(0,7), pady=3)
            w=ttk.Entry(form, textvariable=self.v[name], width=9)
            w.grid(row=row, column=col+1, sticky="ew", padx=(0,14), pady=3)
            self.v[name].trace_add("write", lambda *_: self.disable())
        field("vertical", "Vertical", 0, 0)
        field("horizontal", "Horizontal", 0, 2)
        check("adsEnabled", "ADS delay", 1, 0)
        field("adsDelay", "Delay (ms)", 1, 2)
        check("cutEnabled", "Movement cutoff", 2, 0)
        field("cutDuration", "Cutoff (ms)", 2, 2)
        check("stage2Enabled", "Stage 2", 3, 0)
        field("s2delay", "After (ms)", 3, 2)
        field("s2v", "Stage 2 vertical", 4, 0)
        field("s2h", "Stage 2 horizontal", 4, 2)
        check("stage3Enabled", "Stage 3", 5, 0)
        field("s3delay", "After stage 2 (ms)", 5, 2)
        field("s3v", "Stage 3 vertical", 6, 0)
        field("s3h", "Stage 3 horizontal", 6, 2)
        ttk.Checkbutton(form, text="Only while right mouse is held", variable=self.aim, command=self.disable).grid(row=7, column=0, columnspan=4, sticky="w", pady=4)
        actions = ttk.Frame(prof, style="Panel.TFrame")
        actions.pack(fill="x", pady=(5,0))
        ttk.Button(actions, text="Import Azec backup…", command=self.import_profiles).pack(side="left")
        ttk.Button(actions, text="Save profile & settings", command=self.save).pack(side="right")
        footer = ttk.Frame(shell)
        footer.pack(side="bottom", fill="x", pady=(12, 0), before=tabs)
        self.arm_btn = ttk.Button(footer, text="Enable movement", command=self.arm, style="Accent.TButton")
        self.arm_btn.pack(side="left")
        self.stop_btn = ttk.Button(footer, text="STOP • Esc", command=self.disable, style="Stop.TButton")
        self.stop_btn.pack(side="left", padx=8)
        ttk.Button(footer, text="Hide menu", command=self.toggle_menu).pack(side="left")
        ttk.Label(footer, text="Starts disabled on every launch.", style="Muted.TLabel").pack(side="right")

    def read_profile(self):
        self.rendering = True
        name, slot = self.current
        rec = self.profiles[name]
        self.operator.set(name); self.slot.set(slot)
        self.secondary.set(rec["secondaryEnabled"])
        p = rec[slot]
        values = {"vertical": p["vertical"], "horizontal": p["horizontal"],
                  "adsEnabled": p["adsDelay"]["enabled"], "adsDelay": p["adsDelay"]["delayMs"],
                  "cutEnabled": p["recoilCutoff"]["enabled"], "cutDuration": p["recoilCutoff"]["durationMs"],
                  "stage2Enabled": p["stages"]["enabled"], "stage3Enabled": p["stages"]["thirdEnabled"]}
        for idx,key in ((2,"second"),(3,"third")):
            s = p["stages"][key]
            values.update({f"s{idx}delay":s["delayMs"], f"s{idx}v":s["vertical"], f"s{idx}h":s["horizontal"]})
        for key, value in values.items():
            self.v[key].set(value)
        self.rendering = False

    def capture(self):
        g=lambda key:self.v[key].get()
        p=validate_profile({"vertical": float(g("vertical")), "horizontal": float(g("horizontal")),
            "adsDelay":{"enabled":g("adsEnabled"),"delayMs":int(g("adsDelay"))},
            "recoilCutoff":{"enabled":g("cutEnabled"),"durationMs":int(g("cutDuration"))},
            "stages":{"enabled":g("stage2Enabled"),"thirdEnabled":g("stage3Enabled"),
                "second":{"delayMs":int(g("s2delay")),"vertical":float(g("s2v")),"horizontal":float(g("s2h"))},
                "third":{"delayMs":int(g("s3delay")),"vertical":float(g("s3v")),"horizontal":float(g("s3h"))}}})
        self.profiles[self.current[0]][self.current[1]]=p
        return p

    def team_names(self):
        return sorted(ATTACKERS if self.side.get() == "Attackers" else DEFENDERS)

    def change_side(self, *_):
        self.operator.set(self.team_names()[0])
        self.change_slot()
        self.side.set("Attackers" if self.current[0] in ATTACKERS else "Defenders")
        self.operator_selector.configure(values=self.team_names())

    def change_slot(self, *_):
        desired=(self.operator.get(),self.slot.get())
        try:
            self.capture()
        except (ValueError, KeyError) as exc:
            self.operator.set(self.current[0]);self.slot.set(self.current[1])
            messagebox.showerror("Invalid profile", str(exc));return
        if desired[0] != self.current[0]:
            desired=(desired[0],"primary")
        if desired[1] == "secondary" and not self.profiles[desired[0]]["secondaryEnabled"]:
            desired=(desired[0],"primary")
        self.current=desired
        self.read_profile()
        self.worker.command("profile", (copy.deepcopy(self.profiles[desired[0]][desired[1]]), self.aim.get()))

    def toggle_secondary(self):
        self.disable()
        try:
            self.capture()
        except (ValueError, KeyError) as exc:
            self.secondary.set(self.profiles[self.current[0]]["secondaryEnabled"])
            messagebox.showerror("Invalid profile", str(exc));return
        name, slot = self.current
        item = self.profiles[name]
        if self.secondary.get() and not item["secondaryInitialized"]:
            item["secondary"] = copy.deepcopy(item["primary"])
            item["secondaryInitialized"] = True
        item["secondaryEnabled"] = self.secondary.get()
        if not item["secondaryEnabled"] and slot=="secondary":
            self.current=(name,"primary")
        self.read_profile()

    def endpoint(self):
        return Endpoint.parse(self.ip.get(), self.port.get(), self.uuid.get(), self.monitor.get())

    def connect(self):
        try:
            self.worker.command("connect", self.endpoint())
        except ValueError as exc:
            messagebox.showerror("Connection settings", str(exc))

    def test(self):
        if messagebox.askokcancel("Test mouse", "Place the PC1 pointer near the center of the screen. This sends a small right/left movement, without clicks."):
            self.worker.command("test")

    def disable(self):
        if not self.rendering:
            self.worker.command("disarm")

    def arm(self):
        try:
            p=self.capture()
            self.worker.command("arm", (copy.deepcopy(p),self.aim.get()))
        except (ValueError, KeyError) as exc:
            messagebox.showerror("Invalid movement profile", str(exc))

    def save(self):
        self.disable()
        try:
            self.capture()
            if self.load_error and not messagebox.askyesno("Replace unreadable settings?", "Existing settings were unreadable. Replace them with the settings currently shown?"):
                return
            endpoint = {"ip": self.ip.get(), "port": self.port.get(), "uuid": self.uuid.get(),
                        "monitor_port": self.monitor.get(), "aim_only": self.aim.get(), "menu_hotkey": self.menu_key.get()}
            save_atomic(CONFIG, {"version":1,"selection":self.current,"connection":endpoint,"profiles":self.profiles})
            self.load_error=""
            messagebox.showinfo("Saved", "PC2 settings and profiles were saved locally.")
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Save failed", str(exc))

    def import_profiles(self):
        self.disable()
        path = filedialog.askopenfilename(title="Choose an Azec version 1 backup", filetypes=[("JSON backup","*.json"),("All files","*.*")])
        if not path:
            return
        try:
            self.capture()
            result=import_backup(path,self.profiles)
            if not messagebox.askyesno("Import movement profiles?", "Replace matching PC2 movement profiles with the backup? Save afterward to keep them."):
                return
            self.profiles=result
            if self.current[1]=="secondary" and not result[self.current[0]]["secondaryEnabled"]:
                self.current=(self.current[0],"primary")
            self.read_profile()
        except (ValueError, KeyError, OSError, TypeError) as exc:
            messagebox.showerror("Import failed", str(exc))

    def update_status(self):
        s=self.worker.status()
        self.state_label.configure(text="MOVEMENT ENABLED" if s.armed else "CONNECTED • OUTPUT OFF" if s.connected else "DISCONNECTED")
        self.message.configure(text=s.message)
        self.buttons.configure(text=s.report)
        for w in (self.test_btn,self.arm_btn,self.disconnect_btn):
            w.configure(state="normal" if s.connected else "disabled")
        self.arm_btn.configure(state="normal" if s.connected and not s.armed else "disabled")
        self.after(100,self.update_status)

    def poll_caps_lock(self):
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x14) & 0x8000)
        if down and not self._caps_down:
            if self.worker.status().armed:
                self.disable()
            elif self.worker.status().connected:
                self.arm()
        self._caps_down = down
        self.after(25, self.poll_caps_lock)

    def menu_key_down(self):
        # Poll only the selected shortcut on PC2, not all keyboard input.
        if os.name != "nt":
            return False
        return bool(ctypes.windll.user32.GetAsyncKeyState(MENU_KEYS[self.menu_key.get()]) & 0x8000)

    def menu_key_changed(self, *_):
        # The key currently down at assignment must be released before it toggles.
        self._menu_down = self.menu_key_down()

    def toggle_menu(self):
        if self.state() in ("withdrawn", "iconic"):
            self.deiconify()
            self.lift()
        else:
            self.withdraw()

    def poll_menu_key(self):
        down = self.menu_key_down()
        if down and not self._menu_down:
            self.toggle_menu()
        self._menu_down = down
        self.after(25, self.poll_menu_key)

    def quit_app(self):
        self.worker.stop()
        self.destroy()

if __name__=="__main__":
    App().mainloop()
