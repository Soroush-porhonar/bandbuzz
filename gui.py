"""BandBuzz window: edit sounds, apps and settings, start/stop the watcher. Run: python gui.py"""
import asyncio
import ctypes
import gc
import queue
import re
import shutil
import socket
import tempfile
import threading
import time
import tkinter as tk
from functools import lru_cache
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

import buzz

cfg = buzz.load_config()
engine = buzz.Engine(cfg)
logq = queue.Queue()
buzz.LOG = logq.put

# ---- colours ----------------------------------------------------------------
BG, SIDE, CARD, ROW, LINE = "#0a0f1f", "#0f172b", "#141d36", "#1d2847", "#2c3a61"
TEXT, DIM = "#e8edf7", "#97a6c4"
# one accent per page; green, red and grey are kept for the state of the band
HOME, SOUND, NOTIFY, RULES, BAND = "#d97706", "#9333ea", "#2563eb", "#c026d3", "#0891b2"
UP, DOWN, OFF = "#15803d", "#c62828", "#475569"
STOP_FIRST = "Press Stop first: the band takes one connection at a time."


def shade(colour, f=0.82):
    return "#" + "".join(f"{int(int(colour[i:i + 2], 16) * f):02x}" for i in (1, 3, 5))


def logo(colour, px=256):
    """A band with vibration arcs: the window, taskbar, sidebar and tray icon."""
    img = Image.new("RGBA", (256, 256))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, 248, 248), 56, fill=colour)
    d.rounded_rectangle((96, 40, 160, 216), 32, fill="white")
    d.ellipse((112, 112, 144, 144), fill=colour)
    d.arc((44, 72, 116, 184), 120, 240, fill="white", width=16)
    d.arc((140, 72, 212, 184), -60, 60, fill="white", width=16)
    return img.resize((px, px), Image.LANCZOS)


ctk.set_appearance_mode("dark")
try:  # so the taskbar shows our icon, not Python's
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BandBuzz")
except Exception:
    pass
# Before Tk starts: CustomTkinter does this after, and Tk then keeps a half-size screen at 200%.
ctypes.windll.shcore.SetProcessDpiAwareness(2)
root = ctk.CTk(fg_color=BG)
root.title("BandBuzz")
ICO = str(Path(tempfile.gettempdir()) / "bandbuzz.ico")
logo(BAND).save(ICO)
root.iconbitmap(ICO)


def save():
    buzz.save_config(cfg)


def bg(coro_fn, *args, done=None):
    """Run an async job (scan/pair/test) off the GUI thread; errors go to the log."""
    def job():
        result = None
        try:
            result = asyncio.run(coro_fn(*args))
        except Exception as e:
            buzz.LOG(f"error: {e!r}")
        if done:
            root.after(0, done, result)
    threading.Thread(target=job, daemon=True).start()


# ---- building blocks ----------------------------------------------------------
@lru_cache(maxsize=None)
def glyph(char, colour="white", size=16):
    """One symbol of the Windows icon font as a sharp image."""
    px = size * 4
    img = Image.new("RGBA", (px, px))
    ImageDraw.Draw(img).text((px / 2, px / 2), char, font=ImageFont.truetype("segmdl2.ttf", px),
                             fill=colour, anchor="mm")
    return ctk.CTkImage(img, size=(size, size))


def font(size=13, bold=False):
    return ctk.CTkFont("Segoe UI", size, "bold" if bold else "normal")


def label(parent, text="", size=13, bold=False, colour=TEXT, **kw):
    return ctk.CTkLabel(parent, text=text, font=font(size, bold), text_color=colour, **kw)


def frame(parent, **kw):
    return ctk.CTkFrame(parent, fg_color="transparent", **kw)


def button(parent, text, command, colour=LINE, icon=None, width=100, height=34):
    b = ctk.CTkButton(parent, text=text, command=command, fg_color=colour, hover_color=shade(colour),
                      text_color="white", font=font(13, True), corner_radius=10, width=width, height=height,
                      image=glyph(icon, size=14) if icon else None)
    b.colour = colour
    return b


def icon_button(parent, icon, command, colour=LINE):
    return ctk.CTkButton(parent, text="", image=glyph(icon, size=13), command=command, fg_color=colour,
                         hover_color=shade(colour), corner_radius=8, width=32, height=30)


def card(parent, title, icon, accent, hint=""):
    """A rounded box with a coloured icon and a title. Returns (body, head)."""
    box = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16)
    box.pack(fill="x", padx=(0, 6), pady=(0, 12))
    head = frame(box)
    head.pack(fill="x", padx=16, pady=(14, 8))
    ctk.CTkLabel(head, text="", image=glyph(icon), fg_color=accent, corner_radius=9, width=34,
                 height=34).pack(side="left", padx=(0, 10))
    names = frame(head)
    names.pack(side="left")
    label(names, title, 15, True, height=18, anchor="w").pack(fill="x")
    if hint:
        label(names, hint, 12, colour=DIM, height=16, anchor="w").pack(fill="x")
    body = frame(box)
    body.pack(fill="x", padx=16, pady=(0, 14))
    return body, head


def switch(parent, text, key, accent):
    var = tk.BooleanVar(value=cfg[key])
    ctk.CTkSwitch(parent, text=text, variable=var, onvalue=True, offvalue=False, font=font(),
                  text_color=TEXT, progress_color=accent).pack(anchor="w", pady=4)
    var.trace_add("write", lambda *_: (cfg.update({key: var.get()}), save()))


def slider(parent, text, key, lo, hi, step, accent, shown_as="{:.2f}"):
    row = frame(parent)
    row.pack(fill="x", pady=3)
    row.columnconfigure(0, weight=1)
    label(row, text, anchor="w").grid(row=0, column=0, sticky="w")
    value = label(row, shown_as.format(cfg[key]), bold=True, width=56, anchor="e")
    value.grid(row=0, column=2)

    def moved(v):
        cfg[key] = round(round(v / step) * step, 2)
        value.configure(text=shown_as.format(cfg[key]))

    s = ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=round((hi - lo) / step), command=moved, width=260,
                      scroll_step=0, progress_color=accent, button_color=accent, button_hover_color=shade(accent))
    s.set(cfg[key])
    s.grid(row=0, column=1, padx=12)
    s.bind("<ButtonRelease-1>", lambda _: save())  # once per drag: the file also holds the auth key


class Rows(ctk.CTkFrame):
    """Strings as rows with a remove button, and optionally a line to add one. `items()` -> list of str."""

    def __init__(self, parent, items, remove, empty, add=None, accent=LINE, placeholder="", choices=None,
                 actions=(), draw=None):
        super().__init__(parent, fg_color="transparent")
        self.items, self.remove_fn, self.empty, self.add_fn = items, remove, empty, add
        self.actions, self.draw = actions, draw
        self.rows = frame(self)
        self.rows.pack(fill="x")
        if add:
            line = frame(self)
            line.pack(fill="x", pady=(6, 0))
            self.entry = ctk.CTkEntry(line, placeholder_text=placeholder, fg_color=ROW, border_color=LINE,
                                      height=34, font=font())
            self.entry.pack(side="left", fill="x", expand=True)
            self.entry.bind("<Return>", lambda _: self.add())
            self.choice = None
            if choices:
                self.choice = ctk.CTkOptionMenu(line, values=choices, width=110, height=34, fg_color=ROW,
                                                button_color=LINE, button_hover_color=shade(accent), font=font())
                self.choice.pack(side="left", padx=(8, 0))
            button(line, "Add", self.add, accent, "\uE710", width=84).pack(side="left", padx=(8, 0))
        self.refresh()

    def refresh(self):
        for child in self.rows.winfo_children():
            child.destroy()
        items = list(self.items())
        if not items:
            label(self.rows, self.empty, 12, colour=DIM, anchor="w").pack(fill="x")
        for item in items:
            row = ctk.CTkFrame(self.rows, fg_color=ROW, corner_radius=10)
            row.pack(fill="x", pady=2)
            icon_button(row, "\uE711", lambda i=item: self.remove(i)).pack(side="right", padx=(0, 6), pady=5)
            for icon, fn, colour in self.actions:
                icon_button(row, icon, lambda i=item, fn=fn: fn(i), colour).pack(side="right", padx=(0, 6))
            if self.draw:
                self.draw(row, item)
            else:
                label(row, item, anchor="w").pack(side="left", padx=12)

    def add(self):
        text = self.entry.get().strip()
        self.add_fn(text, self.choice.get()) if self.choice else self.add_fn(text)
        self.entry.delete(0, "end")
        self.refresh()

    def remove(self, item):
        self.remove_fn(item)
        self.refresh()


def add_item(key, text):
    if text and text.lower() not in [x.lower() for x in cfg[key]]:
        cfg[key].append(text)
        save()


def remove_item(key, item):
    cfg[key].remove(item)
    save()


def word_list(parent, key, accent, placeholder, empty):
    rows = Rows(parent, lambda: cfg[key], lambda i: remove_item(key, i), empty,
                add=lambda t: add_item(key, t), accent=accent, placeholder=placeholder)
    rows.pack(fill="x")
    return rows


# ---- the frame of the window: sidebar, status card, pages -----------------------
root.columnconfigure(1, weight=1)
root.rowconfigure(0, weight=1)
side = ctk.CTkFrame(root, fg_color=SIDE, corner_radius=0, width=200)
side.grid(row=0, column=0, sticky="nsew")
side.pack_propagate(False)
main = frame(root)
main.grid(row=0, column=1, sticky="nsew", padx=(16, 8), pady=(14, 8))
main.columnconfigure(0, weight=1)
main.rowconfigure(1, weight=1)

brand = frame(side)
brand.pack(fill="x", padx=14, pady=(18, 20))
ctk.CTkLabel(brand, text="", image=ctk.CTkImage(logo(BAND), size=(40, 40))).pack(side="left", padx=(0, 10))
names = frame(brand)
names.pack(side="left")
label(names, "BandBuzz", 17, True, height=20, anchor="w").pack(fill="x")
label(names, "for Mi Band 3", 11, colour=DIM, height=14, anchor="w").pack(fill="x")
tray_hint = label(side, "", 11, colour=DIM, wraplength=170, justify="left")
tray_hint.pack(side="bottom", padx=14, pady=14, anchor="w")

PAGES = [("Home", "\uE80F", HOME), ("Sounds", "\uE767", SOUND), ("Notifications", "\uEA8F", NOTIFY),
         ("Rules", "\uE9D5", RULES), ("Band", "\uE702", BAND)]
nav, pages = {}, {}
for name, icon, accent in PAGES:
    nav[name] = ctk.CTkButton(side, text="  " + name, image=glyph(icon), anchor="w", height=42, corner_radius=10,
                              fg_color="transparent", hover_color=ROW, text_color=TEXT, font=font(14, True),
                              command=lambda n=name: show(n))
    nav[name].pack(fill="x", padx=12, pady=3)
    pages[name] = ctk.CTkScrollableFrame(main, fg_color="transparent", scrollbar_button_color=LINE)
    pages[name].grid(row=1, column=0, sticky="nsew")

header = ctk.CTkFrame(main, fg_color=OFF, corner_radius=18)
header.grid(row=0, column=0, sticky="ew", pady=(0, 14), padx=(0, 8))
header.columnconfigure(1, weight=1)
ctk.CTkLabel(header, text="", image=glyph("\uE702", size=30)).grid(row=0, column=0, rowspan=2, padx=(20, 14))
status = label(header, "", 20, True, "white", anchor="w", height=26)
status.grid(row=0, column=1, sticky="sw", pady=(16, 0))
detail = label(header, "", 13, colour="white", anchor="w", height=18)
detail.grid(row=1, column=1, sticky="nw", pady=(0, 16))


def try_band(pattern=None):
    if engine.running:
        engine.try_band(pattern)  # the band takes one connection: use the open one
    elif pattern:
        bg(buzz.vibe_once, cfg, pattern)
    else:
        bg(buzz.test_once, cfg, False)


test = ctk.CTkButton(header, text="Test buzz", image=glyph("\uE877"), command=try_band, fg_color="transparent",
                     border_width=2, border_color="white", text_color="white", font=font(14, True),
                     corner_radius=12, width=120, height=42)
test.grid(row=0, column=2, rowspan=2, padx=(8, 10))
toggle = ctk.CTkButton(header, text="Start", fg_color="white", hover_color="#dbe4f3", text_color=OFF,
                       font=font(15, True), corner_radius=12, width=120, height=42)
toggle.grid(row=0, column=3, rowspan=2, padx=(0, 16))

strip = label(main, "", 12, colour=DIM, anchor="w", height=20)
strip.grid(row=2, column=0, sticky="ew", pady=(4, 0))


def show(name):
    refresh_home()
    sound_rows.refresh()  # files may have been copied into the folder by hand
    for n, _, accent in PAGES:
        nav[n].configure(fg_color=accent if n == name else "transparent",
                         hover_color=shade(accent) if n == name else ROW)
        pages[n].grid() if n == name else pages[n].grid_remove()
    strip.grid_remove() if name == "Home" else strip.grid()  # Home has the whole list


# ---- Home ------------------------------------------------------------------------
tiles = frame(pages["Home"])
tiles.pack(fill="x", padx=(0, 6), pady=(0, 12))
tile = {}
for col, (name, icon, accent) in enumerate(PAGES[1:4]):
    tiles.columnconfigure(col, weight=1, uniform="tile")
    tile[name] = ctk.CTkButton(tiles, text=name, image=glyph(icon, size=28), compound="left", anchor="w",
                               fg_color=accent, hover_color=shade(accent), text_color="white",
                               font=font(14, True), corner_radius=16, height=84, command=lambda n=name: show(n))
    tile[name].grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0 if col == 2 else 6))
    tile[name]._text_label.configure(justify="left")  # no public option; customtkinter is pinned


def refresh_home():
    sounds = len(list(buzz.SOUNDS.glob("*.wav")))
    apps = "off" if not cfg["toasts"] else "every app" if cfg["toast_all"] else f"{len(cfg['toast_apps'])} apps"
    quiet_now = "quiet hours on" if cfg["quiet"] else "quiet hours off"
    tile["Sounds"].configure(text=f"  Sounds\n  {sounds} saved")
    tile["Notifications"].configure(text=f"  Notifications\n  {apps}")
    tile["Rules"].configure(text=f"  Rules\n  {quiet_now}")


def media_key(vk):
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)  # key down, then up
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


body, _ = card(pages["Home"], "Media keys", "\uE8D6", HOME, "For whatever player is active on the laptop")
for col, (text, vk, icon) in enumerate([("Previous", 0xB1, "\uE892"), ("Play / Pause", 0xB3, "\uE768"),
                                        ("Stop", 0xB2, "\uE71A"), ("Next", 0xB0, "\uE893")]):
    body.columnconfigure(col, weight=1, uniform="media")
    button(body, text, lambda vk=vk: media_key(vk), LINE, icon).grid(row=0, column=col, sticky="ew", padx=3)

body, _ = card(pages["Home"], "Recent activity", "\uE823", HOME)
log = ctk.CTkTextbox(body, height=210, fg_color=ROW, corner_radius=10, font=ctk.CTkFont("Consolas", 12),
                     wrap="word", state="disabled")
log.pack(fill="x")
for tag, colour in (("time", DIM), ("buzz", "#5eead4"), ("error", "#fda4af"), ("info", TEXT)):
    log.tag_config(tag, foreground=colour)

# ---- Sounds ----------------------------------------------------------------------
SOUNDS = buzz.SOUNDS
SOUNDS.mkdir(exist_ok=True)


def add_sounds():
    for p in filedialog.askopenfilenames(title="Pick sound files", filetypes=[("WAV sounds", "*.wav")]):
        try:
            buzz.read_wav(Path(p))  # reject unreadable files now, not later
        except Exception as e:
            messagebox.showerror("Sound not usable", f"{p}\n\n{e}\n\nUse an uncompressed PCM .wav file.")
            continue
        SOUNDS.mkdir(exist_ok=True)
        shutil.copy(p, SOUNDS)
    sound_rows.refresh()


def remove_sound(name):
    if messagebox.askyesno("Remove sound", f"Delete {name} from the sounds folder?"):
        (SOUNDS / name).unlink()


def play_sound(name):
    import winsound
    winsound.PlaySound(str(SOUNDS / name), winsound.SND_FILENAME | winsound.SND_ASYNC)


def record():
    record_button.configure(state="disabled", text="Play the sound now...")

    def job():
        try:
            result = buzz.record_sound(cfg)
        except Exception as e:
            result = e
        root.after(0, recorded, result)

    threading.Thread(target=job, daemon=True).start()


def ask_name(note):
    dialog = ctk.CTkInputDialog(title="Save sound", text="Name for this sound:" + note, fg_color=CARD,
                                button_fg_color=SOUND, button_hover_color=shade(SOUND),
                                entry_fg_color=ROW, entry_border_color=LINE)
    dialog.iconbitmap(ICO)
    return dialog.get_input()


def recorded(result):
    record_button.configure(state="normal", text="Record")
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
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", ask_name(note) or "").strip(" .").removesuffix(".wav")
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
    sound_rows.refresh()
    buzz.LOG(f"saved {path.name}")


body, head = card(pages["Sounds"], "Your sounds", "\uE767", SOUND, "The band buzzes when it hears one of these")
record_button = button(head, "Record", record, SOUND, "\uE720")
record_button.pack(side="right")
button(head, "Add file", add_sounds, LINE, "\uE8E5").pack(side="right", padx=8)
sound_rows = Rows(body, lambda: [p.name for p in sorted(SOUNDS.glob("*.wav"))], remove_sound,
                  "No sounds yet. Press Record and play the ding you care about.",
                  actions=[("\uE768", play_sound, SOUND)])
sound_rows.pack(fill="x")

body, _ = card(pages["Sounds"], "Matching", "\uE9E9", SOUND, "How close a sound must be")
switch(body, "Only buzz for the sounds above (off = any short sound from the RDP app)", "match_sounds", SOUND)
slider(body, "Match score needed", "match_score", 0.5, 1.0, 0.01, SOUND)
slider(body, "Any-sound mode: loudness", "threshold", 0, 1, 0.01, SOUND)
slider(body, "Any-sound mode: longest sound", "max_sound_sec", 0.5, 30, 0.5, SOUND, "{:.1f} s")

body, _ = card(pages["Sounds"], "Apps whose audio counts", "\uE7F4", SOUND,
               "Process names, e.g. mstsc.exe (Remote Desktop). Empty = all system audio.")
word_list(body, "rdp_processes", SOUND, "program.exe", "All system audio counts.")

# ---- Notifications ---------------------------------------------------------------
body, _ = card(pages["Notifications"], "Windows notifications", "\uEA8F", NOTIFY)
switch(body, "Buzz for notifications", "toasts", NOTIFY)
switch(body, "Show the message text on the band (off = only vibrate)", "send_text", NOTIFY)
switch(body, "...from every app (off = only the apps below)", "toast_all", NOTIFY)
slider(body, "Min seconds between buzzes", "debounce_sec", 0, 60, 0.5, NOTIFY, "{:.1f} s")

body, _ = card(pages["Notifications"], "Apps", "\uE71D", NOTIFY, "Part of the app name, e.g. telegram.")
word_list(body, "toast_apps", NOTIFY, "app name", "No apps listed.")

body, _ = card(pages["Notifications"], "Only if the text contains one of these words", "\uE71C", NOTIFY,
               "e.g. urgent, invoice, your name. Empty = any message.")
word_list(body, "toast_words", NOTIFY, "word", "Any message counts.")


# ---- Rules -----------------------------------------------------------------------
def time_box(parent, text, key):
    var = tk.StringVar(value=str(cfg[key]))
    label(parent, text).pack(side="left", padx=(0, 8))
    box = ctk.CTkEntry(parent, textvariable=var, width=80, height=34, justify="center", fg_color=ROW,
                       border_color=LINE, font=font(14, True))
    box.pack(side="left", padx=(0, 20))

    def changed(*_):
        try:
            buzz.minutes(var.get())
        except ValueError:
            box.configure(border_color=DOWN)  # half-typed; keep the last good value
            return
        box.configure(border_color=LINE)
        cfg[key] = var.get()
        save()

    var.trace_add("write", changed)


body, _ = card(pages["Rules"], "Quiet hours", "\uE708", RULES, "No buzzing in this time (HH:MM)")
switch(body, "Don't buzz during these hours", "quiet", RULES)
times = frame(body)
times.pack(anchor="w", pady=(4, 0))
time_box(times, "From", "quiet_from")
time_box(times, "To", "quiet_to")


def draw_pattern(row, rule):
    text, _, name = rule.partition("=")
    valid = text.strip() and name.strip().lower() in buzz.PATTERNS
    label(row, text if valid else rule + "   (not used: unknown pattern)", anchor="w").pack(side="left", padx=12)
    if valid:
        label(row, name.strip().lower(), 12, True, "white", fg_color=RULES, corner_radius=8,
              width=64).pack(side="right", padx=8)


def add_pattern(text, chosen):
    word, _, typed = text.partition("=")  # "telegram=double" typed by hand still works
    if word.strip():
        name = typed.strip().lower() if typed.strip().lower() in buzz.PATTERNS else chosen
        add_item("app_patterns", f"{word.strip()}={name}")


body, _ = card(pages["Rules"], "Vibration pattern per app or sound", "\uE877", RULES,
               "The band vibrates this way instead of showing text. The first match wins.")
Rows(body, lambda: cfg["app_patterns"], lambda i: remove_item("app_patterns", i), "No patterns yet.",
     add=add_pattern, accent=RULES, placeholder="app or sound name", choices=list(buzz.PATTERNS),
     draw=draw_pattern).pack(fill="x")
tryit = frame(body)
tryit.pack(fill="x", pady=(10, 0))
label(tryit, "Try on the band:", 12, colour=DIM).pack(side="left", padx=(0, 8))
for name in buzz.PATTERNS:
    button(tryit, name, lambda n=name: try_band(n), LINE, width=68, height=30).pack(side="left", padx=3)

body, _ = card(pages["Rules"], "Buzz when one of these programs closes", "\uE737", RULES,
               "e.g. blender.exe, handbrake.exe: a long job is done.")
word_list(body, "watch_exit", RULES, "program.exe", "No programs watched.")

# ---- Band ------------------------------------------------------------------------
body, _ = card(pages["Band"], "Your band", "\uE702", BAND, "Empty address = find it automatically")
line = frame(body)
line.pack(fill="x")
mac = tk.StringVar(value=cfg["band_mac"])
mac.trace_add("write", lambda *_: (cfg.update(band_mac=mac.get().strip()), save()))
ctk.CTkEntry(line, textvariable=mac, height=34, fg_color=ROW, border_color=LINE, font=font()).pack(
    side="left", fill="x", expand=True)


def find():
    find_button.configure(state="disabled", text="Searching...")
    buzz.LOG("scanning for 10 s...")
    bg(buzz.scan_band, done=found_bands)


def found_bands(rows):
    find_button.configure(state="disabled" if engine.running else "normal", text="Find band")
    for child in results.winfo_children():
        child.destroy()
    results.pack(fill="x", pady=(8, 0), after=line)

    def use(address):
        mac.set(address)
        results.pack_forget()

    if not rows:
        label(results, "Nothing found. Is the band near and charged?", 12, colour=DIM, anchor="w").pack(fill="x")
    for address, name, rssi in (rows or [])[:8]:  # strongest signal first
        row = ctk.CTkFrame(results, fg_color=ROW, corner_radius=10)
        row.pack(fill="x", pady=2)
        button(row, "Use", lambda a=address: use(a), BAND, width=60, height=28).pack(side="right", padx=6, pady=5)
        label(row, f"{name}   {address}   ({rssi} dBm)", anchor="w").pack(side="left", padx=12)


find_button = button(line, "Find band", find, BAND, "\uE721", width=120)
find_button.pack(side="left", padx=(8, 0))
pair_button = button(line, "Pair (tap band)", lambda: bg(buzz.test_once, cfg, True), LINE, "\uE71B", width=140)
pair_button.pack(side="left", padx=(8, 0))
results = frame(body)
reason = label(body, "", 12, colour="#fcd34d", anchor="w", height=18)
reason.pack(fill="x", pady=(8, 0))


def apply(cmds):
    if engine.running:
        buzz.LOG("Press Stop first - the band takes one connection at a time")
    else:
        bg(buzz.apply_settings, cfg, cmds)


body, _ = card(pages["Band"], "Settings saved on the band", "\uE713", BAND,
               "Changes reach the band when you press Apply")
line2 = frame(body)
line2.pack(fill="x", pady=(0, 6))
label(line2, "Language").pack(side="left", padx=(0, 10))
lang = tk.StringVar(value=next((n for n, c in buzz.LANGUAGES.items() if c == cfg["band_lang"]), "English"))
ctk.CTkOptionMenu(line2, values=list(buzz.LANGUAGES), variable=lang, width=200, fg_color=ROW, button_color=LINE,
                  button_hover_color=shade(BAND), font=font()).pack(side="left")
lang.trace_add("write", lambda *_: (cfg.update(band_lang=buzz.LANGUAGES[lang.get()]), save()))
label(line2, "Worn on").pack(side="left", padx=(24, 10))
wear = tk.StringVar(value=cfg["band_wear"])
ctk.CTkSegmentedButton(line2, values=["left", "right"], variable=wear, selected_color=BAND,
                       selected_hover_color=shade(BAND), fg_color=ROW, unselected_color=ROW, font=font()).pack(
    side="left")
wear.trace_add("write", lambda *_: (cfg.update(band_wear=wear.get()), save()))

label(body, "Menu items on the band (the clock is always there)", 12, colour=DIM, anchor="w").pack(fill="x")
menu = frame(body)
menu.pack(fill="x", pady=(2, 6))
for n, name in enumerate(buzz.MENU_IDS):
    menu.columnconfigure(n % 4, weight=1, uniform="menu")
    on = tk.BooleanVar(value=name in cfg["band_menu"])

    def toggled(*_, name=name, on=on):  # keep the fixed order of MENU_IDS
        cfg["band_menu"] = [m for m in buzz.MENU_IDS if (on.get() if m == name else m in cfg["band_menu"])]
        save()

    ctk.CTkCheckBox(menu, text=name.replace("_", " "), variable=on, onvalue=True, offvalue=False, font=font(),
                    fg_color=BAND, hover_color=shade(BAND), border_color=LINE, checkbox_width=20,
                    checkbox_height=20).grid(row=n // 4, column=n % 4, sticky="w", pady=3)
    on.trace_add("write", toggled)

switch(body, "24-hour clock", "band_24h", BAND)
switch(body, "Show the date", "band_date", BAND)
switch(body, "Screen on when I raise my wrist", "band_lift", BAND)
switch(body, "Twist wrist to switch screens", "band_rotate", BAND)
switch(body, "Vibrate when the step goal is reached", "band_goal", BAND)
switch(body, "Vibrate when the band loses the laptop", "band_disconnect", BAND)
line3 = frame(body)
line3.pack(fill="x", pady=(10, 0))
apply_button = button(line3, "Apply to band", lambda: apply(None), BAND, "\uE73E", width=150)
apply_button.pack(side="left")
sync_button = button(line3, "Sync time only", lambda: apply([]), LINE, "\uE823", width=150)
sync_button.pack(side="left", padx=8)
reason2 = label(body, "", 12, colour="#fcd34d", anchor="w", height=18)
reason2.pack(fill="x", pady=(6, 0))

band_buttons = [find_button, pair_button, apply_button, sync_button]  # these need Stop first


# ---- running -----------------------------------------------------------------------
def set_running(on):
    for b in band_buttons:
        b.configure(state="disabled" if on else "normal", fg_color=LINE if on else b.colour)
    for r in (reason, reason2):
        r.configure(text=STOP_FIRST if on else "")
    toggle.configure(text="Stop" if on else "Start")


def on_toggle():
    if engine.running:
        toggle.configure(state="disabled", text="Stopping...")

        def stop():
            engine.stop()
            root.after(0, lambda: (toggle.configure(state="normal"), set_running(False)))
        threading.Thread(target=stop, daemon=True).start()
    else:
        engine.start()
        set_running(True)


toggle.configure(command=on_toggle)


def pump():
    while not logq.empty():
        text, now = str(logq.get()).replace("\n", " "), time.strftime("%H:%M")
        tag = "error" if text.startswith("error") else "buzz" if text.startswith("buzz") else "info"
        log.configure(state="normal")
        log.insert("end", now + "  ", "time")
        log.insert("end", text + "\n", tag)
        log.see("end")
        log.configure(state="disabled")
        strip.configure(text=f"{now}   {text[:100]}")
    root.after(100, pump)


# ---- tray icon: closing or minimizing hides the window; the watcher keeps running ----
def make_tray():
    import pystray
    show_window = lambda *_: root.after(0, lambda: (root.deiconify(), root.lift()))

    def quit_(icon, *_):
        if engine.running:
            engine.stop()
        icon.stop()
        root.after(0, root.destroy)

    icon = pystray.Icon("BandBuzz", logo(OFF, 64), "BandBuzz", pystray.Menu(
        pystray.MenuItem("Show", show_window, default=True), pystray.MenuItem("Quit", quit_)))
    icon.run_detached()
    return icon


def band_state():
    """(title, detail, colour) for the card at the top and the tray icon."""
    if not engine.running:
        return "Not watching", "Press Start", OFF
    b = engine.band
    if b and b.connected:
        battery = "" if b.battery is None else f"Battery {b.battery}%  -  "
        return "Band connected", battery + "watching for alerts", UP
    why = "Bluetooth hears nothing" if b and b.deaf else "Trying again..."
    return "Band NOT connected", why, DOWN


def show_state():
    global shown
    state = band_state()
    if state != shown:
        shown = state
        title, why, colour = state
        header.configure(fg_color=colour)
        status.configure(text=title)
        detail.configure(text=why)
        test.configure(hover_color=shade(colour))
        toggle.configure(text_color=colour)
        if tray:
            tray.icon, tray.title = logo(colour, 64), f"BandBuzz: {title} - {why}"
    root.after(500, show_state)


def already_running():
    """A watching BandBuzz holds the alert port; a second one would fight it for the band."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("127.0.0.1", buzz.PORT))
            return False
        except OSError:
            return True


def fit_window():
    """Sizes are in screen-scaled units, so the same window at 100% and 200%."""
    k = ctk.ScalingTracker.get_window_scaling(root)
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    w = min(1040, int(screen_w / k) - 40)
    h = min(690, int(screen_h / k) - 100)  # title bar and taskbar
    root.minsize(min(940, w), min(560, h))
    root.geometry(f"{w}x{h}+{max((screen_w - int(w * k)) // 2, 0)}+{int(8 * k)}")


tray = shown = None
show("Home")


def collect():
    gc.collect()
    root.after(5000, collect)


def main():
    global tray
    # Only this thread may free Tk objects. Left alone, Python's cycle collector runs on whichever thread is busy,
    # and freeing a removed row's font on a thread that is just starting hangs that thread and the window.
    gc.disable()
    collect()
    try:
        tray = make_tray()
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        root.bind("<Unmap>", lambda e: root.after(0, root.withdraw)
                  if e.widget is root and root.state() == "iconic" else None)
        tray_hint.configure(text="Closing the window keeps BandBuzz running next to the clock.")
    except Exception as e:  # no tray available: behave like a normal window
        buzz.LOG(f"tray icon unavailable: {e!r}")

    pump()
    if already_running():
        buzz.LOG("BandBuzz is already watching: look for its icon next to the clock")
    elif cfg["band_mac"]:  # a band was chosen: start watching right away
        on_toggle()
    show_state()
    fit_window()
    root.mainloop()


if __name__ == "__main__":
    main()
