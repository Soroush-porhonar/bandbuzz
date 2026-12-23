# BandBuzz

Make a **Mi Band 3** vibrate when your Windows laptop hears a sound you care about or shows a notification.

I built it for working over Remote Desktop: the chat app on the remote machine plays a "new message" sound, but Windows never shows a notification for it. BandBuzz listens to that sound on the laptop and buzzes the band on your wrist.

- **Sound matching:** drop `.wav` files of the sounds you want into `sounds/`. BandBuzz compares what your speakers play with them and buzzes at a similarity of 90% or more (adjustable). It ignores volume.
- **Only the Remote Desktop app counts:** audio is only checked while the Remote Desktop client (`mstsc.exe`, `msrdc.exe`) is making sound, so music and calls elsewhere don't trigger it.
- **Windows notifications:** buzz for every notification, or only for apps you name.
- **Message text on the band:** Windows notifications show their app and text on the band's screen (turn it off to only vibrate). Sound hits show the sound's name.
- **Persian / Arabic text:** the band's own font has no Arabic script, so `fontpatch.py` builds a patched font file with the letters added (see below). BandBuzz joins the letters and wraps lines in the right order.
- **Band settings from the window:** **Band settings...** sets the things only an app can set: language (English by default), which items the band's menu shows, 12/24 h clock, date, raise-wrist, wrist-twist, goal and "lost the laptop" vibrations, worn on left/right, and clock sync. Press **Apply to band**.
- **Window to change everything:** add and remove sounds and apps, tune the settings, start and stop. No file editing.

## Setup

Windows 10/11, Python 3.10+, a laptop with Bluetooth 4.0+ (BLE).

```
pip install -r requirements.txt
python gui.py
```

1. Turn the band's pairing off in the Mi Fit / Zepp Life phone app (a band talks to one device at a time). Don't pair it in Windows Bluetooth settings.
2. In the window, click **Find band...**, double-click your band, then **Pair (tap band)** and tap the band when it asks. Do this once.
3. Click **Test buzz**.
4. Add your sounds with **Add...**, then press **Start**.

Settings save by themselves into `config.json`. Stop the watcher before using Band settings (the band takes one connection).

Command line, if you prefer: `python buzz.py scan | test [--pair] | apply [en_US] | meter | match | toasts | run`. `apply en_US` only sets the language; plain `apply` writes all band settings.
`match` prints a live similarity score for the sounds you added, which helps pick the score needed.

## Notes and limits

- Sound matching listens to the default speakers. Loud local audio at the same moment as the sound lowers the score.
- Sounds must be uncompressed `.wav` (8, 16 or 32-bit PCM).
- Your settings and the band's key live in `config.json`, and your sounds in `sounds/`. Neither is committed.
- Text goes to the band in the standard notification format; the band vibrates and shows it. Long messages are cut (about 200 English or 70 Persian characters).
- Not affiliated with Xiaomi. Uses the band's standard BLE alert and its Mi Band 2/3 login handshake.

## Persian text on the band

The stock Mi Band 3 font (`.ft` file from the Mi Fit app) has Arabic-script glyphs only in a table the notification screen doesn't read. `python fontpatch.py Mili_wuhan.ft Mili_wuhan_fa.ft` copies those glyphs into the table it does read, leaves English as it is, and checks that the file still parses. Then flash the new `.ft` with Gadgetbridge (Android). **Keep the original `.ft` to flash back, and flash only the font, never firmware, unless you know what you're doing.** The band forgets its pairing after a flash, so pair it again. I haven't tested other band models or hardware revisions. The font files are Xiaomi's and are not in this repo.

## Tests

`python test_buzz.py` (no hardware needed).
