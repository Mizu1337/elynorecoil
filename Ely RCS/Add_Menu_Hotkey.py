"""Patch your existing Azec PC2 app; run in the same folder as app.py."""
from pathlib import Path
import os
import shutil
import sys
import tempfile

MARKER = "# AZEC_MENU_HOTKEY_V1"

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("The expected code was not found uniquely: " + old[:90])
    return source.replace(old, new, 1)

def patch(source):
    if MARKER in source:
        return source
    if "import ctypes" not in source:
        source = replace_once(source, "import copy\n", "import copy\nimport ctypes\n")
    source = replace_once(source, "from engine import Worker\n",
        """from engine import Worker

# AZEC_MENU_HOTKEY_V1
MENU_KEYS = {
    "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
    "Page Up": 0x21, "Page Down": 0x22,
    **{f"F{i}": 0x6F + i for i in range(1, 13)}
}
""")
    source = replace_once(source,
        '        self.aim = tk.BooleanVar(value=bool(self.settings.get("aim_only", True)))',
        '''        self.aim = tk.BooleanVar(value=bool(self.settings.get("aim_only", True)))
        saved_menu_key = self.settings.get("menu_hotkey", "Insert")
        if saved_menu_key not in MENU_KEYS:
            saved_menu_key = "Insert"
        self.menu_key = tk.StringVar(value=saved_menu_key)''')
    # The first schedule belongs to __init__; the second is update_status's recurring call.
    start = '        self.bind("<Escape>", lambda _: self.disable())'
    source = replace_once(source, start, start + '''
        self._menu_down = self.menu_key_down()
        self.after(25, self.poll_menu_key)''')
    # A side-by-side key selector and hide button near the existing connection controls.
    source = replace_once(source,
        '        ttk.Button(row, text="Save settings", command=self.save).pack(side="right")',
        '''        ttk.Button(row, text="Save settings", command=self.save).pack(side="right")
        hotkey = ttk.Frame(conn, style="Panel.TFrame")
        hotkey.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(4,0))
        ttk.Label(hotkey, text="Show / hide menu key", style="Panel.TLabel").pack(side="left", padx=(0,8))
        menu_selector = ttk.Combobox(hotkey, textvariable=self.menu_key, values=list(MENU_KEYS), state="readonly", width=12)
        menu_selector.pack(side="left", padx=(0,8))
        menu_selector.bind("<<ComboboxSelected>>", self.menu_key_changed)
        ttk.Button(hotkey, text="Hide menu", command=self.toggle_menu).pack(side="left")
        ttk.Label(hotkey, text="PC2 keyboard", style="PanelMuted.TLabel").pack(side="right")''')
    # Place footer ahead of flexible notebook to avoid the original tiny-window clipping.
    source = source.replace('footer.pack(fill="x", pady=(12, 0))',
                            'footer.pack(side="bottom", fill="x", pady=(12, 0), before=tabs)', 1)
    source = replace_once(source,
        '        self.stop_btn.pack(side="left", padx=8)',
        '''        self.stop_btn.pack(side="left", padx=8)
        ttk.Button(footer, text="Hide menu", command=self.toggle_menu).pack(side="left")''')
    source = replace_once(source,
        '"monitor_port": self.monitor.get(), "aim_only": self.aim.get()}',
        '"monitor_port": self.monitor.get(), "aim_only": self.aim.get(), "menu_hotkey": self.menu_key.get()}')
    source = replace_once(source, '    def quit_app(self):',
        '''    def menu_key_down(self):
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

    def quit_app(self):''')
    compile(source, "app.py", "exec")
    return source

def main():
    target = Path(__file__).resolve().parent / "app.py"
    if not target.is_file():
        raise FileNotFoundError("Copy this script into your existing Azec folder, beside app.py, then run it again.")
    original = target.read_text(encoding="utf-8")
    updated = patch(original)
    if updated == original:
        print("The menu hotkey is already installed.")
        return
    backup = target.with_name("app.py.before-menu-hotkey.bak")
    i = 1
    while backup.exists():
        backup = target.with_name(f"app.py.before-menu-hotkey.{i}.bak")
        i += 1
    shutil.copy2(target, backup)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix="app.py.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Menu hotkey installed. Existing edits preserved.")
    print("Backup:", backup.name)
    print("Restart Azec. Connection > Show / hide menu key (default Insert).")
    print("Use Save settings if you want the chosen key remembered.")

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Patch not applied:", error)
        sys.exit(1)
