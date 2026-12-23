# BandBuzz

Make a **Mi Band 3** vibrate when your Windows laptop hears a sound you care about or shows a notification.

I built it for working over Remote Desktop: the chat app on the remote machine plays a "new message" sound, but Windows never shows a notification for it. BandBuzz listens to that sound on the laptop and buzzes the band on your wrist.

- **Sound matching:** drop `.wav` files of the sounds you want into `sounds/`. BandBuzz compares what your speakers play with them and buzzes at a similarity of 90% or more (adjustable). It ignores volume.
- **Only the Remote Desktop app counts:** audio is only checked while the Remote Desktop client (`mstsc.exe`, `msrdc.exe`) is making sound, so music and calls elsewhere don't trigger it.
- **Windows notifications:** buzz for every notification, or only for apps you name.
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

Command line, if you prefer: `python buzz.py scan | test [--pair] | meter | match | toasts | run`.
`match` prints a live similarity score for the sounds you added, which helps pick the score needed.

## Notes and limits

- Sound matching listens to the default speakers. Loud local audio at the same moment as the sound lowers the score.
- Sounds must be uncompressed `.wav` (8, 16 or 32-bit PCM).
- Your settings and the band's key live in `config.json`, and your sounds in `sounds/`. Neither is committed.
- The band only buzzes; it doesn't show message text.
- Not affiliated with Xiaomi. Uses the band's standard BLE alert and its Mi Band 2/3 login handshake.

## Tests

`python test_buzz.py` (no hardware needed).
