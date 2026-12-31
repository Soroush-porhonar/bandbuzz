"""BandBuzz window: edit sounds, apps and settings, start/stop the watcher. Run: python gui.py"""
import asyncio
import queue
import re
import shutil
import socket
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from pathlib import Path

import buzz

cfg = buzz.load_config()
engine = buzz.Engine(cfg)
logq = queue.Queue()
buzz.LOG = logq.put

root = tk.Tk()
root.title("BandBuzz")
root.minsize(640, 600)
root.option_add("*Font", "{Segoe UI} 10")
style = ttk.Style()
style.configure("TLabelframe.Label", font=("Segoe UI", 10, "bold"), foreground="#1f6feb")
style.configure("Start.TButton", font=("Segoe UI", 12, "bold"), padding=(18, 8))
style.configure("TNotebook.Tab", padding=(14, 6))


def save():
    buzz.save_config(cfg)


def bg(coro_fn, *args):
    """Run an async job (scan/pair/test) off the GUI thread; errors go to the log."""
    def job():
        try:
            return asyncio.run(coro_fn(*args))
        except Exception as e:
            buzz.LOG(f"error: {e!r}")
    threading.Thread(target=job, daemon=True).start()


class Editor(ttk.LabelFrame):
    """A list with Add/Remove (+ optional extra buttons). `items()` -> list of str."""

    def __init__(self, parent, title, items, add, remove, entry=True, extra=()):
        super().__init__(parent, text=title, padding=6)
        self.items, self.add_fn, self.remove_fn = items, add, remove
        self.lb = tk.Listbox(self, height=2 if entry else 3, exportselection=False)
        self.lb.grid(row=0, column=0, columnspan=4, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.text = tk.StringVar()
        col = 0
        if entry:
            e = ttk.Entry(self, textvariable=self.text)
            e.grid(row=1, column=0, sticky="ew", pady=(4, 0))
            e.bind("<Return>", lambda _: self.add())
            col = 1
        ttk.Button(self, text="Add" if entry else "Add...", command=self.add).grid(row=1, column=col, pady=(4, 0))
        ttk.Button(self, text="Remove", command=self.remove).grid(row=1, column=col + 1, pady=(4, 0))
        for i, (label, fn) in enumerate(extra):
            ttk.Button(self, text=label, command=lambda fn=fn: self.selected() and fn(self.selected())).grid(
                row=1, column=col + 2 + i, pady=(4, 0))
        self.refresh()

    def selected(self):
        s = self.lb.curselection()
        return self.lb.get(s[0]) if s else None

    def refresh(self):
        self.lb.delete(0, "end")
        for i in self.items():
            self.lb.insert("end", i)

    def add(self):
        self.add_fn(self.text.get().strip())
        self.text.set("")
        self.refresh()

    def remove(self):
        if self.selected():
            self.remove_fn(self.selected())
            self.refresh()


def list_editor(parent, title, key, hint):
    def add(t):
        if t and t.lower() not in [x.lower() for x in cfg[key]]:
            cfg[key].append(t)
            save()

    def remove(t):
        cfg[key].remove(t)
        save()

    f = Editor(parent, title, lambda: cfg[key], add, remove)
    ttk.Label(f, text=hint, foreground="gray").grid(row=2, column=0, columnspan=4, sticky="w")
    return f


def sound_editor(parent):
    SOUNDS = buzz.SOUNDS

    def add(_):
        for p in filedialog.askopenfilenames(title="Pick sound files", filetypes=[("WAV sounds", "*.wav")]):
            try:
                buzz.read_wav(Path(p))  # reject unreadable files now, not later
            except Exception as e:
                messagebox.showerror("Sound not usable", f"{p}\n\n{e}\n\nUse an uncompressed PCM .wav file.")
                continue
            SOUNDS.mkdir(exist_ok=True)
            shutil.copy(p, SOUNDS)

    def remove(name):
        if messagebox.askyesno("Remove sound", f"Delete {name} from the sounds folder?"):
            (SOUNDS / name).unlink()

    def play(name):
        import winsound
        winsound.PlaySound(str(SOUNDS / name), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def record():
        rec.state(["disabled"])
        rec.config(text="Play the sound now...")

        def job():
            try:
                result = buzz.record_sound(cfg)
            except Exception as e:
                result = e
            root.after(0, done, result)

        threading.Thread(target=job, daemon=True).start()

    def done(result):
        rec.state(["!disabled"])
        rec.config(text="Record...")
        root.deiconify()  # it may be in the tray or behind the Remote Desktop window
        root.lift()
        if isinstance(result, Exception):
            messagebox.showerror("Recording failed", repr(result))
            return
        if result is None:
            messagebox.showinfo("Nothing recorded", "No sound of up to 4 seconds was heard from the apps "
                                "listed under \"Apps whose audio counts\".")
            return
        x, others = result
        note = (f"\n\nAlso playing, so it is in the recording too: {', '.join(sorted(others))}.\n"
                "Cancel and record again for a clean sound." if others else "")
        name = simpledialog.askstring("Save sound", "Name for this sound:" + note, parent=root)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "").strip(" .").removesuffix(".wav")
        if not name:
            return
        path = SOUNDS / f"{name}.wav"
        if path.exists() and not messagebox.askyesno("Replace sound", f"{path.name} exists. Replace it?"):
            return
        try:
            buzz.write_wav(path, x)
        except OSError as e:
            messagebox.showerror("Could not save", str(e))
            return
        editor.refresh()
        buzz.LOG(f"saved {path.name}")

    SOUNDS.mkdir(exist_ok=True)
    editor = Editor(parent, "Sounds that buzz the band (.wav in the sounds folder)",
                    lambda: [p.name for p in sorted(SOUNDS.glob("*.wav"))], add, remove, entry=False,
                    extra=[("Play", play)])
    rec = ttk.Button(editor, text="Record...", command=record)  # not in `extra`: needs no selected row
    rec.grid(row=1, column=3, pady=(4, 0))
    return editor


def field(parent, row, label, key, cast, lo=None, hi=None, step=None):
    var = tk.StringVar(value=str(cfg[key]))

    def changed(*_):
        try:
            cfg[key] = cast(var.get())
            save()
        except ValueError:
            pass  # half-typed number; keep the last good value

    var.trace_add("write", changed)
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
    ttk.Spinbox(parent, textvariable=var, from_=lo, to=hi, increment=step, width=8).grid(row=row, column=1, sticky="e")


def check(parent, label, key):
    var = tk.BooleanVar(value=cfg[key])

    def changed(*_):
        cfg[key] = var.get()
        save()

    var.trace_add("write", changed)
    ttk.Checkbutton(parent, text=label, variable=var).pack(anchor="w")


# ---- layout ---------------------------------------------------------------
root.columnconfigure(0, weight=1)
root.rowconfigure(1, weight=1)
top = ttk.Frame(root, padding=(10, 10, 10, 0))
top.grid(row=0, column=0, sticky="ew")
nb = ttk.Notebook(root)
nb.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
tabs = {}
for name in ("Sounds", "Notifications", "Rules", "Media"):
    tabs[name] = ttk.Frame(nb, padding=6)
    nb.add(tabs[name], text=name)

bar = ttk.Frame(top)
bar.pack(fill="x", pady=(0, 8))
toggle = ttk.Button(bar, text="Start", style="Start.TButton")
toggle.pack(side="right", fill="y", padx=(8, 0))
banner = tk.Label(bar, font=("Segoe UI", 14, "bold"), fg="white", pady=8)  # filled by show_state
banner.pack(side="left", fill="both", expand=True)
band = ttk.LabelFrame(top, text="Mi Band", padding=8)
band.pack(fill="x")
band.columnconfigure((0, 1, 2, 3), weight=1)
mac = tk.StringVar(value=cfg["band_mac"])
mac.trace_add("write", lambda *_: (cfg.update(band_mac=mac.get().strip()), save()))
ttk.Entry(band, textvariable=mac, width=20).grid(row=0, column=0, columnspan=4, sticky="ew")


def try_band(pattern=None):
    if engine.running:
        engine.try_band(pattern)  # the band takes one connection: use the open one
    elif pattern:
        bg(buzz.vibe_once, cfg, pattern)
    else:
        bg(buzz.test_once, cfg, False)


find, pair, test, settings = (
    ttk.Button(band, text="Find band...", command=lambda: bg(find_dialog)),
    ttk.Button(band, text="Pair (tap band)", command=lambda: bg(buzz.test_once, cfg, True)),
    ttk.Button(band, text="Test buzz", command=try_band),
    ttk.Button(band, text="Band settings...", command=lambda: open_settings()),
)
for i, b in enumerate((find, pair, test, settings)):
    b.grid(row=1, column=i, pady=(4, 0), sticky="ew")
band_buttons = [find, pair, settings]  # these need Stop first
ttk.Label(band, text="Empty address = auto-find. Press Stop to find, pair or change settings.",
          foreground="gray").grid(row=2, column=0, columnspan=4, sticky="w")


async def find_dialog():
    buzz.LOG("scanning for 10 s...")
    rows = await buzz.scan_band()
    root.after(0, lambda: pick_device(rows))


def pick_device(rows):
    win = tk.Toplevel(root)
    win.title("Pick your band (double-click)")
    lb = tk.Listbox(win, width=50, height=12)
    lb.pack(fill="both", expand=True)
    for a, n, rssi in rows:
        lb.insert("end", f"{a}  {n}  ({rssi} dBm)")
    lb.bind("<Double-Button-1>", lambda _: (mac.set(lb.get(lb.curselection()[0]).split()[0]), win.destroy()))


def apply(cmds):
    if engine.running:
        buzz.LOG("Press Stop first - the band takes one connection at a time")
    else:
        bg(buzz.apply_settings, cfg, cmds)


# ---- settings stored on the band itself --------------------------------------
def open_settings():
    win = tk.Toplevel(root)
    win.title("Band settings")
    settings = ttk.Frame(win, padding=8)
    settings.pack()
    lang = tk.StringVar(value=next((n for n, c in buzz.LANGUAGES.items() if c == cfg["band_lang"]), "English"))
    lang.trace_add("write", lambda *_: (cfg.update(band_lang=buzz.LANGUAGES[lang.get()]), save()))
    ttk.Label(settings, text="Language").pack(anchor="w")
    ttk.Combobox(settings, textvariable=lang, values=list(buzz.LANGUAGES), state="readonly").pack(anchor="w")
    ttk.Label(settings, text="Menu items on the band (clock is always there)").pack(anchor="w", pady=(6, 0))
    menu = ttk.Frame(settings)
    menu.pack(fill="x")
    for n, name in enumerate(buzz.MENU_IDS):
        v = tk.BooleanVar(value=name in cfg["band_menu"])

        def toggled(*_, name=name, v=v):  # keep the fixed order of MENU_IDS
            cfg["band_menu"] = [m for m in buzz.MENU_IDS if (v.get() if m == name else m in cfg["band_menu"])]
            save()

        v.trace_add("write", toggled)
        ttk.Checkbutton(menu, text=name.replace("_", " "), variable=v).grid(row=n // 4, column=n % 4, sticky="w")
    ttk.Label(settings, text="Behaviour").pack(anchor="w", pady=(6, 0))
    check(settings, "24-hour clock", "band_24h")
    check(settings, "Show the date", "band_date")
    check(settings, "Screen on when I raise my wrist", "band_lift")
    check(settings, "Twist wrist to switch screens", "band_rotate")
    check(settings, "Vibrate when the step goal is reached", "band_goal")
    check(settings, "Vibrate when the band loses the laptop", "band_disconnect")
    wear = tk.StringVar(value=cfg["band_wear"])
    wear.trace_add("write", lambda *_: (cfg.update(band_wear=wear.get()), save()))
    row = ttk.Frame(settings)
    row.pack(anchor="w")
    ttk.Label(row, text="Worn on").pack(side="left")
    for w in ("left", "right"):
        ttk.Radiobutton(row, text=w, variable=wear, value=w).pack(side="left")
    row = ttk.Frame(settings)
    row.pack(anchor="w", pady=(4, 0))
    ttk.Button(row, text="Apply to band", command=lambda: apply(None)).pack(side="left", padx=(0, 4))
    ttk.Button(row, text="Sync time only", command=lambda: apply([])).pack(side="left")
    ttk.Label(settings, text="Stop the watcher first: the band takes one connection.", foreground="gray").pack(anchor="w")


sound_editor(tabs["Sounds"]).pack(fill="both", expand=True, pady=(0, 8))

trig = ttk.LabelFrame(tabs["Sounds"], text="Sound settings", padding=6)
trig.pack(fill="x")
check(trig, "Only buzz for the sounds above (off = any short sound from the RDP app)", "match_sounds")
grid = ttk.Frame(trig)
grid.pack(fill="x")
field(grid, 0, "Match score needed (0.5-1.0)", "match_score", float, 0.5, 1.0, 0.01)
field(grid, 1, "Any-sound mode: loudness (0-1)", "threshold", float, 0, 1, 0.01)
field(grid, 2, "Any-sound mode: max seconds", "max_sound_sec", float, 0.5, 30, 0.5)

list_editor(tabs["Sounds"], "Apps whose audio counts (Remote Desktop)", "rdp_processes",
            "Process names, e.g. mstsc.exe. Empty = all system audio.").pack(fill="both", expand=True, pady=(8, 0))

notif = ttk.LabelFrame(tabs["Notifications"], text="Windows notifications", padding=6)
notif.pack(fill="both", expand=True)
check(notif, "Buzz for notifications", "toasts")
check(notif, "Show the message text on the band (off = only vibrate)", "send_text")
check(notif, "...from every app (off = only the apps below)", "toast_all")
list_editor(notif, "Apps", "toast_apps", "Part of the app name, e.g. telegram.").pack(fill="both", expand=True)

list_editor(notif, "Only if the text contains one of these words (empty = any)", "toast_words",
            "e.g. urgent, invoice, your name.").pack(fill="both", expand=True, pady=(6, 0))


def entry(parent, row, label, key, ok):
    var = tk.StringVar(value=str(cfg[key]))

    def changed(*_):
        try:
            ok(var.get())
            cfg[key] = var.get()
            save()
        except ValueError:
            pass  # half-typed; keep the last good value

    var.trace_add("write", changed)
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
    ttk.Entry(parent, textvariable=var, width=8).grid(row=row, column=1, sticky="e")


rules = tabs["Rules"]
quiet = ttk.LabelFrame(rules, text="Quiet hours", padding=6)
quiet.pack(fill="x")
check(quiet, "Don't buzz during these hours", "quiet")
qg = ttk.Frame(quiet)
qg.pack(fill="x")
entry(qg, 0, "From (HH:MM)", "quiet_from", buzz.minutes)
entry(qg, 1, "To (HH:MM)", "quiet_to", buzz.minutes)
pat = list_editor(rules, "Vibration pattern per app or sound", "app_patterns",
                  "e.g. telegram=double. Vibrates instead of showing text.")
pat.pack(fill="x", pady=(8, 0))
tryit = ttk.Frame(rules)
tryit.pack(fill="x")
ttk.Label(tryit, text="Try on the band:").pack(side="left")
for name in buzz.PATTERNS:
    ttk.Button(tryit, text=name, width=7, command=lambda n=name: try_band(n)).pack(side="left", padx=2)
list_editor(rules, "Buzz when one of these programs closes", "watch_exit",
            "e.g. blender.exe, handbrake.exe: a long job is done.").pack(fill="both", expand=True, pady=8)
misc = ttk.Frame(tabs["Notifications"])
misc.pack(fill="x")
field(misc, 0, "Min seconds between buzzes", "debounce_sec", float, 0, 60, 0.5)

def media_key(vk):
    import ctypes
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)  # key down, then up
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


mediabox = ttk.LabelFrame(tabs["Media"], text="Media keys for whatever player is active on the laptop", padding=10)
mediabox.pack(fill="x")
for text, vk in [("Previous", 0xB1), ("Play / Pause", 0xB3), ("Stop", 0xB2), ("Next", 0xB0)]:
    ttk.Button(mediabox, text=text, command=lambda vk=vk: media_key(vk)).pack(side="left", padx=4)

bottom = ttk.Frame(root, padding=(10, 0, 10, 10))
bottom.grid(row=2, column=0, sticky="nsew")
log = tk.Text(bottom, height=4, state="disabled", relief="flat", background="#f5f6f8", font=("Consolas", 9))
log.pack(fill="both", expand=True)


def set_running(on):
    for b in band_buttons:
        b.state(["disabled"] if on else ["!disabled"])
    toggle.config(text="Stop" if on else "Start")


def on_toggle():
    if engine.running:
        toggle.state(["disabled"])
        toggle.config(text="Stopping...")

        def stop():
            engine.stop()
            root.after(0, lambda: (toggle.state(["!disabled"]), set_running(False)))
        threading.Thread(target=stop, daemon=True).start()
    else:
        engine.start()
        set_running(True)


toggle.config(command=on_toggle)


def pump():
    while not logq.empty():
        log.config(state="normal")
        log.insert("end", logq.get() + "\n")
        log.see("end")
        log.config(state="disabled")
    root.after(100, pump)


# ---- tray icon: closing or minimizing hides the window; the watcher keeps running ----
def tray_image(colour):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (64, 64), colour)
    ImageDraw.Draw(img).ellipse((16, 16, 48, 48), fill="white")
    return img


def make_tray():
    import pystray
    show = lambda *_: root.after(0, lambda: (root.deiconify(), root.lift()))

    def quit_(icon, *_):
        if engine.running:
            engine.stop()
        icon.stop()
        root.after(0, root.destroy)

    icon = pystray.Icon("BandBuzz", tray_image("#6e7781"), "BandBuzz", pystray.Menu(
        pystray.MenuItem("Show", show, default=True), pystray.MenuItem("Quit", quit_)))
    icon.run_detached()
    return icon


def band_state():
    """(text, colour) for the bar at the top and the tray icon."""
    if not engine.running:
        return "Not watching - press Start", "#6e7781"
    b = engine.band
    if b and b.connected:
        battery = "" if b.battery is None else f"  -  battery {b.battery}%"
        return "Band connected" + battery, "#1a7f37"
    why = "Bluetooth hears nothing" if b and b.deaf else "trying again..."
    return f"Band NOT connected - {why}", "#c62828"


def show_state():
    global shown
    state = band_state()
    if state != shown:
        shown = state
        banner.config(text=state[0], bg=state[1])
        if tray:
            tray.icon, tray.title = tray_image(state[1]), f"BandBuzz: {state[0]}"
    root.after(500, show_state)


def already_running():
    """A watching BandBuzz holds the alert port; a second one would fight it for the band."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("127.0.0.1", buzz.PORT))
            return False
        except OSError:
            return True


tray = shown = None
try:
    tray = make_tray()
    root.protocol("WM_DELETE_WINDOW", root.withdraw)
    root.bind("<Unmap>", lambda e: root.after(0, root.withdraw) if e.widget is root and root.state() == "iconic" else None)
except Exception as e:  # no tray available: behave like a normal window
    buzz.LOG(f"tray icon unavailable: {e!r}")

pump()
if already_running():
    buzz.LOG("BandBuzz is already watching: look for its icon next to the clock")
elif cfg["band_mac"]:  # a band was chosen: start watching right away
    on_toggle()
show_state()
root.update_idletasks()  # now the wanted size is known
fit = min(root.winfo_reqheight(), root.winfo_screenheight() - 80)  # title bar and taskbar
root.geometry(f"{root.winfo_reqwidth()}x{fit}+40+0")  # the log must stay on screen
root.mainloop()
