"""BandBuzz: buzz a Mi Band 3 when the laptop plays a known sound or shows a Windows toast.

python buzz.py scan | test [--pair] | apply [en_US] | meter | match | toasts | run      (GUI: python gui.py)
python buzz.py send TITLE [TEXT]   buzz from any script; `claude` does the same from a Claude Code hook
"""
import asyncio
import collections
import json
import logging.handlers
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

HERE = Path(__file__).parent
CONFIG = HERE / "config.json"
SOUNDS = HERE / "sounds"
PORT = 8763  # where a running BandBuzz takes alerts from other programs on this laptop
LOG = print  # the GUI swaps this for its own log function

DEFAULTS = {
    "band_mac": "",                # empty = first device named like "Mi Band"
    "auth_key": "",                # 16 random bytes (hex), made on first run; the band learns it on `Pair`
    "rdp_processes": ["mstsc.exe", "msrdc.exe"],  # whose audio counts; empty = all system audio
    "match_sounds": True,          # True: only buzz for files in sounds/; False: any short RDP sound
    "match_score": 0.85,           # 0..1 similarity needed to count as the same sound
    "threshold": 0.05,             # peak level (0..1) that counts as a sound when not matching
    "max_sound_sec": 3.0,          # when not matching, longer sounds (video, calls) are ignored
    "send_text": True,             # show the message on the band; False = only vibrate
    "toasts": True,                # watch Windows notifications
    "toast_all": True,             # True: every toast buzzes; False: only apps in toast_apps
    "toast_apps": [],              # lowercase substrings of app names
    "debounce_sec": 3.0,           # at most one buzz per this many seconds
    "toast_words": [],             # non-empty: a notification only buzzes if its text has one of these words
    "quiet": False,                # quiet hours: nothing buzzes between quiet_from and quiet_to (HH:MM)
    "quiet_from": "22:00",
    "quiet_to": "08:00",
    "app_patterns": [],            # "text=pattern", e.g. "telegram=double": matching alerts vibrate that pattern, no text
    "watch_exit": [],              # program names (e.g. blender.exe): buzz when one of them closes
    # settings stored on the band itself (the GUI's "Band settings" panel writes them with Apply)
    "band_lang": "en_US",
    "band_menu": ["notifications", "weather", "activity", "more", "status", "heart_rate"],  # in this order
    "band_24h": True,
    "band_date": False,            # show the date under the time
    "band_lift": True,             # screen on when the wrist is raised
    "band_rotate": False,          # twist the wrist to switch screens
    "band_goal": False,            # vibrate when the step goal is reached
    "band_disconnect": False,      # vibrate when the link to the laptop drops
    "band_wear": "left",
}

ALERT_CHAR = "00002a06-0000-1000-8000-00805f9b34fb"  # Immediate Alert level
NEW_ALERT_CHAR = "00002a46-0000-1000-8000-00805f9b34fb"  # standard New Alert
CHUNK_CHAR = "00000020-0000-3512-2118-0009af100700"  # Huami chunked transfer (text notifications)
AUTH_CHAR = "00000009-0000-3512-2118-0009af100700"   # FEE1 service auth
CONFIG_CHAR = "00000003-0000-3512-2118-0009af100700"  # band settings
TIME_CHAR = "00002a2b-0000-1000-8000-00805f9b34fb"    # current time
BATTERY_CHAR = "00000006-0000-3512-2118-0009af100700"  # byte 1 = battery percent
HEARTBEAT_SEC, ANSWER_SEC, WRITE_SEC = 5, 5, 10  # how often the band is asked; time limits for it
MENU_IDS = {"notifications": 1, "weather": 2, "activity": 3, "more": 4, "status": 5, "heart_rate": 6, "timer": 7, "nfc": 8}
LANGUAGES = {"English": "en_US", "Chinese (simplified)": "zh_CN", "Spanish": "es_ES", "Russian": "ru_RU"}


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG.exists():
        cfg.update(json.loads(CONFIG.read_text()))
    if not cfg["auth_key"]:
        cfg["auth_key"] = secrets.token_hex(16)
        save_config(cfg)
    return cfg


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2))


# ---- pure logic (tested in test_buzz.py) -------------------------------------
class Blip:
    """True once when a sound of at most max_sec ends (quiet for `quiet` s)."""

    def __init__(self, threshold, max_sec, quiet=0.3):
        self.th, self.max, self.quiet = threshold, max_sec, quiet
        self.start = self.last = None

    def feed(self, peak, now):
        if peak >= self.th:
            if self.start is None:
                self.start = now
            self.last = now
        elif self.start is not None and now - self.last >= self.quiet:
            dur, self.start = self.last - self.start, None
            return dur <= self.max
        return False


def notification_payload(title, body):
    """SMS-style alert: 05 01, title, 00, body, then the empty source name the Mi Band 3 needs."""
    b = (title.encode()[:32] or b" ") + b"\x00" + body.encode()
    return b"\x05\x01" + b[:228].decode(errors="ignore").encode() + b"\x00 \x00"


def chunks(payload, size, counter=0):
    """Split a payload into Huami chunks: 00, flags (0x40 middle, 0x80 last, 0xC0 only), counter."""
    parts = [payload[i:i + size] for i in range(0, len(payload), size)] or [b""]
    out = []
    for i, p in enumerate(parts):
        last = i == len(parts) - 1
        flags = (0x80 if last else 0) | (0x40 if (i > 0 and not last) or len(parts) == 1 else 0)
        out.append(bytes([0, flags, (counter + i) & 0xFF]) + p)
    return out


def shape(text, cells=8, space=7):
    """Persian/Arabic for the band: join letters into presentation forms, put each line in display order.
    The band wraps text itself, in logical order, which scrambles RTL lines, so we wrap here
    (a line holds `cells` 10 px glyphs, 8 on a Mi Band 3; `space` is a space's width in px, guessed
    as 7: the band fit 5 letters + 4 spaces) and join lines with newlines. cells=None: one line (titles)."""
    import arabic_reshaper
    from bidi.algorithm import get_display
    out = []
    for para in text.split("\n"):
        words = [arabic_reshaper.reshape(w).replace("\u200c", "").replace("\u200d", "") for w in para.split(" ")]
        lines, cur, w = [], [], 0
        for word in words:
            for part in ([word] if cells is None else [word[i:i + cells] for i in range(0, max(len(word), 1), cells)]):
                need = len(part) * 10 + (space if cur else 0)
                if cur and cells is not None and w + need > cells * 10:
                    lines.append(cur)
                    cur, w, need = [], 0, len(part) * 10
                cur.append(part)
                w += need
        lines.append(cur)
        out += [get_display(" ".join(l)) for l in lines]
    return "\n".join(out)


def band_text(title, body):
    """Cut to what fits on the band and shape Persian/Arabic (a 3-byte glyph each, so cut shorter)."""
    rtl = any("\u0600" <= c <= "\u06ff" for c in title + body)
    title, body = title.strip(), body.strip()
    if rtl:
        return shape(title[:10], None), shape(body[:70])
    return title, body[:200]


def menu_cmd(enabled):
    """Which items the band's menu shows, in order (copied from Gadgetbridge's Mi Band 3 code; the clock is always on)."""
    cmd, mask, i = bytearray(12), 1, 1
    for name in [n for n in enabled if n in MENU_IDS] + [n for n in MENU_IDS if n not in enabled]:
        if name in enabled:
            mask |= 1 << MENU_IDS[name]
        cmd[3 + MENU_IDS[name]] = i
        i += 1
    cmd[0], cmd[1], cmd[2] = 0x0A, mask & 0xFF, mask >> 8
    return bytes(cmd)


def settings_cmds(cfg):
    """Every setting the panel controls as raw writes to CONFIG_CHAR."""
    b = lambda on: b"\x01" if on else b"\x00"
    return [
        b"\x06\x17\x00" + cfg["band_lang"].encode("ascii")[:5].ljust(5, b"\0"),
        menu_cmd(cfg["band_menu"]),
        b"\x06\x02\x00" + b(cfg["band_24h"]),
        b"\x06\x0a\x00" + (b"\x03" if cfg["band_date"] else b"\x00"),
        b"\x06\x05\x00" + b(cfg["band_lift"]) + b"\0\0\0\0" if cfg["band_lift"] else b"\x06\x05\x00\x00",
        b"\x06\x0d\x00" + b(cfg["band_rotate"]),
        b"\x06\x06\x00" + b(cfg["band_goal"]),
        b"\x06\x0c\x00" + b(cfg["band_disconnect"]) + b"\0\0\0\0",
        b"\x20\x00\x00" + (b"\x82" if cfg["band_wear"] == "right" else b"\x02"),
    ]


def time_bytes(t=None):
    t = time.localtime(t)
    tz = (t.tm_gmtoff // 900) & 0xFF  # quarter hours, DST included
    return bytes([t.tm_year & 0xFF, t.tm_year >> 8, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec,
                  t.tm_wday + 1, 0, 0, tz])


PATTERNS = {  # (vibrate ms, pause ms) steps
    "single": [(400, 0)],
    "double": [(200, 200), (200, 0)],
    "triple": [(200, 200), (200, 200), (200, 0)],
    "long": [(1500, 0)],
    "sos": [(150, 150)] * 3 + [(500, 150)] * 3 + [(150, 0)] * 3,
}


def pick_pattern(rules, *texts):
    """First "text=pattern" rule whose text is in the alert's words -> pattern name, else None."""
    blob = " ".join(texts).lower()
    for r in rules:
        key, _, name = r.partition("=")
        if key.strip() and name.strip().lower() in PATTERNS and key.strip().lower() in blob:
            return name.strip().lower()
    return None


def minutes(hhmm):
    h, m = hhmm.split(":")
    if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
        raise ValueError(hhmm)
    return int(h) * 60 + int(m)


def in_quiet(cfg, now):
    """now: time.struct_time. True inside the quiet window (it may cross midnight)."""
    if not cfg["quiet"]:
        return False
    a, b, t = minutes(cfg["quiet_from"]), minutes(cfg["quiet_to"]), now.tm_hour * 60 + now.tm_min
    return a <= t < b if a <= b else t >= a or t < b


def has_word(words, *texts):
    """No words = everything passes."""
    blob = " ".join(texts).lower()
    return not words or any(w.lower() in blob for w in words)


def exited(before, now, watch):
    """Watched programs that were running in `before` and are gone in `now` (all lowercase sets)."""
    return sorted(w for w in {x.lower() for x in watch} if w in before and w not in now)


class Debounce:
    def __init__(self, sec):
        self.sec, self.t = sec, -1e9

    def allow(self, now):
        if now - self.t < self.sec:
            return False
        self.t = now
        return True


# ---- alerts from other programs ---------------------------------------------
def send(title, body=""):
    """Ask a running BandBuzz to buzz. Nothing happens, and nothing fails, if it is closed."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(f"{title[:100]}\n{body[:1000]}".encode(errors="replace"), ("127.0.0.1", PORT))


def claude_alert(d, folder):
    """Claude Code hook data -> (title, body) for the band, or None to stay quiet."""
    event = d.get("hook_event_name")
    if event == "Stop" and any(t.get("type") in ("subagent", "workflow") for t in d.get("background_tasks") or []):
        return None  # Claude carries on by itself when that work ends
    text = {"Stop": "Claude Code is done", "StopFailure": "Claude Code stopped", "Notification": "Claude Code needs you"}.get(event)
    return (folder or "Claude Code", text) if text else None


def project_folder(d, env=os.environ):
    """Name of the session's project. The hook's cwd alone moves when Claude runs `cd`."""
    return Path(env.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or "").name


# ---- sound matching ---------------------------------------------------------
SR, FR, HOP, BANDS = 16000, 512, 256, 32  # work at 16 kHz mono, 32-ms frames, 32 bands


def to_sr(x, rate):
    import numpy as np
    if rate == SR or not len(x):  # np.interp rejects an empty buffer (44.1 kHz devices)
        return x
    if rate % SR == 0:
        k = rate // SR
        return x[:len(x) // k * k].reshape(-1, k).mean(1)
    return np.interp(np.linspace(0, len(x) - 1, int(len(x) * SR / rate)), np.arange(len(x)), x)


def spec(x):
    """Mono 16 kHz samples -> (frames, BANDS) magnitudes."""
    import numpy as np
    n = (len(x) - FR) // HOP + 1
    if n < 1:
        return np.zeros((0, BANDS))
    idx = np.arange(FR)[None] + HOP * np.arange(n)[:, None]
    s = np.abs(np.fft.rfft(x[idx] * np.hanning(FR), axis=1))[:, :256]
    return s.reshape(n, BANDS, 8).mean(2)


def unit(w):
    """Spectrogram window -> unit vector that ignores volume (log, minus mean)."""
    import numpy as np
    l = np.log(w + 0.01 * w.max() + 1e-9)
    l = (l - l.mean()).ravel()
    return l / (np.linalg.norm(l) + 1e-9)


def read_wav(path):
    """WAV file -> (mono float samples, rate). 8/16/32-bit PCM only."""
    import numpy as np
    with wave.open(str(path)) as w:
        raw, ch, rate, width = w.readframes(w.getnframes()), w.getnchannels(), w.getframerate(), w.getsampwidth()
    if width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width in (2, 4):
        x = np.frombuffer(raw, {2: np.int16, 4: np.int32}[width]).astype(np.float32) / 2 ** (8 * width - 1)
    else:
        raise ValueError(f"{path.name}: {8 * width}-bit WAV not supported")
    return x.reshape(-1, ch).mean(1), rate


def write_wav(path, x):
    """Mono float samples at SR -> 16-bit WAV, the format the matcher works in."""
    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


class Matcher:
    """Scores recent audio against every .wav in SOUNDS (1.0 = identical shape)."""

    def __init__(self):
        self.t, self.sig = {}, None

    def reload(self):
        files = sorted(SOUNDS.glob("*.wav"))
        sig = [(f.name, f.stat().st_mtime) for f in files]
        if sig == self.sig:
            return
        self.sig, self.t = sig, {}
        for f in files:
            try:
                x, rate = read_wav(f)
                x = to_sr(x, rate)
                loud = (abs(x) > 0.02 * abs(x).max()).nonzero()[0]  # trim silence at both ends
                S = spec(x[loud[0]:loud[-1] + 1])
                if len(S) < 4:
                    raise ValueError("too short")
                self.t[f.name] = (S.shape[0], unit(S))
            except Exception as e:
                LOG(f"skipping sound {f.name}: {e}")

    def seconds(self):
        return max((n for n, _ in self.t.values()), default=0) * HOP / SR + 1.0

    def best(self, x):
        """x: recent 16 kHz mono audio -> (best score, sound name)."""
        S, out = spec(x), (0.0, "")
        for name, (n, u) in self.t.items():
            for k in range(len(S) - n + 1):
                out = max(out, (float(u @ unit(S[k:k + n])), name))
        return out


PA_LOCK = threading.Lock()  # PortAudio setup/teardown is not thread-safe: two at once crash Python


def default_output():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers().id


class Loopback:
    """Records what the default speakers play (WASAPI loopback) into a rolling buffer."""

    def __init__(self, keep_sec=6):
        self.keep, self.chunks, self.n, self.lock = keep_sec, collections.deque(), 0, threading.Lock()
        self.pa = self.stream = self.output = None

    def start(self):
        import numpy as np
        import pyaudiowpatch as pa

        def cb(data, frames, t, status):
            x = np.frombuffer(data, np.int16).reshape(-1, ch).mean(1) / 32768
            with self.lock:
                self.chunks.append(x)
                self.n += len(x)
                while self.n - len(self.chunks[0]) > self.keep * self.rate:
                    self.n -= len(self.chunks.popleft())
            return None, pa.paContinue

        with PA_LOCK:
            self.output = default_output()
            self.pa = pa.PyAudio()
            d = self.pa.get_default_wasapi_loopback()
            self.rate, ch = int(d["defaultSampleRate"]), d["maxInputChannels"]
            self.stream = self.pa.open(format=pa.paInt16, channels=ch, rate=self.rate, input=True,
                                       frames_per_buffer=1024, input_device_index=d["index"], stream_callback=cb)

    def current(self):
        """False once the default output changed or the stream died: stop and start a new one."""
        return default_output() == self.output and self.stream.is_active()

    def clear(self):
        with self.lock:
            self.chunks.clear()
            self.n = 0

    def recent(self, sec):
        import numpy as np
        with self.lock:
            x = np.concatenate(list(self.chunks)) if self.chunks else np.zeros(0)
        return to_sr(x[-int(sec * self.rate):], self.rate)

    def stop(self):
        with PA_LOCK:
            try:
                if self.stream:
                    self.stream.close()
            except Exception as e:
                LOG(f"closing the recorder: {e!r}")  # the device may be gone already
            if self.pa:
                self.pa.terminate()
            self.pa = self.stream = None


# ---- audio worker (own thread: pycaw's COM must not share a thread with bleak) ----
def rdp_peak(cfg):
    """Loudest peak (0..1) among the audio sessions of cfg['rdp_processes']; empty = all sessions."""
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
    names, peak = {p.lower() for p in cfg["rdp_processes"]}, 0.0
    for s in AudioUtilities.GetAllSessions():
        if not names or (s.Process and s.Process.name().lower() in names):
            peak = max(peak, s._ctl.QueryInterface(IAudioMeterInformation).GetPeakValue())
    return peak


def other_audible(cfg):
    """Programs outside rdp_processes (and outside BandBuzz) that are making sound right now."""
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
    names, out = {p.lower() for p in cfg["rdp_processes"]}, set()
    if names:
        for s in AudioUtilities.GetAllSessions():
            name = s.Process.name() if s.Process else "Windows sounds"
            if (name.lower() not in names and s.ProcessId != os.getpid()
                    and s._ctl.QueryInterface(IAudioMeterInformation).GetPeakValue() > 0.005):
                out.add(name)
    return out


def record_sound(cfg, wait=60):
    """Capture one short sound of the RDP app as the speakers get it.
    -> (16 kHz samples, other programs heard meanwhile), or None if none ended within `wait` seconds."""
    import comtypes
    comtypes.CoInitialize()
    rec, blip, others = Loopback(), Blip(0.005, 4.0, 0.5), set()  # 4 s: longer would not fit the 6 s buffer
    try:
        rec.start()
        end = time.monotonic() + wait
        while (now := time.monotonic()) < end:
            start = blip.start
            if blip.feed(rdp_peak(cfg), now):
                return rec.recent(now - start + 0.2), others
            if blip.start is None:
                others.clear()  # only what plays along with the sound is in the recording
            else:
                others |= other_audible(cfg)
            time.sleep(0.05)
    finally:
        rec.stop()


def audio_worker(cfg, emit, stop, verbose=False):
    import comtypes
    comtypes.CoInitialize()  # every thread that talks to Windows audio needs its own
    while not stop.is_set():
        try:
            watch_audio(cfg, emit, stop, verbose)
        except Exception as e:
            LOG(f"audio watcher error, retrying: {e!r}")
            stop.wait(2)


def watch_audio(cfg, emit, stop, verbose):
    blip, matcher, loop_rec = Blip(0, 0), Matcher(), None
    last_active = last_eval = last_check = 0.0
    try:
        while not stop.is_set():
            now = time.monotonic()
            peak = rdp_peak(cfg)
            if verbose and not cfg["match_sounds"]:
                LOG(f"peak {peak:.3f} " + "#" * int(peak * 60))
            if peak > 0.005:
                last_active = now
            if cfg["match_sounds"]:
                matcher.reload()
            if cfg["match_sounds"] and matcher.t:
                if loop_rec and now - last_check >= 2:
                    last_check = now
                    if not loop_rec.current():
                        LOG("sound output changed, reopening the recorder")
                        loop_rec.stop()
                        loop_rec = None
                if loop_rec is None:
                    loop_rec = Loopback()
                    loop_rec.start()
                # only listen while the RDP client was audible recently
                if now - last_eval >= 0.25 and now - last_active < matcher.seconds():
                    last_eval = now
                    score, name = matcher.best(loop_rec.recent(matcher.seconds()))
                    if verbose and score > 0.5:
                        LOG(f"score {score:.2f} {name}")
                    if score >= cfg["match_score"]:
                        emit(f"sound {name} ({score:.2f})")
                        loop_rec.clear()  # never match the same audio twice
            else:
                blip.th, blip.max = cfg["threshold"], cfg["max_sound_sec"]
                if blip.feed(peak, now):
                    emit("rdp sound")
            time.sleep(0.05)
    finally:
        if loop_rec:
            loop_rec.stop()


# ---- band -------------------------------------------------------------------
async def find_band(cfg):
    """-> (the band or None, how many other devices were heard while searching)."""
    from bleak import BleakScanner
    mac, others = cfg["band_mac"].lower(), set()

    def is_band(d, ad):
        n = (d.name or "").lower()
        hit = d.address.lower() == mac if mac else "mi" in n and "band" in n
        if not hit:
            others.add(d.address)
        return hit

    # searching here, not inside BleakClient, is what lets us count the others
    return await BleakScanner.find_device_by_filter(is_band, timeout=30 if mac else 15), len(others)


async def authenticate(client, key, pair):
    from Crypto.Cipher import AES
    q = asyncio.Queue()
    await client.start_notify(AUTH_CHAR, lambda _, data: q.put_nowait(bytes(data)))

    async def step(cmd, timeout=30):
        await client.write_gatt_char(AUTH_CHAR, cmd, response=False)
        r = await asyncio.wait_for(q.get(), timeout)
        if r[:1] != b"\x10" or r[2:3] != b"\x01":
            raise RuntimeError(f"auth failed: {r.hex()}")
        return r

    if pair:
        LOG("Tap the band when it asks...")
        await step(b"\x01\x00" + key)
    r = await step(b"\x02\x00")  # request random number
    await step(b"\x03\x00" + AES.new(key, AES.MODE_ECB).encrypt(r[3:19]))
    await client.stop_notify(AUTH_CHAR)


_bandlog = logging.getLogger("bandbuzz.band")
_bandlog.setLevel(logging.INFO)
_bandlog.propagate = False
_handler = logging.handlers.RotatingFileHandler(
    HERE / "band.log", maxBytes=500_000, backupCount=1, encoding="utf-8", delay=True)
_handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
_bandlog.addHandler(_handler)


def band_log(msg):
    """Connection events: shown in the window and kept in band.log. Never message text."""
    LOG(msg)
    _bandlog.info(msg)


class Band:
    """Keeps one BLE connection open and checks that it is alive; buzz() waits for it."""

    def __init__(self, cfg, pair=False):
        self.cfg, self.pair = cfg, pair
        self.ready, self.lost, self.client, self.chunk_no = asyncio.Event(), asyncio.Event(), None, 0
        self.battery, self.seen = None, 0.0  # seen: when the band last answered
        self.deaf = False  # the last search heard no Bluetooth device at all

    @property
    def connected(self):
        """For the window. Turns False by itself if the checks stop, whatever Windows says."""
        return self.ready.is_set() and time.monotonic() - self.seen < HEARTBEAT_SEC + ANSWER_SEC + 2

    async def keep(self):
        from bleak import BleakClient
        while True:
            lost = self.lost = asyncio.Event()
            deaf = False
            try:
                band_log("connecting to the band...")
                target, others = await find_band(self.cfg)
                deaf = self.deaf = not (target or others)
                if deaf:
                    raise RuntimeError("this laptop's Bluetooth hears no device at all. If the band is near, "
                                       "shut the laptop down fully (Shift + Shut down)")
                if not target:
                    raise RuntimeError(f"band not found, but {others} other devices heard: is it near, charged and not connected to the phone?")
                async with BleakClient(target, disconnected_callback=lambda _: lost.set()) as c:
                    try:
                        key = bytes.fromhex(self.cfg["auth_key"])
                        await asyncio.wait_for(authenticate(c, key, self.pair), 100)  # includes waiting for a tap
                        self.pair, self.client, self.seen = False, c, time.monotonic()
                        self.ready.set()
                        band_log("band connected")
                        up = self.seen
                        why = await self._watch(c, lost)
                        band_log(f"band disconnected after {time.monotonic() - up:.0f} s: {why}")
                    finally:
                        self.ready.clear()  # before closing: closing a dead link can be slow
            except Exception as e:
                self.deaf = deaf  # a search that failed outright (Bluetooth off) is not "hears nothing"
                band_log(f"band connection error: {e!r}")
            await asyncio.sleep(2)

    async def _watch(self, c, lost):
        """Ask the band for its battery every few seconds; return why the link is dead.
        Windows can take very long to report a lost link, so silence counts as lost."""
        char = BATTERY_CHAR if c.services.get_characteristic(BATTERY_CHAR) else TIME_CHAR
        while not lost.is_set():
            try:
                data = await asyncio.wait_for(c.read_gatt_char(char), ANSWER_SEC)
            except Exception as e:
                return f"no answer from the band ({e!r})"
            self.seen = time.monotonic()
            if char == BATTERY_CHAR and len(data) > 1 and data[1] != self.battery:
                self.battery = data[1]
                band_log(f"band battery {self.battery}%")
            try:
                await asyncio.wait_for(lost.wait(), HEARTBEAT_SEC)
            except asyncio.TimeoutError:
                pass
        return "Windows or a failed write reported the link lost"

    async def _use(self, what, job):
        """Wait for the link, then run job(client). A write that fails or hangs means the link is dead."""
        if not self.ready.is_set():
            band_log(f"{what}: waiting for the band")
        try:
            await asyncio.wait_for(self.ready.wait(), 60)  # cold connect 10+ s, plus a tap when pairing
        except asyncio.TimeoutError:
            band_log(f"{what} dropped: no connection for 60 s")
            return
        client, lost = self.client, self.lost  # this connection: a late failure must not drop the next one
        try:
            await asyncio.wait_for(job(client), WRITE_SEC)
            band_log(f"{what} sent to the band")
        except Exception as e:
            band_log(f"{what} failed: {e!r}")
            lost.set()

    async def buzz(self):
        await self._use("buzz", lambda c: c.write_gatt_char(ALERT_CHAR, b"\x02", response=False))

    async def vibrate(self, name):
        async def job(c):
            for on, off in PATTERNS[name]:
                await c.write_gatt_char(ALERT_CHAR, b"\x02", response=False)
                await asyncio.sleep(on / 1000)
                await c.write_gatt_char(ALERT_CHAR, b"\x00", response=False)
                await asyncio.sleep(off / 1000)
        await self._use(f"{name} vibration", job)

    async def notify(self, title, body, via="alert"):
        """Show a text message on the band (format copied from Gadgetbridge). via: chunk | alert (0x2A46)."""
        title, body = band_text(title, body)

        async def job(c):
            if via == "alert":
                await c.write_gatt_char(NEW_ALERT_CHAR, notification_payload(title, body), response=True)  # 2A46 is write-with-response only
                return
            char = c.services.get_characteristic(CHUNK_CHAR)
            size = max(c.mtu_size - 3 - 3, 17)  # ATT overhead + 3-byte chunk header
            for part in chunks(notification_payload(title, body), size, self.chunk_no):
                await c.write_gatt_char(char, part, response="write-without-response" not in char.properties)
                self.chunk_no = (self.chunk_no + 1) & 0xFF
        await self._use("text alert", job)


async def test_once(cfg, pair=False):
    band = Band(cfg, pair)
    task = asyncio.create_task(band.keep())
    await band.buzz()
    LOG("buzz sent - did the band vibrate?")
    await asyncio.sleep(2)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def apply_settings(cfg, cmds=None, sync_time=True):
    """Connect once, write the band settings (and the clock), log what the band answers."""
    cmds = settings_cmds(cfg) if cmds is None else cmds
    band = Band(cfg)
    task = asyncio.create_task(band.keep())
    try:
        await asyncio.wait_for(band.ready.wait(), 60)
        c = band.client
        await c.start_notify(CONFIG_CHAR, lambda _, d: LOG(f"band says {bytes(d).hex()}"))
        char = c.services.get_characteristic(CONFIG_CHAR)
        for cmd in cmds:
            await c.write_gatt_char(char, cmd, response="write-without-response" not in char.properties)
            LOG(f"sent {cmd.hex()}")
            await asyncio.sleep(0.4)
        if sync_time:
            await c.write_gatt_char(TIME_CHAR, time_bytes(), response=True)
            LOG("clock synced")
        LOG("band settings applied")
    except Exception as e:
        LOG(f"apply failed: {e!r}")
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def vibe_once(cfg, name):
    band = Band(cfg)
    task = asyncio.create_task(band.keep())
    await band.vibrate(name)
    LOG(f"{name} sent")
    await asyncio.sleep(1)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def text_test(cfg, via="alert"):
    """Send an English and a Persian message (notify() shapes the Persian); the user reports what shows."""
    band = Band(cfg)
    task = asyncio.create_task(band.keep())
    for label, (t, b) in [("english", ("BandBuzz", "Hello, this is a test")),
                          ("persian", ("سلام", "این یک پیام آزمایشی است. پ چ ژ گ ک ی"))]:
        LOG(f"sending {label}")
        await band.notify(t, b, via)
        await asyncio.sleep(8)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def scan_band():
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=10, return_adv=True)
    return sorted(((d.address, d.name or "?", ad.rssi) for d, ad in found.values()), key=lambda r: -r[2])


def toast_text(n):
    """The text lines of a Windows toast, one per line."""
    try:
        return "\n".join(e.text for e in n.notification.visual.get_binding("ToastGeneric").get_text_elements() if e.text)
    except Exception:
        return ""


# ---- engine -----------------------------------------------------------------
class Engine:
    """Band + toast listener on an asyncio thread, sound watcher on its own thread."""

    def __init__(self, cfg):
        self.cfg, self.thread, self.loop, self.task, self.band = cfg, None, None, None, None

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def _run(self):
        try:
            asyncio.run(self._main())
        except asyncio.CancelledError:  # stop() cancels the main task on purpose
            pass

    def start(self):
        self.band = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        if self.running:
            self.loop.call_soon_threadsafe(self.task.cancel)
            self.thread.join(10)

    def try_band(self, pattern=None):
        """Test buzz (or one vibration pattern) over the open connection, from the GUI thread."""
        if not self.band:
            LOG("still starting, try again")
            return
        LOG(f"sending {pattern or 'buzz'}")
        asyncio.run_coroutine_threadsafe(self.band.vibrate(pattern) if pattern else self.band.buzz(), self.loop)

    async def _toasts(self, q):
        from winrt.windows.ui.notifications import NotificationKinds
        from winrt.windows.ui.notifications.management import (
            UserNotificationListener, UserNotificationListenerAccessStatus)
        try:
            listener = UserNotificationListener.current
            if await listener.request_access_async() != UserNotificationListenerAccessStatus.ALLOWED:
                raise RuntimeError("Windows denied notification access")

            notes = {}

            async def current():
                notes.clear()
                notes.update({n.id: n for n in await listener.get_notifications_async(NotificationKinds.TOAST)})
                return {i: n.app_info.display_info.display_name for i, n in notes.items()}

            seen = set(await current())
            while True:
                for i, name in (await current()).items():
                    if i not in seen:
                        seen.add(i)
                        c = self.cfg
                        LOG(f"toast from {name}")
                        text = toast_text(notes[i])
                        if (c["toasts"] and (c["toast_all"] or any(a.lower() in name.lower() for a in c["toast_apps"]))
                                and has_word(c["toast_words"], name, text)):
                            q.put_nowait((name, text))
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG(f"toast watcher stopped: {e!r}")  # shortcut: no Plan B (wpndatabase.db) yet

    async def _programs(self, q):
        """Buzz when a watched program closes (long render, download, build...)."""
        def running():
            out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                                 creationflags=0x08000000).stdout  # no console window flash
            return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line}

        before = set()
        while True:
            try:
                now = await asyncio.to_thread(running)
                for w in exited(before, now, self.cfg["watch_exit"]):
                    q.put_nowait(("Program finished", w))
                before = now
            except Exception as e:
                LOG(f"program watcher error: {e!r}")
            await asyncio.sleep(5)

    async def _sends(self, q):
        """Alerts from other programs: one UDP message each, "title\nbody"."""
        class Inbox(asyncio.DatagramProtocol):
            def datagram_received(inbox, data, addr):
                title, _, body = data.decode(errors="replace").partition("\n")
                band_log("alert received from another program")
                q.put_nowait((title or "BandBuzz", body))

        try:
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                Inbox, local_addr=("127.0.0.1", PORT))
        except OSError as e:  # e.g. a second BandBuzz: everything else keeps working
            LOG(f"cannot take alerts from other programs on port {PORT}: {e!r}")
            return
        try:
            await asyncio.Event().wait()  # until stop cancels this job
        finally:
            transport.close()

    async def _main(self):
        self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
        q, stop, loop = asyncio.Queue(), threading.Event(), asyncio.get_running_loop()
        self.band = band = Band(self.cfg)
        jobs = [asyncio.create_task(band.keep()), asyncio.create_task(self._toasts(q)), asyncio.create_task(self._programs(q)),
                asyncio.create_task(self._sends(q))]
        threading.Thread(target=audio_worker, daemon=True, args=(
            self.cfg, lambda why: loop.call_soon_threadsafe(q.put_nowait, why), stop, True)).start()
        band_log("watching started")
        deb = Debounce(0)
        try:
            while True:
                why = await q.get()
                if in_quiet(self.cfg, time.localtime()):
                    band_log("alert skipped: quiet hours")
                    continue
                deb.sec = self.cfg["debounce_sec"]
                if deb.allow(time.monotonic()):
                    title, body = why if isinstance(why, tuple) else ("BandBuzz", why.replace("sound ", "", 1).split(" (")[0])
                    LOG(f"buzz: {title} {body!r}")
                    pattern = pick_pattern(self.cfg["app_patterns"], title, body)
                    if pattern:
                        await band.vibrate(pattern)
                    elif self.cfg["send_text"]:
                        await band.notify(title, body)
                    else:
                        await band.buzz()
                else:
                    band_log("alert skipped: too soon after the last buzz")
        finally:
            band_log("watching stopped")
            stop.set()
            for j in jobs:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            LOG("stopped")


def main(cmd, flags):
    if sys.stdout:  # Persian text in log lines must not crash a cp1252 console
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    # these two need no settings: reading config.json while the window rewrites it could lose the alert
    if cmd == "send" and flags:  # python buzz.py send "Title" "text"
        return send(flags[0], " ".join(flags[1:]))
    if cmd == "claude":  # a Claude Code hook: its data arrives on stdin, as UTF-8
        d = json.load(sys.stdin.buffer)
        alert = claude_alert(d, project_folder(d))
        return send(*alert) if alert else None
    cfg = load_config()
    if cmd == "scan":
        for r in asyncio.run(scan_band()):
            print(*r)
    elif cmd == "test":
        asyncio.run(test_once(cfg, "--pair" in flags))
    elif cmd == "apply":  # write the settings in config.json; `apply en_US` only sets the language
        c = {**cfg, "band_lang": flags[0]} if flags else cfg
        asyncio.run(apply_settings(cfg, settings_cmds(c)[:1] if flags else None, not flags))
    elif cmd == "vibe":  # python buzz.py vibe double
        asyncio.run(vibe_once(cfg, flags[0] if flags and flags[0] in PATTERNS else "single"))
    elif cmd == "texttest":
        asyncio.run(text_test(cfg, "chunk" if "--chunk" in flags else "alert"))
    elif cmd in ("meter", "match"):
        cfg["match_sounds"] = cmd == "match"
        audio_worker(cfg, lambda why: print("HIT", why), threading.Event(), True)
    elif cmd == "toasts":
        e = Engine(cfg)
        q = asyncio.Queue()
        asyncio.run(e._toasts(q))
    elif cmd == "run":
        e = Engine(cfg)
        e.start()
        e.thread.join()
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:])
    except KeyboardInterrupt:
        pass
