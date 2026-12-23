# BandBuzz

**Turn a forgotten Mi Band 3 into a notifier for your Windows laptop. No phone, no cloud, no account.**

Your remote chat app plays a "new message" sound, a build finishes, a notification pops up while you're away from the screen: your wrist buzzes, and the band shows the message text, even in Persian.

```
 laptop speakers ──┐
 Windows toasts  ──┼──▶  BandBuzz  ──Bluetooth LE──▶  Mi Band 3: buzz + message text
 program closes  ──┘   (rules: quiet hours, keywords, only these apps...)
```

## Why it exists

I work over Remote Desktop. The chat app on the remote machine plays a sound for every new message, but Windows never shows a notification for it, so a phone-style band sees nothing. BandBuzz **listens to the sound on the laptop** and matches it against the `.wav` files you give it, so it buzzes for *that* ding and not for every video or call.

## What it does

| | |
|---|---|
| **Sound fingerprinting** | Drop `.wav` files into `sounds/`. BandBuzz compares what your speakers play with them (volume-independent, 90% similarity by default) and only buzzes on a match. Only the Remote Desktop client's audio is checked, so music and calls elsewhere are ignored. |
| **Windows notifications** | Buzz for every app, or only the ones you name. The band shows the app and the message. |
| **Rules** | Keyword filter ("only if it says *urgent*"), quiet hours (nothing buzzes 22:00–08:00, crossing midnight works), and **program watcher**: buzz when `blender.exe`, a build or a download manager closes. |
| **Persian and Arabic text** | The band has no Arabic-script font in the table it reads for notifications. `fontpatch.py` builds a patched font, and BandBuzz joins and orders the letters and wraps the lines so the text reads right on a 1-inch screen. |
| **Band settings from the PC** | Language, which items the band's menu shows (and in what order), 12/24 h clock, date, raise-wrist, wrist-twist, goal and "lost the laptop" vibrations, clock sync. One window, one **Apply** button. |
| **Media keys** | Previous, play/pause, stop, next for whatever player is active on the laptop. |
| **Lives in the tray** | Close or minimize the window and it hides next to the clock while the watcher keeps working. |
| **No file editing** | Everything above is in the window and saves by itself. |

## Setup

Windows 10/11, Python 3.10+, a laptop with Bluetooth 4.0+ (BLE).

```
pip install -r requirements.txt
python gui.py          # or double-click BandBuzz.bat
```

1. In the Mi Fit / Zepp Life phone app, remove the band (a band talks to one device at a time). Don't pair it in Windows Bluetooth settings.
2. **Find band...**, double-click your band, then **Pair (tap band)** and tap the band when it vibrates. Once per band. If it says `auth failed`, tap the band sooner and try again.
3. **Test buzz**.
4. Sounds tab: **Add...** your sounds. Then press **Start**.

The band only shows "connected" while **Start** is running. Stop the watcher before using **Band settings...** or Pair (the band accepts one connection).

Command line: `python buzz.py scan | test [--pair] | apply [en_US] | meter | match | toasts | texttest | run`.
`match` prints a live similarity score for your sounds, which helps pick the score needed.

## Band settings

**Band settings...** writes the settings that only an app can set. The band replies to each command, and BandBuzz logs the answer. They're all reversible from the same window.
Clock sync is there too, because a reset band's clock is usually wrong. The commands are taken from the open-source [Gadgetbridge](https://gadgetbridge.org) Mi Band 3 code.

## Persian text on the band

The stock Mi Band 3 font (`.ft` from the Mi Fit app) has Arabic-script glyphs only in a table the notification screen doesn't read. `python fontpatch.py Mili_wuhan.ft Mili_wuhan_fa.ft` copies them into the table it does read, leaves English as it is, and checks the file still parses. Flash the new `.ft` with Gadgetbridge (Android).

**Keep the original `.ft` to flash back, and flash only the font, never firmware, unless you know what you're doing.** The band forgets its pairing after a flash, so pair it again. I haven't tested other band models or hardware revisions. The font files are Xiaomi's and aren't in this repo.

## Limits, honestly

- Sound matching listens to the default speakers. Loud local audio at the same moment as the sound lowers the score. It was tested with synthetic and recorded files; compressed Remote Desktop audio may score lower, so use `match` to tune the score.
- Sounds must be uncompressed `.wav` (8, 16 or 32-bit PCM).
- Long messages are cut (about 200 English or 70 Persian characters).
- The Mi Band 3 has no music page or button events, so media keys are laptop buttons, not wrist controls. The watch-face layout (for example adding a Persian date) lives in firmware, so it can't be changed from an app.
- Settings and the band's login key live in `config.json`, your sounds in `sounds/`. Neither is committed.
- Not affiliated with Xiaomi. Uses the band's standard BLE alert and its Mi Band 2/3 login handshake.

## Ideas that fit

Per-app vibration patterns, a daily Persian-date message, battery-low alerts for the band, start with Windows. Open an issue or a PR.

## Tests

`python test_buzz.py` (no hardware needed).
