"""The window against a fake band and fake settings. Run: python -B test_gui.py (it shows the window for a moment)."""
import copy
import faulthandler
import gc
import tempfile
import threading
import time
import tkinter
import traceback
import weakref
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pystray

import buzz

# everything real is replaced before the window is imported: settings, sounds, alert port, log, band, tray
START = dict(copy.deepcopy(buzz.DEFAULTS), band_mac="AA:BB:CC:DD:EE:FF", auth_key="11" * 16,
             rdp_processes=["mstsc.exe"], match_sounds=False, match_score=0.723, threshold=0.004, max_sound_sec=45.0,
             send_text=False, toast_all=False, toast_apps=["telegram"], debounce_sec=7.25, toast_words=["urgent"],
             quiet=True, quiet_from="22:15", quiet_to="07:30", app_patterns=["slack=double", "old=nonsense"],
             watch_exit=["blender.exe"], band_lang="es_ES", band_menu=["weather", "status"], band_24h=False,
             band_date=True, band_lift=False, band_rotate=True, band_goal=True, band_disconnect=True,
             band_wear="right")
saves, asked = [], []
buzz.load_config = lambda: copy.deepcopy(START)
buzz.save_config = lambda cfg: saves.append(1)
buzz.SOUNDS, buzz.PORT, buzz._bandlog.disabled = Path(tempfile.mkdtemp()), 8799, True


async def scan_band():
    return [("11:22:33:44:55:66", "Mi Band 3", -50)]


async def test_once(cfg, pair):
    asked.append(("test", pair))


async def apply_settings(cfg, cmds):
    asked.append(("apply", cmds))


buzz.scan_band, buzz.test_once, buzz.apply_settings = scan_band, test_once, apply_settings


class FakeIcon:
    def __init__(self, name, icon, title, menu):
        self.icon, self.title, self.menu, self.stopped = icon, title, menu, False

    def run_detached(self):
        pass

    def stop(self):
        self.stopped = True


pystray.Icon = FakeIcon


class FakeEngine:
    running, band = False, None

    def __init__(self):
        self.tried, self.release = [], threading.Event()

    def start(self):
        self.running = True

    def stop(self):
        self.release.wait(5)  # held, so "Stopping..." can be looked at
        self.running = False

    def try_band(self, pattern=None):
        self.tried.append(pattern)


import customtkinter as ctk  # noqa: E402

import gui  # noqa: E402

root, cfg = gui.root, gui.cfg
engine = gui.engine = FakeEngine()


def wait(cond, sec=5):
    end = time.time() + sec
    while not cond():
        assert time.time() < end, f"timed out, the window is {root.state()}"
        root.update()
        time.sleep(0.01)


def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)


def every(kind):
    return [w for w in walk(root) if isinstance(w, kind)]


def changed_by(action):
    """The settings an action changed."""
    before = copy.deepcopy(cfg)
    action()
    return {k for k in cfg if cfg[k] != before[k]}


def type_in(box, text):
    box.delete(0, "end")
    box.insert(0, text)


def entry_for(value):
    return next(e for e in every(ctk.CTkEntry)
                if e.cget("textvariable") is not None and e.cget("textvariable").get() == value)


def rows_for(key):
    return next(r for r in every(gui.Rows) if r.items() is cfg[key])


def check_controls():
    edited = set()
    for switch in every(ctk.CTkSwitch):
        keys = changed_by(switch.toggle)
        assert len(keys) == 1, keys
        key = keys.pop()
        assert cfg[key] is (not START[key]), key  # it also showed the saved value
        edited.add(key)

    for slider in every(ctk.CTkSlider):
        seen = []
        for x in (-50, 5000):  # click far left, then far right of the bar
            before = len(saves)
            keys = changed_by(lambda: slider._canvas.event_generate("<Button-1>", x=x, y=5))
            assert len(keys) == 1 and len(saves) == before, keys  # nothing is written while dragging
            slider._canvas.event_generate("<ButtonRelease-1>", x=x, y=5)
            assert len(saves) == before + 1
            seen.append(cfg[min(keys)])
        assert all(type(v) is float for v in seen) and seen[0] < seen[1], (keys, seen)
        edited |= keys

    for box in every(ctk.CTkCheckBox):
        keys = changed_by(box.toggle)
        assert keys == {"band_menu"}
        assert cfg["band_menu"] == [m for m in buzz.MENU_IDS if m in cfg["band_menu"]]  # fixed order
        edited |= keys

    language = next(m for m in every(ctk.CTkOptionMenu) if m.cget("values") == list(buzz.LANGUAGES))
    edited |= changed_by(lambda: language._dropdown_callback("Russian"))
    assert cfg["band_lang"] == "ru_RU"
    edited |= changed_by(every(ctk.CTkSegmentedButton)[0]._buttons_dict["left"].invoke)
    assert cfg["band_wear"] == "left"
    edited |= changed_by(lambda: type_in(entry_for(START["band_mac"]), "  CC:DD  "))
    assert cfg["band_mac"] == "CC:DD"

    for key in ("quiet_from", "quiet_to"):
        box = entry_for(START[key])
        for half in ("", "2", "25:", "25:00"):  # not a time (yet): the last good value stays
            type_in(box, half)
            assert cfg[key] == START[key], (key, half, cfg[key])
        assert box.cget("border_color") == gui.DOWN
        type_in(box, "06:45")
        assert cfg[key] == "06:45" and box.cget("border_color") == gui.LINE
        edited.add(key)

    for key in ("rdp_processes", "toast_apps", "toast_words", "watch_exit"):
        rows, old = rows_for(key), list(cfg[key])
        for text in ("  new one  ", "NEW ONE", ""):  # trimmed, no double, no empty
            type_in(rows.entry, text)
            rows.add()
        assert cfg[key] == old + ["new one"], (key, cfg[key])
        rows.remove("new one")
        assert cfg[key] == old
        edited.add(key)

    rows = rows_for("app_patterns")
    for text, chosen in (("mail", "triple"), ("chat=double", "triple"), ("", "single")):
        type_in(rows.entry, text)
        rows.choice.set(chosen)
        rows.add()
    assert cfg["app_patterns"][2:] == ["mail=triple", "chat=double"], cfg["app_patterns"]
    rows.remove("old=nonsense")  # a rule with an unknown pattern can still be removed
    assert "old=nonsense" not in cfg["app_patterns"]
    edited.add("app_patterns")

    assert edited == set(buzz.DEFAULTS) - {"auth_key"}, set(buzz.DEFAULTS) - edited
    assert cfg["auth_key"] == START["auth_key"]


def check_states():
    def header(running, band):
        engine.running, engine.band, gui.shown = running, band, None
        gui.show_state()
        return gui.status.cget("text"), gui.detail.cget("text"), gui.header.cget("fg_color")

    band = SimpleNamespace(connected=True, battery=80, deaf=False)
    assert header(False, None) == ("Not watching", "Press Start", gui.OFF)
    assert header(True, band) == ("Band connected", "Battery 80%  -  watching for alerts", gui.UP)
    assert gui.tray.title.startswith("BandBuzz: Band connected")
    band.connected = False
    assert header(True, band) == ("Band NOT connected", "Trying again...", gui.DOWN)
    band.deaf = True
    assert header(True, band) == ("Band NOT connected", "Bluetooth hears nothing", gui.DOWN)


def check_buttons():
    def state():
        return {b.cget("state") for b in gui.band_buttons}, gui.toggle.cget("text"), gui.reason.cget("text")

    engine.running, engine.band = False, None
    gui.set_running(False)
    assert state() == ({"normal"}, "Start", "")
    gui.test.invoke()
    gui.pair_button.invoke()
    gui.apply_button.invoke()
    gui.sync_button.invoke()
    wait(lambda: len(asked) == 4)
    assert sorted(map(repr, asked)) == sorted(map(repr, [("test", False), ("test", True),
                                                         ("apply", None), ("apply", [])]))
    gui.find_button.invoke()
    wait(lambda: gui.find_button.cget("text") == "Find band")
    next(b for b in walk(gui.results) if isinstance(b, ctk.CTkButton)).invoke()  # "Use"
    assert cfg["band_mac"] == "11:22:33:44:55:66" and not gui.results.winfo_manager()

    gui.toggle.invoke()
    assert engine.running and state() == ({"disabled"}, "Stop", gui.STOP_FIRST)
    gui.test.invoke()
    assert engine.tried == [None]  # while watching, the test goes over the open connection
    gui.toggle.invoke()
    assert gui.toggle.cget("text") == "Stopping..." and gui.toggle.cget("state") == "disabled"
    engine.release.set()
    wait(lambda: gui.toggle.cget("state") == "normal")
    assert state() == ({"normal"}, "Start", "")


def check_sounds():
    gui.ask_name = lambda note: "  my:ding.wav "
    gui.recorded((np.zeros(1600, dtype="float32"), set()))
    assert [p.name for p in buzz.SOUNDS.glob("*.wav")] == ["myding.wav"]
    source = Path(tempfile.mkdtemp()) / "added.wav"
    buzz.write_wav(source, np.zeros(1600, dtype="float32"))
    gui.filedialog.askopenfilenames = lambda **_: [str(source)]
    gui.add_sounds()
    gui.messagebox.askyesno = lambda *_: True
    gui.sound_rows.remove("myding.wav")
    assert [p.name for p in buzz.SOUNDS.glob("*.wav")] == ["added.wav"]
    gui.show("Home")
    assert "1 saved" in gui.tile["Sounds"].cget("text")


def check_memory():
    # a freed font from another thread can hang the window, so only the window's thread may collect garbage
    assert not gc.isenabled()

    class Loop:
        pass

    junk = Loop()
    junk.self, gone = junk, weakref.ref(junk)
    del junk
    wait(lambda: gone() is None, sec=8)  # and it does collect: nothing piles up


def check_tray():
    show, quit_ = list(gui.tray.menu.items)
    close = root.protocol("WM_DELETE_WINDOW")
    for hide in (lambda: root.tk.call(close), root.iconify):
        hide()
        wait(lambda: root.state() == "withdrawn")
        show(gui.tray)
        wait(lambda: root.state() == "normal")
    icon = gui.tray
    quit_(icon)  # closes the window, which ends the test
    assert icon.stopped


failures = []
faulthandler.dump_traceback_later(90, exit=True)  # a frozen window says where, instead of hanging


def run_checks():
    try:
        # opening the window, its pages and the auto-start must not change a single setting
        for page in gui.pages:
            gui.show(page)
            root.update()
        assert cfg == START and not saves, {k for k in cfg if cfg[k] != START[k]}
        assert engine.running and gui.toggle.cget("text") == "Stop"  # a saved band starts watching by itself
        engine.running = False
        check_controls()
        check_states()
        check_buttons()
        check_sounds()
        check_memory()
        check_tray()
    except BaseException:
        failures.append(traceback.format_exc())
        root.destroy()


# Start the checks from the real window loop. CustomTkinter's mainloop first runs update(), and checks that start
# inside it fail at random: threads see no loop yet, and Quit destroys the window under CustomTkinter's feet.
real_mainloop = tkinter.Misc.mainloop
tkinter.Misc.mainloop = lambda *args: (root.after(1, run_checks), real_mainloop(*args))
root.report_callback_exception = lambda *exc: failures.append("".join(traceback.format_exception(*exc)))
root.after(60000, lambda: (failures.append("timed out: Quit did not close the window"), root.destroy()))
gui.main()
assert not failures, "\n".join(failures)
print("gui ok")
