"""
Auto Clicker  -  iOS-style edition
- Clean light "iPhone Settings" look: grouped cards, toggle switches, segmented controls
- THREE click modes (One / Two / Three click) that can run AT THE SAME TIME
- Every mode has its own: on/off switch, hotkey, click choice (Left / Middle / Right / Key) and interval
  The click choice sits right inside the mode's row and greys out when that mode is switched off
- Global hotkeys (work even when the window is not focused) - pick ANY key or a combo (e.g. Ctrl + F6)
  One click = 1 key, Two click = 2 keys held together, Three click = 3 keys held together
  (default F6, Ctrl + F7, Ctrl + Shift + F8)
- Hold mode (per click mode): that mode works only while you hold its hotkey
- Compact window that automatically shrinks to fit your screen
- Settings are saved automatically
- Modes that run together never mix their clicks / key presses (one shared "sender" lock)
Windows only.
"""
import copy
import ctypes
import json
import os
import random
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

# ---------------------------------------------------------------- Windows API
user32 = ctypes.windll.user32

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)   # sharp on high-DPI screens
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

try:
    ctypes.windll.winmm.timeBeginPeriod(1)           # accurate short intervals
except Exception:
    pass

# Only one mode at a time may send a click / key press, so two modes running together
# can never mix their mouse-down / mouse-up or key-down / key-up events.
IO_LOCK = threading.Lock()

LEFT_DOWN, LEFT_UP = 0x0002, 0x0004
RIGHT_DOWN, RIGHT_UP = 0x0008, 0x0010
MIDDLE_DOWN, MIDDLE_UP = 0x0020, 0x0040

BUTTONS = {
    "Left": (LEFT_DOWN, LEFT_UP),
    "Middle": (MIDDLE_DOWN, MIDDLE_UP),
    "Right": (RIGHT_DOWN, RIGHT_UP),
}

# Ignored while recording keys: mouse buttons and the generic Shift/Ctrl/Alt
# (the left/right versions are recorded instead)
BLOCKED_VKS = {0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x10, 0x11, 0x12}
MODIFIERS = {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
# Keys that need the "extended key" flag when we press them
EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E,
                0x5B, 0x5C, 0x6F, 0x90, 0xA3, 0xA5}
MAX_COMBO = 4   # most keys that can be held together (key to repeat)
CLICK_OPTIONS = {"One click": 1, "Two click": 2, "Three click": 3}
MODES = list(CLICK_OPTIONS)
DEFAULT_HOTKEYS = {"One click": [0x75],                 # F6            (1 key)
                   "Two click": [0xA2, 0x76],           # Ctrl + F7     (2 keys)
                   "Three click": [0xA2, 0xA0, 0x77]}   # Ctrl+Shift+F8 (3 keys)

SPECIAL_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock",
    0x1B: "Esc", 0xA0: "Shift", 0xA1: "Right Shift", 0xA2: "Ctrl", 0xA3: "Right Ctrl",
    0xA4: "Alt", 0xA5: "Right Alt", 0x5B: "Win", 0x5C: "Right Win",
    0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num .", 0x6F: "Num /",
    0x20: "Space", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home",
    0x25: "Left Arrow", 0x26: "Up Arrow", 0x27: "Right Arrow", 0x28: "Down Arrow",
    0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete", 0x90: "Num Lock",
    0x91: "Scroll Lock", 0xC0: "` (Tilde)", 0xBD: "- (Minus)", 0xBB: "= (Equals)",
    0xDB: "[", 0xDD: "]", 0xDC: "\\", 0xBA: ";", 0xDE: "'", 0xBC: ",", 0xBE: ".", 0xBF: "/",
}


def vk_name(vk):
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Num {vk - 0x60}"
    if vk in SPECIAL_NAMES:
        return SPECIAL_NAMES[vk]
    try:
        scan = user32.MapVirtualKeyW(vk, 0)
        buf = ctypes.create_unicode_buffer(64)
        if scan and user32.GetKeyNameTextW(scan << 16, buf, 64):
            return buf.value
    except Exception:
        pass
    return f"Key {vk}"


def combo_name(vks):
    return " + ".join(vk_name(v) for v in vks) if vks else "None"


def send_key(vk, up):
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = (0x0002 if up else 0) | (0x0001 if vk in EXTENDED_VKS else 0)
    user32.keybd_event(vk, scan, flags, 0)


def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def num(v, default=0):
    """Text from an entry box -> whole number >= 0."""
    try:
        return max(0, int(float(v)))
    except (ValueError, TypeError):
        return default


def fmt_ms(ms):
    """100 -> '100 ms', 1500 -> '1.5 s', 90000 -> '1.5 min'."""
    if ms < 1000:
        return f"{ms} ms"
    if ms < 60000:
        return f"{ms / 1000:g} s"
    if ms < 3600000:
        return f"{ms / 60000:g} min"
    return f"{ms / 3600000:g} h"


# ------------------------------------------------------------------- Settings
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AutoClicker")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

# Values that belong to ONE click mode (each mode has its own copy)
SLOT_KEYS = ["hours", "mins", "secs", "ms", "jitter", "button", "action"]
EDIT_KEYS = ["hours", "mins", "secs", "ms", "jitter"]      # edited in the "Click interval" card
CHOICES = ["Left", "Middle", "Right", "Key"]                 # click choice of every mode


def default_slot(mode):
    return {
        "enabled": True,
        "hold": True,            # True = works only while the hotkey is held
        "hotkey": list(DEFAULT_HOTKEYS[mode]),
        "action": "Mouse",
        "button": "Left",
        "keys": [0x20],          # Space
        "hours": "0", "mins": "0", "secs": "0", "ms": "100", "jitter": "0",
    }


# Values shared by all modes
DEFAULTS = {
    "selected": MODES[0],
    "repeat_mode": "forever", "count": "100",
    "pos_mode": "cursor", "x": "0", "y": "0",
    "hold_mode": True,
    "topmost": True,
}

# ---------------------------------------------------------------------- Theme
BG = "#F2F2F7"        # iOS grouped background
CARD = "#FFFFFF"
SEP = "#E5E5EA"
FIELD = "#F2F2F7"
TRACK = "#E5E5EA"
OFF = "#E9E9EA"
FG = "#000000"
MUTED = "#8E8E93"
DISABLED = "#C7C7CC"
BLUE = "#007AFF"
BLUE_DARK = "#0057B8"
GREEN = "#34C759"
RED = "#FF3B30"

UI_SHRINK = 0.88   # draw the whole window a bit smaller (lower = smaller)
SCALE = UI_SHRINK


def px(n):
    return max(1, int(round(n * SCALE)))


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(int(ra[i] + (rb[i] - ra[i]) * t) for i in range(3))


def round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def pill(c, x1, y1, x2, y2, fill, **kw):
    r = (y2 - y1) / 2.0
    c.create_oval(x1, y1, x1 + 2 * r, y2, fill=fill, outline=fill, **kw)
    c.create_oval(x2 - 2 * r, y1, x2, y2, fill=fill, outline=fill, **kw)
    c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=fill, **kw)


# --------------------------------------------------------------- iOS widgets
class Card(tk.Canvas):
    """White rounded group with hairline separators between rows."""

    def __init__(self, parent, width):
        super().__init__(parent, width=width, height=px(20), bg=BG, highlightthickness=0, bd=0)
        self.w = width
        self.r = px(12)
        self.inner = tk.Frame(self, bg=CARD)
        self.rows = 0

    def row(self, pady=None):
        if pady is None:
            pady = (px(3), px(3))
        if self.rows:
            tk.Frame(self.inner, height=1, bg=SEP).pack(fill="x", padx=(px(16), 0))
        f = tk.Frame(self.inner, bg=CARD)
        f.pack(fill="x", padx=px(16), pady=pady)
        self.rows += 1
        return f

    def finish(self):
        self.update_idletasks()
        h = self.inner.winfo_reqheight()
        pad = px(2)
        total = h + 2 * pad
        self.configure(height=total)
        round_rect(self, 0, 0, self.w, total, self.r, fill=CARD, outline=CARD)
        self.create_window(0, pad, window=self.inner, anchor="nw", width=self.w, height=h)


class Toggle(tk.Canvas):
    def __init__(self, parent, var):
        self.w, self.h = px(44), px(26)
        super().__init__(parent, width=self.w, height=self.h, bg=CARD,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var = var
        self.pos = 1.0 if var.get() else 0.0
        self.anim = None
        self.bind("<Button-1>", lambda e: self.var.set(not self.var.get()))
        var.trace_add("write", lambda *a: self.animate())
        self.draw()

    def draw(self):
        self.delete("all")
        pill(self, 0, 0, self.w, self.h, blend(OFF, GREEN, self.pos))
        m = px(2)
        d = self.h - 2 * m
        x = m + (self.w - 2 * m - d) * self.pos
        self.create_oval(x, m, x + d, m + d, fill="#FFFFFF", outline="#D9D9DE")

    def animate(self):
        if self.anim:
            self.after_cancel(self.anim)
            self.anim = None
        self._step(1.0 if self.var.get() else 0.0)

    def _step(self, target):
        d = target - self.pos
        if abs(d) < 0.05:
            self.pos = target
            self.anim = None
        else:
            self.pos += d * 0.45
            self.anim = self.after(14, lambda: self._step(target))
        self.draw()


class Segmented(tk.Canvas):
    def __init__(self, parent, options, var, width, font, font_bold):
        self.w, self.h = width, px(26)
        super().__init__(parent, width=self.w, height=self.h, bg=CARD,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.options, self.var = options, var
        self.enabled = True
        self.font, self.font_bold = font, font_bold
        self.bind("<Button-1>", self.click)
        var.trace_add("write", lambda *a: self.draw())
        self.draw()

    def set_enabled(self, on):
        self.enabled = on
        self.draw()

    def click(self, e):
        if not self.enabled:
            return
        m = px(2)
        sw = (self.w - 2 * m) / len(self.options)
        i = min(max(int((e.x - m) // sw), 0), len(self.options) - 1)
        self.var.set(self.options[i])

    def draw(self):
        self.delete("all")
        m = px(2)
        round_rect(self, 0, 0, self.w, self.h, px(9), fill=TRACK, outline=TRACK)
        sw = (self.w - 2 * m) / len(self.options)
        cur = self.var.get()
        for i, o in enumerate(self.options):
            x1 = m + i * sw
            if o == cur:
                round_rect(self, x1, m, x1 + sw, self.h - m, px(7), fill="#FFFFFF", outline="#D4D4D9")
            self.create_text(x1 + sw / 2, self.h / 2, text=o, fill=FG if self.enabled else DISABLED,
                             font=self.font_bold if o == cur else self.font)


class PillEntry(tk.Canvas):
    """Rounded gray number field."""

    def __init__(self, parent, var, width, font):
        self.w, self.h = width, px(26)
        super().__init__(parent, width=self.w, height=self.h, bg=CARD, highlightthickness=0, bd=0)
        self.focused = False
        self.entry = tk.Entry(self, textvariable=var, bd=0, relief="flat", bg=FIELD, fg=FG,
                              insertbackground=BLUE, justify="center", font=font,
                              highlightthickness=0, disabledbackground=FIELD,
                              disabledforeground=DISABLED)
        self.create_window(self.w // 2, self.h // 2, window=self.entry,
                           width=self.w - px(14), height=self.h - px(8))
        self.entry.bind("<FocusIn>", self._in)
        self.entry.bind("<FocusOut>", self._out)
        self.draw()

    def _in(self, e):
        self.focused = True
        self.draw()
        e.widget.after(1, lambda: e.widget.select_range(0, "end"))

    def _out(self, e):
        self.focused = False
        self.draw()

    def draw(self):
        self.delete("bg")
        round_rect(self, 1, 1, self.w - 1, self.h - 1, px(8), fill=FIELD,
                   outline=BLUE if self.focused else FIELD, width=2 if self.focused else 1, tags="bg")
        self.tag_lower("bg")

    def set_enabled(self, on):
        self.entry.config(state="normal" if on else "disabled")


class TextButton(tk.Label):
    def __init__(self, parent, text, command, font):
        super().__init__(parent, text=text, fg=BLUE, bg=CARD, font=font, cursor="hand2")
        self.command, self.enabled = command, True
        self.bind("<Button-1>", lambda e: self.command() if self.enabled else None)
        self.bind("<Enter>", lambda e: self.config(fg=BLUE_DARK) if self.enabled else None)
        self.bind("<Leave>", lambda e: self.config(fg=BLUE if self.enabled else DISABLED))

    def set_enabled(self, on):
        self.enabled = on
        self.config(fg=BLUE if on else DISABLED, cursor="hand2" if on else "arrow")


class BigButton(tk.Canvas):
    def __init__(self, parent, width, command, font):
        self.w, self.h = width, px(38)
        super().__init__(parent, width=self.w, height=self.h, bg=BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.font, self.text, self.color, self.hover = font, "Start", GREEN, False
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.draw()

    def _hover(self, on):
        self.hover = on
        self.draw()

    def set(self, text, color):
        self.text, self.color = text, color
        self.draw()

    def draw(self):
        self.delete("all")
        col = blend(self.color, "#000000", 0.10) if self.hover else self.color
        round_rect(self, 0, 0, self.w, self.h, px(14), fill=col, outline=col)
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill="#FFFFFF", font=self.font)


# ------------------------------------------------------------------------ App
def fpx(pt):
    """Font size in pixels (negative = pixels in Tk) so fonts scale with SCALE."""
    return -px(pt * 4 / 3)


class App:
    GLOBAL_KEYS = ["count", "x", "y"]

    def __init__(self, root):
        self.root = root
        root.title("Auto Clicker")
        root.configure(bg=BG)
        root.resizable(False, False)
        try:
            root.iconbitmap(resource_path("icon.ico"))
        except Exception:
            pass

        self.settings = copy.deepcopy(DEFAULTS)
        self.load_settings()
        self.sel = self.settings["selected"]       # the mode shown in the "Settings for" card

        # one entry per click mode - several can be running at the same time
        self.runs = {m: None for m in MODES}        # None, or {"stop": Event, "hold": bool, "word": str}
        self.counts = {m: 0 for m in MODES}
        self.finished = []                          # (mode, run) pairs reported by worker threads
        self.prev_down = {m: True for m in MODES}   # True = avoid a false trigger at startup
        self.countdown_job = None
        self.rec = None
        self.msg_until = 0.0
        self.rows = {}
        self.ready = False
        self.loading = False

        self.fam = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Arial")
                         if f in set(tkfont.families(root))), "Segoe UI")
        self.rebuild()

        # shrink everything automatically if the window is taller than the screen
        global SCALE
        for _ in range(5):
            root.update_idletasks()
            avail = self.work_height() - px(56)
            h = root.winfo_reqheight()
            if h <= avail or SCALE <= 0.55:
                break
            SCALE = max(0.55, SCALE * avail / h * 0.98)
            self.rebuild()

        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        x = (root.winfo_screenwidth() - w) // 2
        y = max(0, (root.winfo_screenheight() - h) // 4)
        root.geometry(f"+{x}+{y}")
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.poll()

    def rebuild(self):
        if getattr(self, "main", None) is not None:
            self.main.destroy()
        fam = self.fam
        self.f_body = (fam, fpx(10))
        self.f_bold = (fam, fpx(10), "bold")
        self.f_small = (fam, fpx(8.5))
        self.f_title = (fam, fpx(18), "bold")
        self.f_btn = (fam, fpx(12), "bold")
        self.f_seg = (fam, fpx(9.5))
        self.f_segb = (fam, fpx(9.5), "bold")
        self.build_ui()
        self.refresh_all()
        self.apply_dependencies()
        self.root.attributes("-topmost", bool(self.v_top.get()))

    def work_height(self):
        """Screen height minus the taskbar."""
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                        ("r", ctypes.c_long), ("b", ctypes.c_long)]
        r = RECT()
        try:
            if user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0) and r.b > r.t:
                return r.b - r.t
        except Exception:
            pass
        return self.root.winfo_screenheight() - 60

    # ------------------------------------------------------------- settings io
    def load_settings(self):
        data = {}
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        s = self.settings
        for k in ("repeat_mode", "count", "pos_mode", "x", "y", "hold_mode", "topmost"):
            if k in data:
                s[k] = data[k]

        def valid(v):
            return isinstance(v, list) and v and all(isinstance(i, int) for i in v)

        sel = data.get("selected", data.get("ctype"))      # "ctype" = older versions
        if sel == "Double":
            sel = "Two click"
        s["selected"] = sel if sel in CLICK_OPTIONS else MODES[0]

        # hotkeys from older versions (one shared settings block)
        hk = data.get("hotkeys")
        if hk is None and isinstance(data.get("hotkey"), int):
            hk = [data["hotkey"]]
        if valid(hk):
            hk = {m: hk for m in MODES if CLICK_OPTIONS[m] == len(hk)}
        if not isinstance(hk, dict):
            hk = {}
        saved = data.get("slots") if isinstance(data.get("slots"), dict) else {}

        slots, used = {}, []
        for m in MODES:
            slot = default_slot(m)
            if "hold_mode" in data:                # older versions: one shared hold switch
                slot["hold"] = bool(data["hold_mode"])
            for k in SLOT_KEYS:                    # older versions: shared values -> every mode
                if k in data:
                    slot[k] = data[k]
            if valid(data.get("action_keys")):
                slot["keys"] = list(data["action_keys"])
            sv = saved.get(m) if isinstance(saved.get(m), dict) else None
            hot = hk.get(m)
            if sv:
                for k in SLOT_KEYS:
                    if k in sv:
                        slot[k] = sv[k]
                if valid(sv.get("keys")):
                    slot["keys"] = list(sv["keys"])
                if "hold" in sv:
                    slot["hold"] = bool(sv["hold"])
                if "enabled" in sv:
                    slot["enabled"] = bool(sv["enabled"])
                hot = sv.get("hotkey")
            for k in ("hours", "mins", "secs", "ms", "jitter"):
                slot[k] = str(slot[k])
            if slot["button"] not in BUTTONS:
                slot["button"] = "Left"
            if slot["action"] not in ("Mouse", "Keyboard"):
                slot["action"] = "Mouse"
            if not valid(hot) or len(hot) != CLICK_OPTIONS[m] or sorted(hot) in used:
                hot = list(DEFAULT_HOTKEYS[m])      # One click = 1 key, Two = 2, Three = 3
            slot["hotkey"] = list(hot)
            used.append(sorted(hot))
            slots[m] = slot
        s["slots"] = slots

    def save_settings(self):
        if not self.ready:
            return
        s = self.settings
        for key, var in self.gvars.items():
            s[key] = var.get()
        s["repeat_mode"] = "forever" if self.v_forever.get() else "count"
        s["pos_mode"] = "cursor" if self.v_cursor.get() else "fixed"
        s["topmost"] = bool(self.v_top.get())
        s["selected"] = self.sel
        data = {k: s[k] for k in ("selected", "repeat_mode", "count", "pos_mode",
                                  "x", "y", "topmost", "slots")}
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass

    # ---------------------------------------------------------------------- UI
    def label(self, parent, text, **kw):
        kw.setdefault("font", self.f_body)
        kw.setdefault("fg", FG)
        return tk.Label(parent, text=text, bg=CARD, **kw)

    def section(self, parent, text):
        lb = tk.Label(parent, text=text.upper(), bg=BG, fg=MUTED, font=self.f_small)
        lb.pack(anchor="w", padx=px(16), pady=(px(5), px(1)))
        return lb

    def build_ui(self):
        s = self.settings
        self.ready = False
        self.loading = False
        slot = s["slots"][self.sel]
        self.rows = {}

        # values of the mode that is being edited (written straight back into its slot)
        self.vars = {k: tk.StringVar(value=str(slot[k])) for k in EDIT_KEYS}
        for k, var in self.vars.items():
            var.trace_add("write", lambda *a, k=k: self.on_slot_var(k))
        # values shared by all modes
        self.gvars = {k: tk.StringVar(value=str(s[k])) for k in self.GLOBAL_KEYS}
        # on / off switch of every mode
        self.v_enabled = {m: tk.BooleanVar(value=bool(s["slots"][m]["enabled"])) for m in MODES}
        # click choice of every mode: Left / Middle / Right mouse button, or Key
        self.v_choice = {m: tk.StringVar(value=self.choice_of(m)) for m in MODES}
        for m in MODES:
            self.v_choice[m].trace_add("write", lambda *a, m=m: self.on_choice(m))
        for m in MODES:
            self.v_enabled[m].trace_add("write", lambda *a, m=m: self.on_enabled(m))

        self.v_forever = tk.BooleanVar(value=(s["repeat_mode"] == "forever"))
        self.v_cursor = tk.BooleanVar(value=(s["pos_mode"] == "cursor"))
        self.v_top = tk.BooleanVar(value=bool(s.get("topmost", True)))
        # "work only while I hold the hotkey" switch of every mode
        self.v_hold = {m: tk.BooleanVar(value=bool(s["slots"][m]["hold"])) for m in MODES}
        for m in MODES:
            self.v_hold[m].trace_add("write", lambda *a, m=m: self.on_hold(m))
        self.v_forever.trace_add("write", lambda *a: self.apply_dependencies())
        self.v_cursor.trace_add("write", lambda *a: self.apply_dependencies())
        self.v_top.trace_add("write", lambda *a: self.root.attributes("-topmost", bool(self.v_top.get())))

        CW = px(310)
        GAP = px(12)
        FULL = 2 * CW + GAP

        self.main = main = tk.Frame(self.root, bg=BG)
        main.pack(padx=px(14), pady=px(6))

        tk.Label(main, text="Auto Clicker", bg=BG, fg=FG, font=self.f_title).pack(anchor="w", padx=px(16))
        self.sub = tk.Label(main, text="", bg=BG, fg=MUTED, font=self.f_body, justify="left",
                            wraplength=FULL - px(32))
        self.sub.pack(anchor="w", padx=px(16))

        # ---- Click modes (full width): switch + hotkey of each mode, all can run together
        self.section(main, "Click modes  -  switch on the ones you want, they can work together")
        card = Card(main, FULL)
        for m in MODES:
            self.build_mode_row(card, m)
        row = card.row(pady=(px(1), px(3)))
        self.label(row, "One click = 1 key   -   Two click = 2 keys   -   Three click = 3 keys, held together",
                   fg=MUTED, font=self.f_small).pack(side="left")
        card.finish()
        card.pack()

        cols = tk.Frame(main, bg=BG)
        cols.pack()
        left = tk.Frame(cols, bg=BG)
        left.pack(side="left", anchor="n")
        right = tk.Frame(cols, bg=BG)
        right.pack(side="left", anchor="n", padx=(GAP, 0))

        # ================= LEFT COLUMN  (interval of the selected mode) =================
        self.sec_edit = self.section(left, "Click interval")
        card = Card(left, CW)
        row = card.row(pady=(px(4), px(4)))
        for i, (key, cap) in enumerate((("hours", "hours"), ("mins", "mins"),
                                        ("secs", "secs"), ("ms", "ms"))):
            row.columnconfigure(i, weight=1, uniform="t")
            col = tk.Frame(row, bg=CARD)
            col.grid(row=0, column=i)
            PillEntry(col, self.vars[key], px(56), self.f_body).pack()
            tk.Label(col, text=cap, bg=CARD, fg=MUTED, font=self.f_small).pack(pady=(px(1), 0))
        row = card.row()
        self.label(row, "Random ± (ms)").pack(side="left")
        PillEntry(row, self.vars["jitter"], px(80), self.f_body).pack(side="right")
        card.finish()
        card.pack()

        # ================= RIGHT COLUMN  (shared by all modes) =================
        self.section(right, "Repeat (every mode)")
        card = Card(right, CW)
        row = card.row()
        self.label(row, "Until I stop it").pack(side="left")
        Toggle(row, self.v_forever).pack(side="right")
        row = card.row()
        self.label(row, "Number of times").pack(side="left")
        self.count_entry = PillEntry(row, self.gvars["count"], px(80), self.f_body)
        self.count_entry.pack(side="right")
        card.finish()
        card.pack()

        self.section(right, "Mouse position")
        card = Card(right, CW)
        row = card.row()
        self.label(row, "Where my cursor is").pack(side="left")
        Toggle(row, self.v_cursor).pack(side="right")
        row = card.row()
        self.label(row, "Fixed spot").pack(side="left")
        self.y_entry = PillEntry(row, self.gvars["y"], px(60), self.f_body)
        self.y_entry.pack(side="right")
        self.label(row, "Y", fg=MUTED, font=self.f_small).pack(side="right", padx=(px(8), px(4)))
        self.x_entry = PillEntry(row, self.gvars["x"], px(60), self.f_body)
        self.x_entry.pack(side="right")
        self.label(row, "X", fg=MUTED, font=self.f_small).pack(side="right", padx=(px(8), px(4)))
        row = card.row(pady=(px(4), px(4)))
        self.pick_btn = TextButton(row, "Pick a spot with the mouse (3 s)", self.pick_position, self.f_body)
        self.pick_btn.pack(side="left")
        card.finish()
        card.pack()

        self.section(right, "Window")
        card = Card(right, CW)
        row = card.row()
        self.label(row, "Keep on top").pack(side="left")
        Toggle(row, self.v_top).pack(side="right")
        card.finish()
        card.pack()

        # ---- Start button + status
        self.start_btn = BigButton(main, FULL, lambda: self.toggle(from_button=True), self.f_btn)
        self.start_btn.pack(pady=(px(8), px(2)))
        self.status = tk.Label(main, text="Ready", bg=BG, fg=MUTED, font=self.f_small)
        self.status.pack()
        self.ready = True
        self.set_ui_running()

    def build_mode_row(self, card, m):
        """One block per click mode:
        | name / summary / [Left|Middle|Right|Key] [Set key] ....  [keys] Change (switch)
        |                                                         Hold to work (switch)"""
        row = card.row(pady=(px(5), px(5)))
        acc = tk.Frame(row, width=px(3), bg=CARD)            # blue bar = the mode you are editing
        acc.pack(side="left", fill="y", padx=(0, px(10)))
        rt = tk.Frame(row, bg=CARD)
        rt.pack(side="right")
        top = tk.Frame(rt, bg=CARD)
        top.pack(anchor="e")
        Toggle(top, self.v_enabled[m]).pack(side="right")
        btn = TextButton(top, "Change", lambda m=m: self.start_recording(m), self.f_body)
        btn.pack(side="right", padx=(px(10), px(14)))
        chips = tk.Frame(top, bg=CARD)
        chips.pack(side="right")
        bot = tk.Frame(rt, bg=CARD)                          # this mode's own hold switch
        bot.pack(anchor="e", pady=(px(4), 0))
        Toggle(bot, self.v_hold[m]).pack(side="right")
        holdlbl = tk.Label(bot, text="Hold to work", bg=CARD, fg=MUTED, font=self.f_small)
        holdlbl.pack(side="right", padx=(0, px(8)))
        txt = tk.Frame(row, bg=CARD)
        txt.pack(side="left")
        name = tk.Label(txt, text=m, bg=CARD, fg=FG, font=self.f_bold, anchor="w")
        name.pack(anchor="w")
        sub = tk.Label(txt, text="", bg=CARD, fg=MUTED, font=self.f_small, anchor="w", width=40)
        sub.pack(anchor="w")
        ctl = tk.Frame(txt, bg=CARD)                         # this mode's own click choice
        ctl.pack(anchor="w", pady=(px(3), 0))
        seg = Segmented(ctl, CHOICES, self.v_choice[m], px(190), self.f_seg, self.f_segb)
        seg.pack(side="left")
        keybtn = TextButton(ctl, "Set key", lambda m=m: self.start_recording("key:" + m), self.f_body)
        keybtn.pack(side="left", padx=(px(10), 0))
        self.rows[m] = {"acc": acc, "name": name, "sub": sub, "chips": chips, "btn": btn,
                        "seg": seg, "keybtn": keybtn, "holdlbl": holdlbl}
        for w in (row, txt, name, sub, chips, acc, ctl, rt, top, bot, holdlbl):   # click a row to edit it
            w.bind("<Button-1>", lambda e, m=m: self.select(m))

    def apply_dependencies(self):
        if not hasattr(self, "pick_btn"):
            return
        self.count_entry.set_enabled(not self.v_forever.get())
        fixed = not self.v_cursor.get()
        self.x_entry.set_enabled(fixed)
        self.y_entry.set_enabled(fixed)
        self.pick_btn.set_enabled(fixed)

    # ---------------------------------------------------------------- helpers
    def slot(self, m=None):
        return self.settings["slots"][m or self.sel]

    def gint(self, key, default=0):
        return num(self.gvars[key].get(), default)

    def slot_ms(self, slot):
        return (num(slot["hours"]) * 3600000 + num(slot["mins"]) * 60000
                + num(slot["secs"]) * 1000 + num(slot["ms"]))

    def say(self, text, color=MUTED):
        self.status.config(text=text, fg=color)

    def counts_text(self, only=None):
        names = only if only is not None else [m for m in MODES if self.counts[m]]
        return "  -  ".join(f"{m} {self.counts[m]:,}" for m in names)

    def on_hold(self, m):
        """The "Hold to work" switch of a mode changed."""
        if not self.ready:
            return
        self.slot(m)["hold"] = bool(self.v_hold[m].get())
        if self.runs[m]:
            self.stop_slot(m)
        self.prev_down[m] = True
        self.refresh_hint()
        self.save_settings()

    def choice_of(self, m):
        slot = self.slot(m)
        return "Key" if slot["action"] == "Keyboard" else slot["button"]

    def on_choice(self, m):
        """The Left / Middle / Right / Key box of a mode changed -> store it in that mode."""
        if not self.ready:
            return
        c = self.v_choice[m].get()
        slot = self.slot(m)
        if c == "Key":
            slot["action"] = "Keyboard"
        else:
            slot["action"], slot["button"] = "Mouse", c
        if m != self.sel:
            self.select(m)
        self.refresh_rows()
        self.save_settings()

    def on_slot_var(self, key):
        """An entry box of the edited mode changed -> store it in that mode."""
        if not self.ready or self.loading:
            return
        self.slot()[key] = self.vars[key].get()
        self.update_row_status(self.sel)

    def on_enabled(self, m):
        if not self.ready:
            return
        self.slot(m)["enabled"] = bool(self.v_enabled[m].get())
        if not self.slot(m)["enabled"]:
            self.stop_slot(m)
        self.prev_down[m] = True        # needs a fresh key press after switching on
        self.refresh_all()
        self.save_settings()

    def select(self, m):
        """Show the settings of another click mode."""
        if m == self.sel:
            return
        if self.rec:
            self.cancel_recording()
        self.sel = m
        self.settings["selected"] = m
        slot = self.slot()
        self.loading = True
        for k in EDIT_KEYS:
            self.vars[k].set(str(slot[k]))
        self.loading = False
        self.refresh_all()
        self.apply_dependencies()

    def render_chips(self, m, keys=None, recording=False):
        """One small box per key of the mode's hotkey: 1 / 2 / 3."""
        r = self.rows[m]
        slot = self.slot(m)
        n = CLICK_OPTIONS[m]
        shown = list(keys) if keys is not None else list(slot["hotkey"])
        dim = not slot["enabled"]
        for w in r["chips"].winfo_children():
            w.destroy()
        for i in range(n):
            if i < len(shown):
                text, fg = vk_name(shown[i]), (DISABLED if dim else FG)
            else:
                text, fg = ("...", BLUE) if recording else ("-", DISABLED)
            lb = tk.Label(r["chips"], text=text, bg=FIELD, fg=fg, font=self.f_segb,
                          width=max(3, len(text)), padx=px(4), pady=px(2))
            lb.pack(side="left", padx=(px(4), 0))
            lb.bind("<Button-1>", lambda e, m=m: self.select(m))

    def mode_summary(self, m):
        slot = self.slot(m)
        if slot["action"] == "Mouse":
            what = f"{slot['button']} mouse"
        else:
            kn = combo_name(slot["keys"])
            what = "Key " + (kn if len(kn) <= 14 else kn[:13] + "...")
        return f"{what}  -  every {fmt_ms(max(1, self.slot_ms(slot)))}"

    def update_row_status(self, m):
        """Light update of the grey line under the mode name (called often)."""
        r = self.rows.get(m)
        if not r:
            return
        run = self.runs[m]
        if run:
            text, color = f"Running  -  {self.counts[m]:,} {run['word']}", GREEN
        else:
            text = self.mode_summary(m)
            color = MUTED if self.slot(m)["enabled"] else DISABLED
        if r["sub"].cget("text") != text or str(r["sub"].cget("fg")) != color:
            r["sub"].config(text=text, fg=color)

    def refresh_rows(self):
        for m in MODES:
            r = self.rows[m]
            en = self.slot(m)["enabled"]
            r["acc"].config(bg=BLUE if m == self.sel else CARD)
            r["name"].config(fg=(BLUE if m == self.sel else FG) if en else DISABLED)
            self.render_chips(m)
            self.update_row_status(m)
            r["seg"].set_enabled(en)
            r["holdlbl"].config(fg=MUTED if en else DISABLED)
            r["keybtn"].set_enabled(en and self.slot(m)["action"] == "Keyboard")

    def refresh_hint(self):
        en = [m for m in MODES if self.slot(m)["enabled"]]
        if not en:
            self.sub.config(text="Switch on a click mode below to use its hotkey")
            return
        holds = [self.slot(m)["hold"] for m in en]
        if all(holds):
            names = "  /  ".join(combo_name(self.slot(m)["hotkey"]) for m in en)
            self.sub.config(text=f"Hold {names} to work, let go to stop")
        elif not any(holds):
            names = "  /  ".join(combo_name(self.slot(m)["hotkey"]) for m in en)
            self.sub.config(text=f"Press {names} to start / stop")
        else:
            parts = [("Hold " if self.slot(m)["hold"] else "Press ") + combo_name(self.slot(m)["hotkey"])
                     for m in en]
            self.sub.config(text="  /  ".join(parts))

    def refresh_all(self):
        self.refresh_rows()
        self.refresh_hint()
        self.sec_edit.config(text=f"Click interval  -  {self.sel}".upper())

    def set_ui_running(self):
        if any(self.runs.values()):
            self.start_btn.set("Stop", RED)
        else:
            self.start_btn.set("Start", GREEN)

    def pick_position(self):
        self.say("Move your mouse to the target spot... (3 s)", BLUE)
        self.root.after(3000, self._capture_position)

    def _capture_position(self):
        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        self.gvars["x"].set(str(pt.x))
        self.gvars["y"].set(str(pt.y))
        self.v_cursor.set(False)
        self.say(f"Position set to ({pt.x}, {pt.y})")

    # ----------------------------------------------------------------- hotkey
    def reset_rec_buttons(self):
        for m in MODES:
            self.rows[m]["btn"].config(text="Change")
            self.rows[m]["keybtn"].config(text="Set key")

    def cancel_recording(self):
        self.rec = None
        self.reset_rec_buttons()
        self.refresh_all()

    def start_recording(self, target):
        """target: a click mode name (its hotkey) or "key:<mode>" (key(s) that mode presses)."""
        mode = target[4:] if target.startswith("key:") else target
        self.select(mode)
        self.rec = None
        self.reset_rec_buttons()
        self.refresh_all()
        self.rec = {"target": target, "keys": []}
        if target.startswith("key:"):
            self.rows[mode]["keybtn"].config(text="Press...")
            self.rows[mode]["sub"].config(text="Press the key(s)...  Esc = cancel", fg=BLUE)
        else:
            self.rows[target]["btn"].config(text="Press...")
            self.render_chips(target, [], recording=True)

    def poll_recording(self):
        """Collect every key held together; finish when they are all released."""
        rec = self.rec
        target = rec["target"]
        is_key = target.startswith("key:")
        limit = MAX_COMBO if is_key else CLICK_OPTIONS[target]
        pressed = [vk for vk in range(0x08, 0xFF)
                   if vk not in BLOCKED_VKS and user32.GetAsyncKeyState(vk) & 0x8000]
        changed = False
        for vk in pressed:
            if vk not in rec["keys"] and len(rec["keys"]) < limit:
                rec["keys"].append(vk)
                changed = True
        if changed and not is_key:
            self.render_chips(target, sorted(rec["keys"], key=lambda v: v not in MODIFIERS),
                              recording=True)
        if pressed or not rec["keys"]:
            return
        keys = sorted(rec["keys"], key=lambda v: v not in MODIFIERS)   # modifiers first
        self.rec = None
        msg = None
        if keys != [0x1B]:   # Esc alone cancels
            if is_key:
                self.slot(target[4:])["keys"] = keys
            else:
                need = CLICK_OPTIONS[target]
                taken = [m for m in MODES if m != target
                         and sorted(self.slot(m)["hotkey"]) == sorted(keys)]
                if len(keys) != need:
                    msg = f"{target} needs exactly {need} key{'s' if need > 1 else ''} held together"
                elif taken:
                    msg = f"{combo_name(keys)} is already the hotkey for {taken[0]}"
                else:
                    self.slot(target)["hotkey"] = keys
        self.prev_down = {m: True for m in MODES}
        self.reset_rec_buttons()
        self.refresh_all()
        self.save_settings()
        if msg:
            self.flash(msg)

    def flash(self, msg):
        """Show a red message that is not overwritten by the live counter for a few seconds."""
        self.msg_until = time.time() + 3
        self.say(msg, RED)

    def poll(self):
        """Runs every 25 ms: key recording, hotkeys of every mode, live counter."""
        try:
            while self.finished:                 # modes that reached their repeat count
                m, run = self.finished.pop(0)
                self.on_finished(m, run)
            if self.rec:
                self.poll_recording()
            else:
                self.poll_hotkeys()
            run = [m for m in MODES if self.runs[m]]
            for m in run:
                self.update_row_status(m)
            if run and time.time() >= self.msg_until:
                self.say("Running  -  " + self.counts_text(run), GREEN)
        except Exception:
            pass                                 # never let one bad tick stop the hotkeys
        finally:
            self.root.after(25, self.poll)

    def poll_hotkeys(self):
        slots = self.settings["slots"]
        en = [m for m in MODES if slots[m]["enabled"]]
        raw = {m: all(user32.GetAsyncKeyState(v) & 0x8000 for v in slots[m]["hotkey"]) for m in en}
        for m in en:
            hold = slots[m]["hold"]
            mine = set(slots[m]["hotkey"])
            # a shorter combo that is part of a longer one being held stays quiet (longest wins)
            down = raw[m] and not any(raw[n] and mine < set(slots[n]["hotkey"]) for n in en if n != m)
            prev = self.prev_down[m]
            run = self.runs[m]
            if hold:
                if down and not prev and run is None and self.countdown_job is None:
                    self.start_slot(m, by_hold=True)
                elif run is not None and run["hold"] and not down:
                    self.stop_slot(m)
                elif run is not None and not run["hold"] and down and not prev:
                    self.stop_slot(m)          # started with the button -> hotkey press stops it
            elif down and not prev:
                if self.countdown_job is not None:
                    self.cancel_countdown()
                elif run is not None:
                    self.stop_slot(m)
                else:
                    self.start_slot(m)
            self.prev_down[m] = down
        for m in MODES:
            if m not in en:
                self.prev_down[m] = True

    # ---------------------------------------------------------------- clicking
    def toggle(self, from_button=False):
        """The big Start / Stop button: starts or stops every switched-on mode."""
        if any(self.runs.values()):
            self.stop_all()
        elif self.countdown_job is not None:
            self.cancel_countdown()
        elif not any(self.slot(m)["enabled"] for m in MODES):
            self.flash("Switch on at least one click mode first")
        elif from_button:
            self.begin_countdown(3)  # time to move the mouse off the button
        else:
            self.start_all()

    def begin_countdown(self, n):
        if n == 0:
            self.countdown_job = None
            self.start_all()
            return
        self.start_btn.set(f"Cancel ({n})", RED)
        mouse = any(self.slot(m)["enabled"] and self.slot(m)["action"] == "Mouse" for m in MODES)
        if mouse:
            self.say("Move your mouse to where you want to click...", BLUE)
        else:
            self.say("Switch to the window you want to type in...", BLUE)
        self.countdown_job = self.root.after(1000, lambda: self.begin_countdown(n - 1))

    def cancel_countdown(self):
        if self.countdown_job is not None:
            self.root.after_cancel(self.countdown_job)
            self.countdown_job = None
        self.set_ui_running()
        self.say("Cancelled")

    def start_all(self):
        for m in MODES:
            if self.slot(m)["enabled"]:
                self.start_slot(m)
        self.set_ui_running()

    def start_slot(self, m, by_hold=False):
        slot = self.slot(m)
        if not slot["enabled"] or self.runs[m] is not None:
            return False
        self.save_settings()
        mode = slot["action"]
        keys = list(slot["keys"])
        all_hotkeys = {v for n in MODES if self.slot(n)["enabled"] for v in self.slot(n)["hotkey"]}
        if mode == "Keyboard" and set(keys) & all_hotkeys:
            self.set_ui_running()
            self.flash(f"{m}: the key to press is also one of your hotkeys - change one of them")
            return False
        cfg = {
            "mode": mode,
            "keys": keys,
            "hotkeys": list(slot["hotkey"]),
            "interval": max(self.slot_ms(slot), 1) / 1000.0,
            "jitter": num(slot["jitter"]) / 1000.0,
            "button": BUTTONS.get(slot["button"], BUTTONS["Left"]),
            "per": CLICK_OPTIONS[m],
            "hold": bool(slot["hold"]),
            "limit": None if self.v_forever.get() else max(1, self.gint("count", 1)),
            "fixed": mode == "Mouse" and not self.v_cursor.get(),
            "x": self.gint("x"), "y": self.gint("y"),
        }
        run = {"stop": threading.Event(), "hold": by_hold,
               "word": "clicks" if mode == "Mouse" else "presses"}
        self.counts[m] = 0
        self.runs[m] = run
        self.update_row_status(m)
        self.set_ui_running()
        threading.Thread(target=self.click_loop, args=(m, cfg, run), daemon=True).start()
        return True

    def stop_slot(self, m):
        run = self.runs[m]
        if run is None:
            return
        run["stop"].set()
        self.runs[m] = None
        self.after_stop("Stopped")

    def stop_all(self):
        running = [m for m in MODES if self.runs[m]]
        for m in running:
            self.runs[m]["stop"].set()
            self.runs[m] = None
        if running:
            self.after_stop("Stopped")

    def after_stop(self, word):
        for m in MODES:
            self.update_row_status(m)
        self.set_ui_running()
        if not any(self.runs.values()):
            self.say(f"{word}  ({self.counts_text()})" if self.counts_text() else word)

    def on_finished(self, m, run):
        if self.runs[m] is run:          # the repeat count of this mode was reached
            self.runs[m] = None
            self.after_stop("Done")

    def click_loop(self, m, cfg, run):
        stop = run["stop"]
        down, up = cfg["button"]
        keyboard = cfg["mode"] == "Keyboard"
        # If the hotkey is still held, wait for release so it doesn't mix with the pressed keys
        t0 = time.time()
        while (not stop.is_set() and not cfg["hold"] and time.time() - t0 < 3
               and any(user32.GetAsyncKeyState(v) & 0x8000 for v in cfg["hotkeys"])):
            time.sleep(0.01)
        done = 0
        while not stop.is_set():
            if cfg["limit"] is not None and done >= cfg["limit"]:
                break
            if cfg["fixed"]:
                user32.SetCursorPos(cfg["x"], cfg["y"])
            for i in range(cfg["per"]):
                with IO_LOCK:
                    if keyboard:
                        for vk in cfg["keys"]:
                            send_key(vk, False)
                        time.sleep(0.005)
                        for vk in reversed(cfg["keys"]):
                            send_key(vk, True)
                    else:
                        user32.mouse_event(down, 0, 0, 0, 0)
                        user32.mouse_event(up, 0, 0, 0, 0)
                if cfg["per"] > 1 and i < cfg["per"] - 1:
                    time.sleep(0.03)
            done += 1
            self.counts[m] = done
            wait = max(0.001, cfg["interval"] + random.uniform(-cfg["jitter"], cfg["jitter"]))
            if stop.wait(wait):
                break
        if not stop.is_set():
            self.finished.append((m, run))

    def on_close(self):
        for m in MODES:
            if self.runs[m]:
                self.runs[m]["stop"].set()
        self.save_settings()
        self.root.destroy()


def main():
    global SCALE
    root = tk.Tk()
    try:
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0) * UI_SHRINK
    except Exception:
        SCALE = UI_SHRINK
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
