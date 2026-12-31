import tempfile
import wave
from pathlib import Path

import numpy as np

import buzz
buzz._bandlog.disabled = True  # tests must not write into the real band.log
from buzz import Blip, Debounce, Matcher, band_text, to_sr


def run(blip, peaks, step=0.1):
    return [blip.feed(p, i * step) for i, p in enumerate(peaks)]


# short blip: fires once, after it ends
assert run(Blip(0.05, 3.0), [0, .5, .5, 0, 0, 0, 0]).count(True) == 1
# long sound (5 s) is ignored
assert True not in run(Blip(0.05, 3.0), [.5] * 50 + [0] * 5)
# quiet never fires
assert True not in run(Blip(0.05, 3.0), [0.01] * 20)
# debounce: second call within window is refused, later one allowed
d = Debounce(3)
assert d.allow(100) and not d.allow(101) and d.allow(104)

# --- sound matching with synthetic "dings" ---
rng = np.random.default_rng(0)


def ding(freqs, sec=0.6, rate=22050):
    t = np.arange(int(sec * rate)) / rate
    return sum(np.sin(2 * np.pi * f * t) * np.exp(-3 * t) for f in freqs) / len(freqs)


def write_wav(path, x, rate=22050):  # 8-bit mono like the real files
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(1), w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 120 + 128).astype(np.uint8).tobytes())


tmp = Path(tempfile.mkdtemp())
buzz.SOUNDS = tmp
write_wav(tmp / "a.wav", ding([660, 990, 1320]))
m = Matcher()
m.reload()
assert list(m.t) == ["a.wav"]


def hear(x, rate=48000, gain=0.3, noise=0.01, lead=0.7, tail=0.4):
    """What the loopback would hear: the sound resampled, quieter, noisy, with silence around it."""
    x = to_sr(x, 22050)  # to 16 kHz first, then fake the 48 kHz capture chain by going back up
    y = np.interp(np.linspace(0, len(x) - 1, int(len(x) * rate / 16000)), np.arange(len(x)), x) * gain
    y = np.concatenate([np.zeros(int(lead * rate)), y, np.zeros(int(tail * rate))])
    return to_sr(y + rng.normal(0, noise, len(y)), rate)


same = m.best(hear(ding([660, 990, 1320])))
assert same[0] > 0.9 and same[1] == "a.wav", same
quiet = m.best(hear(ding([660, 990, 1320]), gain=0.05, noise=0.002))
assert quiet[0] > 0.9, quiet  # volume must not matter
other = m.best(hear(ding([300, 450, 2400])))
assert other[0] < 0.9, other
noise_only = m.best(rng.normal(0, 0.05, 16000 * 2))
assert noise_only[0] < 0.5, noise_only
print("ok", round(same[0], 2), round(quiet[0], 2), round(other[0], 2), round(noise_only[0], 2))

# --- text notification framing ---
from buzz import chunks, notification_payload, shape
p = notification_payload("Ali", "Hi")
assert p == b"\x05\x01Ali\x00Hi\x00 \x00", p
assert chunks(b"abc", 17, 5) == [b"\x00\xc0\x05abc"]                      # one chunk: 0x40|0x80
assert chunks(b"a" * 40, 17, 0) == [b"\x00\x00\x00" + b"a" * 17, b"\x00\x40\x01" + b"a" * 17, b"\x00\x80\x02" + b"a" * 6]
assert len(notification_payload("t", "ب" * 300)) <= 2 + 228 + 3             # long Persian body is cut on a character
notification_payload("t", "ب" * 300).decode()                                 # and stays valid UTF-8
assert shape("سلام") != "سلام"
assert shape("این یک پیام آزمایشی است", 8).count("\n") >= 2 and shape("سلام", None).count("\n") == 0   # we wrap lines ourselves                                                # letters got joined/reordered
print("framing ok")
t, b = band_text("سلام", "این یک پیام آزمایشی است")
assert "\n" in b and t != "سلام"                      # Persian gets shaped and wrapped
assert band_text("Hi", "x" * 500) == ("Hi", "x" * 200)  # English is only cut
print("band_text ok")

# --- band settings ---
from buzz import menu_cmd, settings_cmds, time_bytes, DEFAULTS
assert menu_cmd(DEFAULTS["band_menu"]).hex() == "0a7f00000102030405060708"
assert menu_cmd(["heart_rate", "notifications"])[3 + 6] == 1 and menu_cmd(["heart_rate", "notifications"])[3 + 1] == 2  # shown in the order given
assert menu_cmd([])[1:3] == b"\x01\x00"                     # clock only
cmds = settings_cmds(DEFAULTS)
assert cmds[0] == b"\x06\x17\x00en_US" and cmds[2] == b"\x06\x02\x00\x01" and cmds[4] == b"\x06\x05\x00\x01\0\0\0\0", cmds
assert settings_cmds({**DEFAULTS, "band_lift": False, "band_wear": "right"})[4] == b"\x06\x05\x00\x00"
assert settings_cmds({**DEFAULTS, "band_wear": "right"})[-1] == b"\x20\x00\x00\x82"
tb = time_bytes(1767225600)  # 2026-01-01 00:00 UTC; local time zone may shift the day
assert len(tb) == 11 and tb[0] | tb[1] << 8 in (2025, 2026) and 1 <= tb[7] <= 7
print("settings ok")

# --- quiet hours, keywords, program exit ---
import time as _t
from buzz import in_quiet, has_word, exited
at = lambda h, m: _t.struct_time((2026, 1, 1, h, m, 0, 3, 1, 0))
q = {**DEFAULTS, "quiet": True}                       # 22:00 -> 08:00 crosses midnight
assert in_quiet(q, at(23, 0)) and in_quiet(q, at(3, 0)) and in_quiet(q, at(22, 0))
assert not in_quiet(q, at(8, 0)) and not in_quiet(q, at(12, 0)) and not in_quiet(DEFAULTS, at(23, 0))
assert in_quiet({**q, "quiet_from": "13:00", "quiet_to": "14:00"}, at(13, 30)) and not in_quiet({**q, "quiet_from": "13:00", "quiet_to": "14:00"}, at(14, 0))
assert has_word([], "x") and has_word(["Urgent"], "Mail", "this is URGENT") and not has_word(["urgent"], "Mail", "hello")
assert exited({"a.exe", "b.exe"}, {"b.exe"}, ["A.exe", "c.exe"]) == ["a.exe"] and exited(set(), set(), ["a.exe"]) == []
print("rules ok")

# --- per-app vibration patterns ---
from buzz import pick_pattern, PATTERNS
r = ["Telegram=double", "newmessage = triple", "bad=nope", "=long"]
assert pick_pattern(r, "Telegram Desktop", "hi") == "double"
assert pick_pattern(r, "BandBuzz", "newmessage.wav") == "triple"
assert pick_pattern(r, "Mail", "x") is None and pick_pattern([], "Telegram") is None   # unknown pattern / empty key never match
assert pick_pattern(["bad=nope", "mail=long"], "Mail") == "long"                       # a bad rule doesn't hide a later good one
assert all(on > 0 for p in PATTERNS.values() for on, off in p)
print("patterns ok")

# --- recording a reference ---
import threading
from types import SimpleNamespace

assert len(to_sr(np.zeros(0), 44100)) == 0              # the buffer is empty right after a hit
buzz.SOUNDS = Path(tempfile.mkdtemp())
buzz.write_wav(buzz.SOUNDS / "rec.wav", hear(ding([660, 990, 1320]), noise=0))  # loopback silence is digital zero
m = Matcher()
m.reload()
assert m.best(hear(ding([660, 990, 1320])))[0] > 0.9
assert m.best(hear(ding([300, 450, 2400])))[0] < DEFAULTS["match_score"]


class FakeRec:
    made = []

    def __init__(self):
        FakeRec.made.append(self)
        self.heard, self.stopped, self.asked = True, False, None

    def start(self):
        pass

    def current(self):
        return len(FakeRec.made) > 1                    # the first one reports "the output changed"

    def recent(self, sec):
        self.asked = sec
        return live if self.heard else np.zeros(0)

    def clear(self):
        self.heard = False

    def stop(self):
        self.stopped = True


clock, live = [100.0], hear(ding([660, 990, 1320]))
buzz.time = SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))
buzz.Loopback, buzz.other_audible = FakeRec, lambda cfg: {"Spotify.exe"}


def record(peaks):
    it = iter(peaks)
    buzz.rdp_peak = lambda cfg: next(it, 0.0)
    return buzz.record_sound(DEFAULTS, wait=10)


x, others = record([0] * 4 + [0.2] * 12)                # a 0.6 s sound
assert x is live and others == {"Spotify.exe"} and 1.2 < FakeRec.made[-1].asked < 1.5 and FakeRec.made[-1].stopped
assert record([0.2] * 100) is None and FakeRec.made[-1].stopped   # 5 s: too long
assert record([]) is None                               # silence
print("record ok")


# --- the watcher survives errors, follows the output device, buzzes once per sound ---
class Stop(threading.Event):
    def wait(self, timeout=None):                       # no real 2 s pause in the test
        return self.is_set()


stop, calls, logs, hits = Stop(), [], [], []
buzz.LOG = logs.append


def flaky(cfg):
    calls.append(1)
    if len(calls) == 1:
        raise OSError("boom")
    if len(calls) == 3:
        stop.set()
    return 0.0


buzz.rdp_peak = flaky
buzz.audio_worker({**DEFAULTS, "match_sounds": False}, hits.append, stop)
assert len(calls) == 3 and "boom" in logs[0]

FakeRec.made, stop, calls = [], Stop(), []


def loud(cfg):
    calls.append(1)
    if len(calls) == 100:
        stop.set()
    return 0.2


buzz.rdp_peak = loud
buzz.audio_worker(DEFAULTS, hits.append, stop)
assert len(FakeRec.made) == 2 and all(r.stopped for r in FakeRec.made)
assert len(hits) == 2, hits                             # one per recorder: heard audio is cleared after a hit
print("watcher ok")


# --- alerts from other programs ---
import asyncio
import socket

from buzz import Engine, claude_alert, project_folder

ev = {"hook_event_name": "Stop", "cwd": r"d:\Projects\Test DAF\backend", "background_tasks": []}
assert claude_alert(ev, "x") == ("x", "Claude Code is done")  # project on top, message in the body
assert claude_alert(ev, "") == ("Claude Code", "Claude Code is done")
assert claude_alert({**ev, "background_tasks": [{"type": "shell"}]}, "x")[1] == "Claude Code is done"  # a server left running
assert claude_alert({**ev, "background_tasks": [{"type": "subagent"}]}, "x") is None
assert claude_alert({**ev, "background_tasks": [{"type": "workflow"}]}, "x") is None
assert claude_alert({"hook_event_name": "StopFailure"}, "x")[1] == "Claude Code stopped"
assert claude_alert({"hook_event_name": "Notification"}, "x")[1] == "Claude Code needs you"
assert claude_alert({"hook_event_name": "PreToolUse"}, "x") is None
assert project_folder(ev, {"CLAUDE_PROJECT_DIR": r"d:\Projects\Test DAF"}) == "Test DAF"   # not "backend"
assert project_folder(ev, {}) == "backend"

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # a free port, not the real one
    s.bind(("127.0.0.1", 0))
    buzz.PORT = s.getsockname()[1]


async def alerts():
    q = asyncio.Queue()
    job = asyncio.create_task(Engine(DEFAULTS)._sends(q))
    await asyncio.sleep(0.2)
    buzz.send("Claude done", "\u067e\u0631\u0648\u0698\u0647")
    assert await asyncio.wait_for(q.get(), 5) == ("Claude done", "\u067e\u0631\u0648\u0698\u0647")
    await asyncio.wait_for(Engine(DEFAULTS)._sends(q), 5)  # port taken: it logs and gives up
    assert "cannot take alerts" in logs[-1]
    job.cancel()
    await asyncio.gather(job, return_exceptions=True)


asyncio.run(alerts())
buzz.send("nobody listens")  # BandBuzz closed: no error
print("alerts ok")


# the band link: a silent band is noticed, a stuck write drops the link
class SilentBand:
    """Answers twice, then nothing: no data and no error, like a link Windows has not missed yet."""
    class services:
        get_characteristic = staticmethod(lambda uuid: True)

    def __init__(self):
        self.answers = [b"\x0f\x50\x00", b"\x0f\x4f\x00"]

    async def read_gatt_char(self, char):
        if not self.answers:
            await asyncio.sleep(100)
        return self.answers.pop(0)

    async def write_gatt_char(self, *a, **k):
        await asyncio.sleep(100)


async def link():
    band, c = buzz.Band({}), SilentBand()
    band.ready.set()
    band.client, band.seen = c, time.monotonic()
    assert band.connected
    why = await asyncio.wait_for(band._watch(c, band.lost), 2)
    assert why.startswith("no answer") and band.battery == 0x4F
    band.seen -= 100
    assert not band.connected, "old answers must not count"
    await asyncio.wait_for(band.buzz(), 2)
    assert band.lost.is_set(), "a stuck write drops the link"
    old = band.lost = asyncio.Event()
    buzz.WRITE_SEC = 0.5  # long enough to swap the link while the write hangs
    stuck = asyncio.create_task(band.buzz())
    await asyncio.sleep(0.1)
    band.lost = new = asyncio.Event()  # keep() has reconnected meanwhile
    await asyncio.wait_for(stuck, 2)
    assert old.is_set() and not new.is_set(), f"a late failure must not drop the new link: {old.is_set()} {new.is_set()}"


async def search():
    """A missing band: tell "not here" apart from "this laptop hears nothing"."""
    from types import SimpleNamespace as Dev
    from bleak import BleakScanner
    mine, other = Dev(address="aa:bb:cc:00:11:22", name=None), Dev(address="11:22:33:44:55:66", name=None)
    heard, real = [], BleakScanner.find_device_by_filter

    async def fake(wanted, timeout):
        if heard is None:
            raise OSError("Bluetooth is off")
        return next((d for d in heard if wanted(d, None)), None)

    BleakScanner.find_device_by_filter = fake
    try:
        cfg = {"band_mac": "AA:BB:CC:00:11:22"}
        for heard, expected in ([other, mine], (mine, 1)), ([other], (None, 1)), ([], (None, 0)):
            assert await buzz.find_band(cfg) == expected, expected
        band = buzz.Band(cfg)
        for heard, deaf in ([], True), ([other], False), ([], True), (None, False):
            try:
                await asyncio.wait_for(band.keep(), 0.2)  # one search, then keep() pauses
            except asyncio.TimeoutError:
                pass
            assert band.deaf == deaf, (heard, band.deaf)
    finally:
        BleakScanner.find_device_by_filter = real


import asyncio, time
buzz._bandlog.disabled = True
saved = buzz.LOG, buzz.HEARTBEAT_SEC, buzz.ANSWER_SEC, buzz.WRITE_SEC
buzz.LOG, buzz.HEARTBEAT_SEC, buzz.ANSWER_SEC, buzz.WRITE_SEC = lambda s: None, 0.05, 0.05, 0.05
asyncio.run(link())
asyncio.run(search())
buzz.LOG, buzz.HEARTBEAT_SEC, buzz.ANSWER_SEC, buzz.WRITE_SEC = saved
print("band link ok")
