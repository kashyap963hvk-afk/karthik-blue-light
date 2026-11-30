# Karthik Blue Light - eye care app for Windows (Python 3.9+, no extra packages)
import ctypes, json, os, sys, time, math, datetime, queue, threading
import tkinter as tk
from tkinter import ttk, colorchooser
IS_WIN = sys.platform == "win32"
if IS_WIN:
    import ctypes.wintypes as wt, winreg
    user = ctypes.windll.user32; gdi = ctypes.windll.gdi32

APP = "Karthik Blue Light"; VERSION = "1.0.0"
CFG = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "KarthikBlueLight", "settings.json")
DEFAULT = {"temp": 6500, "bright": 100, "auto": False, "day": "07:00", "night": "19:00",
    "day_temp": 6500, "day_bright": 100, "night_temp": 3400, "night_bright": 85, "preset": "Custom",
    "break_on": False, "work": 45, "rest": 5, "long_every": 0, "long_len": 15, "mode": "gentle",
    "blink": 0, "idle_reset": True, "focus_alpha": 50, "focus_color": "#000000", "focus_h": 300,
    "dim_alpha": 60, "theme": "dark", "autostart": False}
PRESETS = {"Pause": (6500, 100), "Health": (4500, 80), "Game": (6000, 100), "Movie": (5000, 90),
    "Office": (5500, 90), "Editing": (6200, 95), "Reading": (4000, 85)}
THEMES = {"dark": {"bg": "#1b1b1b", "side": "#202426", "card": "#24292c", "fg": "#e8e8e8", "acc": "#1fa3b3", "mut": "#9aa"},
          "light": {"bg": "#f4f6f7", "side": "#e6eaec", "card": "#ffffff", "fg": "#1b1b1b", "acc": "#0f8a99", "mut": "#567"}}

def load():
    try:
        with open(CFG) as f: return {**DEFAULT, **json.load(f)}
    except Exception: return dict(DEFAULT)
def save(c):
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    with open(CFG, "w") as f: json.dump(c, f, indent=1)

def kelvin_rgb(k):
    t = max(1000, min(40000, k)) / 100.0
    r = 255 if t <= 66 else 329.698727446 * (t - 60) ** -0.1332047592
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * (t - 60) ** -0.0755148492
    b = 255 if t >= 66 else (0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307)
    return tuple(max(0.0, min(1.0, x / 255.0)) for x in (r, g, b))

def build_ramp(k, bright):
    n = kelvin_rgb(6500); r, g, b = (min(1.0, x / y) for x, y in zip(kelvin_rgb(k), n)); f = bright / 100.0; out = []
    for ch in (r, g, b):
        out += [int(min(65535, i * 257 * f * ch)) for i in range(256)]
    return out

if IS_WIN:
    class DD(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                    ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]
def displays():
    out, i = [], 0
    while IS_WIN:
        d = DD(); d.cb = ctypes.sizeof(d)
        if not user.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0): break
        if d.StateFlags & 1: out.append(d.DeviceName)
        i += 1
    return out
def set_gamma(k, bright, monitor=None):
    if not IS_WIN: return False
    arr = (ctypes.c_ushort * 768)(*build_ramp(k, bright)); ok = True
    for n, name in enumerate(displays()):
        if monitor is not None and n != monitor: continue
        hdc = gdi.CreateDCW(name, None, None, None)
        if hdc:
            ok = bool(gdi.SetDeviceGammaRamp(hdc, ctypes.byref(arr))) and ok; gdi.DeleteDC(hdc)
    return ok

def clickthrough(w):
    if not IS_WIN: return
    w.update_idletasks(); h = user.GetParent(w.winfo_id())
    user.SetWindowLongW(h, -20, user.GetWindowLongW(h, -20) | 0x80000 | 0x20 | 0x80)
def idle_seconds():
    if not IS_WIN: return 0
    class LII(ctypes.Structure): _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    l = LII(); l.cbSize = ctypes.sizeof(l); user.GetLastInputInfo(ctypes.byref(l))
    return (ctypes.windll.kernel32.GetTickCount() - l.dwTime) / 1000.0
def key_down(vk): return IS_WIN and bool(user.GetAsyncKeyState(vk) & 0x8000)
def set_autostart(on):
    if not IS_WIN: return
    cmd = f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable.replace("python.exe","pythonw.exe")}" "{os.path.abspath(__file__)}"'
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
    if on: winreg.SetValueEx(k, "KarthikBlueLight", 0, winreg.REG_SZ, cmd)
    else:
        try: winreg.DeleteValue(k, "KarthikBlueLight")
        except FileNotFoundError: pass
    winreg.CloseKey(k)

HOTKEYS = {1: ("F", "Reading focus"), 2: ("S", "Spotlight focus"), 3: ("D", "Dim active window"), 4: ("P", "Pause filter"), 5: ("B", "Break now")}
def hotkey_thread(q):
    for i, (key, _) in HOTKEYS.items(): user.RegisterHotKey(None, i, 0x1 | 0x2 | 0x4000, ord(key))
    msg = wt.MSG()
    while user.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == 0x0312: q.put(msg.wParam)

class Focus:
    def __init__(s, app, spot):
        s.app, s.spot, s.on = app, spot, True; c = app.cfg
        s.wins = []
        for _ in range(4 if spot else 2):
            w = tk.Toplevel(app.root); w.overrideredirect(True); w.attributes("-topmost", True)
            w.attributes("-alpha", c["focus_alpha"] / 100); w.configure(bg=c["focus_color"]); clickthrough(w); s.wins.append(w)
        s.tick()
    def tick(s):
        if not s.on: return
        if key_down(0x1B): return s.stop()
        r = s.app.root; sw, sh = r.winfo_screenwidth(), r.winfo_screenheight(); x, y = r.winfo_pointerxy(); h = s.app.cfg["focus_h"]
        top, bot = max(0, y - h // 2), min(sh, y + h // 2)
        g = [(0, 0, sw, top), (0, bot, sw, sh - bot)]
        if s.spot:
            l, rt = max(0, x - h), min(sw, x + h); g += [(0, top, l, bot - top), (rt, top, sw - rt, bot - top)]
        for w, (a, b, cw, ch) in zip(s.wins, g): w.geometry(f"{max(1,cw)}x{max(1,ch)}+{a}+{b}")
        r.after(30, s.tick)
    def stop(s):
        s.on = False
        for w in s.wins: w.destroy()
        s.app.focus = None

class Dimmer:
    def __init__(s, app):
        s.app = app; s.w = tk.Toplevel(app.root); s.w.overrideredirect(True); s.w.attributes("-topmost", True)
        s.w.configure(bg="black"); s.w.attributes("-alpha", app.cfg["dim_alpha"] / 100); clickthrough(s.w); s.on = True; s.tick()
    def tick(s):
        if not s.on or not IS_WIN: return
        h = user.GetForegroundWindow(); rc = wt.RECT()
        mine = user.GetParent(s.app.root.winfo_id())
        if h and h != mine and user.GetWindowRect(h, ctypes.byref(rc)) and rc.right - rc.left > 50:
            s.w.geometry(f"{rc.right-rc.left}x{rc.bottom-rc.top}+{rc.left}+{rc.top}"); s.w.deiconify()
        else: s.w.withdraw()
        s.app.root.after(150, s.tick)
    def stop(s): s.on = False; s.w.destroy(); s.app.dimmer = None

class Breaks:
    def __init__(s, app):
        s.app = app; s.left = app.cfg["work"] * 60; s.cycles = 0; s.paused_until = 0; s.win = None; s.blink_left = app.cfg["blink"] * 60
    def reset(s): s.left = s.app.cfg["work"] * 60
    def tick(s):
        c = s.app.cfg
        if c["blink"]:
            s.blink_left -= 1
            if s.blink_left <= 0: s.blink_left = c["blink"] * 60; s.toast("Blink reminder", "Blink slowly 10 times and look 20 ft away.")
        if not c["break_on"] or s.win or time.time() < s.paused_until: return
        if c["idle_reset"] and idle_seconds() > c["rest"] * 60: s.reset(); return
        s.left -= 1
        if s.left <= 0: s.start()
    def start(s):
        c = s.app.cfg; s.cycles += 1
        long = c["long_every"] and s.cycles % c["long_every"] == 0
        secs = (c["long_len"] if long else c["rest"]) * 60
        if c["mode"] == "gentle":
            s.toast("Time for a break", f"Rest your eyes for {secs//60} min."); s.reset(); return
        s.full(secs, c["mode"] == "strict")
    def toast(s, title, text):
        r = s.app.root; t = tk.Toplevel(r); t.overrideredirect(True); t.attributes("-topmost", True); th = s.app.th
        t.configure(bg=th["card"]); tk.Label(t, text=title, bg=th["card"], fg=th["acc"], font=("Segoe UI", 12, "bold")).pack(padx=16, pady=(12, 2), anchor="w")
        tk.Label(t, text=text, bg=th["card"], fg=th["fg"], font=("Segoe UI", 10)).pack(padx=16, pady=(0, 12), anchor="w")
        t.update_idletasks(); t.geometry(f"+{r.winfo_screenwidth()-t.winfo_width()-20}+{r.winfo_screenheight()-t.winfo_height()-60}")
        r.after(8000, t.destroy)
    def full(s, secs, strict):
        r = s.app.root; w = tk.Toplevel(r); s.win = w; w.attributes("-fullscreen", True); w.attributes("-topmost", True)
        w.configure(bg="#0e1a1c"); w.protocol("WM_DELETE_WINDOW", lambda: None)
        tk.Label(w, text="Look away from the screen", fg="white", bg="#0e1a1c", font=("Segoe UI", 28)).pack(expand=True, side="top", anchor="s")
        lab = tk.Label(w, fg="#1fa3b3", bg="#0e1a1c", font=("Segoe UI", 64, "bold")); lab.pack()
        if not strict: tk.Button(w, text="Skip", command=s.end, font=("Segoe UI", 12), width=10).pack(pady=20)
        tk.Label(w, bg="#0e1a1c").pack(expand=True)
        end = time.time() + secs
        def upd():
            if s.win is not w: return
            rem = int(end - time.time())
            if rem <= 0: return s.end()
            lab.config(text=f"{rem//60:02d}:{rem%60:02d}"); w.lift(); w.after(500, upd)
        upd()
    def end(s):
        if s.win: s.win.destroy()
        s.win = None; s.reset()

class App:
    def __init__(s):
        s.cfg = load(); s.th = THEMES[s.cfg["theme"]]; s.focus = s.dimmer = None; s.filter_paused = False
        s.root = tk.Tk(); s.root.title(APP); s.root.geometry("900x620"); s.root.minsize(820, 560)
        s.root.protocol("WM_DELETE_WINDOW", s.root.iconify)
        s.breaks = Breaks(s); s.q = queue.Queue(); s.monitor = None; s.vars = {}
        if IS_WIN: threading.Thread(target=hotkey_thread, args=(s.q,), daemon=True).start()
        s.build(); s.apply(); s.loop_1s(); s.poll()
    def v(s, key, kind=tk.IntVar):
        if key not in s.vars:
            var = kind(value=s.cfg[key]); s.vars[key] = var
            var.trace_add("write", lambda *a, k=key, vv=var: s._safe(k, vv))
        return s.vars[key]
    def _safe(s, k, vv):
        try: s.set(k, vv.get())
        except (tk.TclError, ValueError): pass
    def set(s, k, val):
        s.cfg[k] = val; save(s.cfg)
        if k in ("temp", "bright"): s.apply()
        if k == "autostart":
            try: set_autostart(val)
            except Exception as e: print(e)
        if k in ("work",): s.breaks.reset()
    def apply(s):
        if s.filter_paused: set_gamma(6500, 100); return
        ok = set_gamma(s.cfg["temp"], s.cfg["bright"], s.monitor)
        if hasattr(s, "status"): s.status.config(text="" if ok or not IS_WIN else "Windows rejected this level. See README: GdiIcmGammaRange.")
    def card(s, parent, **kw):
        return tk.Frame(parent, bg=s.th["card"], **kw)
    def lab(s, p, t, size=10, bold=False, fg=None, bg=None):
        return tk.Label(p, text=t, bg=bg or p["bg"], fg=fg or s.th["fg"], font=("Segoe UI", size, "bold" if bold else "normal"))
    def scale(s, p, key, a, b, res=1):
        return tk.Scale(p, from_=a, to=b, orient="horizontal", resolution=res, variable=s.v(key), length=420,
                        bg=p["bg"], fg=s.th["fg"], troughcolor=s.th["side"], highlightthickness=0, activebackground=s.th["acc"])
    def btn(s, p, t, cmd, w=10):
        return tk.Button(p, text=t, command=cmd, width=w, bg=s.th["side"], fg=s.th["fg"], relief="flat", activebackground=s.th["acc"], font=("Segoe UI", 10))
    def spin(s, p, key, a, b):
        return tk.Spinbox(p, from_=a, to=b, textvariable=s.v(key), width=6)
    def build(s):
        th = s.th; s.root.configure(bg=th["bg"])
        side = tk.Frame(s.root, bg=th["side"], width=190); side.pack(side="left", fill="y"); side.pack_propagate(False)
        s.lab(side, "  " + APP, 12, True).pack(pady=16, anchor="w")
        s.body = tk.Frame(s.root, bg=th["bg"]); s.body.pack(side="left", fill="both", expand=True, padx=20, pady=16)
        s.pages = {n: tk.Frame(s.body, bg=th["bg"]) for n in ("Display", "Break", "Focus", "MagicX", "Options", "About")}
        s.navbtn = {}
        for n in s.pages:
            b = tk.Button(side, text="   " + n, anchor="w", relief="flat", bg=th["side"], fg=th["fg"], font=("Segoe UI", 11),
                          activebackground=th["acc"], command=lambda n=n: s.show(n)); b.pack(fill="x", padx=8, pady=3, ipady=6); s.navbtn[n] = b
        s.page_display(); s.page_break(); s.page_focus(); s.page_magic(); s.page_options(); s.page_about(); s.show("Display")
    def show(s, n):
        for k, f in s.pages.items(): f.pack_forget(); s.navbtn[k].config(bg=s.th["side"])
        s.pages[n].pack(fill="both", expand=True); s.navbtn[n].config(bg=s.th["acc"])
    def page_display(s):
        p = s.pages["Display"]; top = tk.Frame(p, bg=p["bg"]); top.pack(anchor="w")
        mons = ["All Monitors"] + [str(i + 1) for i in range(max(1, len(displays())))]
        mv = tk.StringVar(value="All Monitors")
        def pick(*_): s.monitor = None if mv.get() == "All Monitors" else int(mv.get()) - 1; s.apply()
        for m in mons: tk.Radiobutton(top, text=m, value=m, variable=mv, command=pick, indicatoron=0, width=12, bg=s.th["side"], fg=s.th["fg"], selectcolor=s.th["acc"]).pack(side="left", padx=2)
        c = s.card(p); c.pack(fill="x", pady=10, ipady=8)
        s.lab(c, "Color temperature (K)   Warm <-> Cool").pack(anchor="w", padx=16, pady=(10, 0))
        row = tk.Frame(c, bg=c["bg"]); row.pack(anchor="w", padx=16)
        s.scale(row, "temp", 1900, 6500, 100).pack(side="left"); s.btn(row, "Reset", lambda: (s.v("temp").set(6500), s.v("bright").set(100)), 8).pack(side="left", padx=8)
        s.lab(c, "Brightness (%)   Dimmer <-> Brighter").pack(anchor="w", padx=16, pady=(10, 0)); s.scale(c, "bright", 30, 100).pack(anchor="w", padx=16)
        r2 = tk.Frame(c, bg=c["bg"]); r2.pack(fill="x", padx=16, pady=8)
        tk.Checkbutton(r2, text="Auto Day/Night (switches by time)", variable=s.v("auto", tk.BooleanVar), bg=c["bg"], fg=s.th["fg"], selectcolor=s.th["side"]).pack(side="left")
        for lbl, key in (("Day at", "day"), ("Night at", "night")):
            s.lab(r2, "   " + lbl).pack(side="left"); tk.Entry(r2, textvariable=s.v(key, tk.StringVar), width=6).pack(side="left")
        s.btn(r2, "Day", lambda: s.daynight("day"), 6).pack(side="right"); s.btn(r2, "Night", lambda: s.daynight("night"), 6).pack(side="right", padx=4)
        g = tk.Frame(p, bg=p["bg"]); g.pack(fill="x"); s.desc = s.lab(p, "", fg=s.th["mut"]); s.desc.pack(anchor="w", pady=6)
        info = {"Pause": "Turns the filter on/off.", "Health": "Warm and dim for long sessions.", "Game": "Near neutral colors, full brightness.",
                "Movie": "Slightly warm for comfortable viewing.", "Office": "Balanced for documents and email.",
                "Editing": "Close to true color for design and detail work.", "Reading": "Warm and soft for long reading.", "Custom": "Your own slider values."}
        for i, n in enumerate(list(PRESETS) + ["Custom"]):
            tk.Button(g, text=n, width=14, height=2, relief="flat", bg=s.th["card"], fg=s.th["fg"], activebackground=s.th["acc"],
                      command=lambda n=n: s.preset(n, info[n])).grid(row=i // 4, column=i % 4, padx=6, pady=6)
        s.status = s.lab(p, "", fg="#e06666"); s.status.pack(anchor="w")
    def preset(s, n, d):
        s.desc.config(text=d); s.cfg["preset"] = n
        if n == "Pause": s.filter_paused = not s.filter_paused; s.apply(); return
        s.filter_paused = False
        if n in PRESETS: t, b = PRESETS[n]; s.v("temp").set(t); s.v("bright").set(b)
    def daynight(s, which):
        s.v("temp").set(s.cfg[which + "_temp"]); s.v("bright").set(s.cfg[which + "_bright"])
    def page_break(s):
        p = s.pages["Break"]; s.lab(p, "Break reminder", 16, True).pack(anchor="w")
        tk.Checkbutton(p, text="On", variable=s.v("break_on", tk.BooleanVar), bg=p["bg"], fg=s.th["fg"], selectcolor=s.th["side"], command=s.breaks.reset).pack(anchor="e")
        c = s.card(p); c.pack(fill="x", pady=8, ipady=8); s.lab(c, "Next break in", fg=s.th["mut"]).pack()
        s.clock = s.lab(c, "--:--", 32, True); s.clock.pack()
        r = tk.Frame(c, bg=c["bg"]); r.pack(pady=6)
        for t, k, a, b in (("Work (min)", "work", 1, 180), ("Rest (min)", "rest", 1, 60), ("Long break every N (0=off)", "long_every", 0, 10), ("Long break (min)", "long_len", 5, 60)):
            f = tk.Frame(r, bg=c["bg"]); f.pack(side="left", padx=10); s.lab(f, t).pack(); s.spin(f, k, a, b).pack()
        r2 = tk.Frame(c, bg=c["bg"]); r2.pack(pady=6)
        s.pausev = tk.StringVar(value="Pause")
        ttk.OptionMenu(r2, s.pausev, "Pause", "30 min", "1 hour", "2 hours", "Resume", command=s.pause_breaks).pack(side="left", padx=6)
        s.btn(r2, "Break Now", s.breaks.start, 12).pack(side="left", padx=6)
        s.lab(p, "Break mode", 11, True).pack(anchor="w", pady=(10, 2)); m = tk.Frame(p, bg=p["bg"]); m.pack(fill="x")
        for val, t, d in (("gentle", "Gentle break", "Notification only"), ("full", "Fullscreen break", "Skippable"), ("strict", "Strict break", "Cannot be skipped")):
            tk.Radiobutton(m, text=f"{t}\n{d}", value=val, variable=s.v("mode", tk.StringVar), indicatoron=0, width=22, height=3,
                           bg=s.th["card"], fg=s.th["fg"], selectcolor=s.th["acc"]).pack(side="left", padx=6)
        s.btn(p, "Preview", lambda: s.breaks.full(10, False) if s.cfg["mode"] != "gentle" else s.breaks.toast("Preview", "This is a gentle break."), 10).pack(anchor="e", pady=6)
        a = tk.Frame(p, bg=p["bg"]); a.pack(fill="x", pady=6)
        s.lab(a, "Blink reminder every (min, 0=off)").pack(side="left"); s.spin(a, "blink", 0, 60).pack(side="left", padx=6)
        tk.Checkbutton(a, text="Reset timer when I'm away (idle)", variable=s.v("idle_reset", tk.BooleanVar), bg=p["bg"], fg=s.th["fg"], selectcolor=s.th["side"]).pack(side="left", padx=20)
    def pause_breaks(s, choice):
        mins = {"30 min": 30, "1 hour": 60, "2 hours": 120}.get(choice, 0); s.breaks.paused_until = time.time() + mins * 60
    def page_focus(s):
        p = s.pages["Focus"]; nb = ttk.Notebook(p); nb.pack(fill="both", expand=True)
        for spot, title, d in ((False, "Reading Focus", "Highlights a reading band that follows your mouse; dims the rest."),
                               (True, "Spotlight Focus", "Shows a bright box around your mouse; dims the rest.")):
            f = tk.Frame(nb, bg=s.th["bg"]); nb.add(f, text=title); s.lab(f, d).pack(anchor="w", pady=10)
            s.lab(f, "Transparency (%)").pack(anchor="w"); s.scale(f, "focus_alpha", 10, 90).pack(anchor="w")
            r = tk.Frame(f, bg=f["bg"]); r.pack(anchor="w", pady=6); s.lab(r, "Color  ").pack(side="left")
            sw = tk.Button(r, width=3, bg=s.cfg["focus_color"], relief="flat"); sw.pack(side="left")
            def pick(sw=sw):
                col = colorchooser.askcolor(s.cfg["focus_color"])[1]
                if col: s.set("focus_color", col); sw.config(bg=col)
            sw.config(command=pick)
            r2 = tk.Frame(f, bg=f["bg"]); r2.pack(anchor="w", pady=6); s.lab(r2, "Focus height (px)  ").pack(side="left"); s.spin(r2, "focus_h", 40, 1200).pack(side="left")
            s.lab(f, f"Hotkey: Ctrl+Alt+{'S' if spot else 'F'}", fg=s.th["mut"]).pack(anchor="w", pady=6)
            s.btn(f, "Preview (press Esc to quit)", lambda sp=spot: s.toggle_focus(sp), 26).pack(pady=10)
    def toggle_focus(s, spot):
        if s.focus: s.focus.stop()
        else: s.focus = Focus(s, spot)
    def page_magic(s):
        p = s.pages["MagicX"]; s.lab(p, "Magic Window", 16, True).pack(anchor="w")
        s.lab(p, "Dims whatever window is active, to make bright pages easier on the eyes.").pack(anchor="w", pady=6)
        s.lab(p, "Dim strength (%)").pack(anchor="w"); s.scale(p, "dim_alpha", 10, 90).pack(anchor="w")
        s.btn(p, "Toggle Magic Window", s.toggle_dim, 22).pack(anchor="w", pady=10)
        s.lab(p, "Hotkey: Ctrl+Alt+D", fg=s.th["mut"]).pack(anchor="w")
    def toggle_dim(s):
        if s.dimmer: s.dimmer.stop()
        else: s.dimmer = Dimmer(s)
    def page_options(s):
        p = s.pages["Options"]; s.lab(p, "General", 16, True).pack(anchor="w")
        tk.Checkbutton(p, text=f"Start {APP} when Windows starts", variable=s.v("autostart", tk.BooleanVar), bg=p["bg"], fg=s.th["fg"], selectcolor=s.th["side"]).pack(anchor="w", pady=4)
        s.lab(p, "Appearance (restart app to apply)").pack(anchor="w", pady=(10, 2))
        for t in ("dark", "light"):
            tk.Radiobutton(p, text=t.title(), value=t, variable=s.v("theme", tk.StringVar), bg=p["bg"], fg=s.th["fg"], selectcolor=s.th["side"]).pack(anchor="w")
        s.lab(p, "Night values", 11, True).pack(anchor="w", pady=(14, 2))
        r = tk.Frame(p, bg=p["bg"]); r.pack(anchor="w")
        s.lab(r, "Night temp (K) ").pack(side="left"); s.spin(r, "night_temp", 1900, 6500).pack(side="left")
        s.lab(r, "   Night brightness (%) ").pack(side="left"); s.spin(r, "night_bright", 30, 100).pack(side="left")
        s.lab(p, "Hotkeys", 11, True).pack(anchor="w", pady=(14, 2))
        for k, (key, name) in HOTKEYS.items(): s.lab(p, f"Ctrl+Alt+{key}  -  {name}", fg=s.th["mut"]).pack(anchor="w")
    def page_about(s):
        p = s.pages["About"]; s.lab(p, APP, 18, True).pack(anchor="w"); s.lab(p, f"Version {VERSION}  -  Free, no license, no limits").pack(anchor="w", pady=6)
        s.lab(p, f"Settings file: {CFG}", fg=s.th["mut"]).pack(anchor="w")
        s.btn(p, "Exit app (restores normal colors)", s.quit, 30).pack(anchor="w", pady=20)
    def loop_1s(s):
        s.breaks.tick(); c = s.cfg
        if c["break_on"]:
            l = max(0, s.breaks.left); s.clock.config(text=f"{l//60:02d}:{l%60:02d}")
        else: s.clock.config(text="--:--")
        if c["auto"] and int(time.time()) % 60 == 0:
            now = datetime.datetime.now().strftime("%H:%M")
            s.daynight("day" if c["day"] <= now < c["night"] else "night")
        s.root.after(1000, s.loop_1s)
    def poll(s):
        while not s.q.empty():
            i = s.q.get()
            if i == 1: s.toggle_focus(False)
            elif i == 2: s.toggle_focus(True)
            elif i == 3: s.toggle_dim()
            elif i == 4: s.filter_paused = not s.filter_paused; s.apply()
            elif i == 5: s.breaks.start()
        s.root.after(100, s.poll)
    def quit(s):
        set_gamma(6500, 100); s.root.destroy()
    def run(s):
        try: s.root.mainloop()
        finally: set_gamma(6500, 100)

if __name__ == "__main__":
    if IS_WIN:
        try: ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception: pass
    App().run()
