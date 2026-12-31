# BandBuzz

**Turn a forgotten Mi Band 3 into a notifier for your Windows laptop. No phone, no cloud, no account.**

Your remote chat app plays a "new message" sound, a build finishes, a notification pops up while you're away from the screen: your wrist buzzes, and the band shows the message text, even in Persian.

```
 laptop speakers ──┐
 Windows toasts  ──┼──▶  BandBuzz  ──Bluetooth LE──▶  Mi Band 3: buzz + message text
 program closes  ──┤   (rules: quiet hours, keywords, only these apps...)
 other programs  ──┘
```

## The idea

Some apps never show a Windows notification: a chat client inside a Remote Desktop session just plays a sound. BandBuzz **listens to that sound on the laptop** and matches it against sounds you record in the app (or `.wav` files you give it), so your wrist buzzes for *that* ding and not for every video or call. Windows notifications, finished programs and keyword alerts work the same way.

## What it does

| | |
|---|---|
| **Record a sound** | Press **Record...**, let the ding play, give it a name. The reference is what your speakers really got, compression and all. |
| **Sound fingerprinting** | Record sounds, or drop `.wav` files into `sounds/`. BandBuzz compares what your speakers play with them (volume-independent, 85% similarity by default) and only buzzes on a match. Only the Remote Desktop client's audio is checked, so music and calls elsewhere are ignored. |
| **Windows notifications** | Buzz for every app, or only the ones you name. The band shows the app and the message. |
| **Rules** | Keyword filter ("only if it says *urgent*"), quiet hours (nothing buzzes 22:00–08:00, crossing midnight works), and **program watcher**: buzz when `blender.exe`, a build or a download manager closes. |
| **Alerts from your own programs** | Any script on the laptop can buzz the band with one command. Claude Code can use it to tell you it has [finished or needs you](#claude-code). |
| **Persian and Arabic text** | The band has no Arabic-script font in the table it reads for notifications. `fontpatch.py` builds a patched font, and BandBuzz joins and orders the letters and wraps the lines so the text reads right on a 1-inch screen. |
| **Band settings from the PC** | Language, which items the band's menu shows (and in what order), 12/24 h clock, date, raise-wrist, wrist-twist, goal and "lost the laptop" vibrations, clock sync. One window, one **Apply** button. |
| **Media keys** | Previous, play/pause, stop, next for whatever player is active on the laptop. |
| **Connection at a glance** | A green or red bar (and tray icon) shows whether the band is connected, with its battery level. BandBuzz asks the band every 5 s, so a lost link shows in about 10 s and it reconnects by itself. |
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
4. Sounds tab: **Record...** your sounds (click, then make the sound play within 60 s; up to 4 s long; keep music off), or **Add...** `.wav` files. Then press **Start**. Record also works while running. Once a band is chosen, BandBuzz starts watching by itself each time you open it.

Press **Stop** before using **Find band...**, **Band settings...** or Pair: the band takes one connection. **Test buzz** and the pattern buttons also work while running.

Command line: `python buzz.py scan | test [--pair] | apply [en_US] | meter | match | toasts | texttest | send TITLE [TEXT] | claude | run`.
`match` prints a live similarity score for your sounds, which helps pick the score needed.

## Alerts from your own programs

While BandBuzz is open and started:

```
python buzz.py send "Backup" "finished"
```

The alert goes through the same quiet hours and vibration patterns as the others. It travels over `127.0.0.1` (UDP port 8763), so other computers can't reach it. If BandBuzz is closed, nothing happens and the command does not fail.

### Claude Code

Claude Code can run `buzz.py claude` from its [hooks](https://code.claude.com/docs/en/hooks), so your wrist says when it has finished or needs you. It works for sessions that run on this laptop: VS Code, the terminal, and the desktop app's local Code sessions (not cloud or SSH sessions).

Add this to `~/.claude/settings.json` with your own paths, next to any hooks you already have:

```json
{
  "hooks": {
    "Stop": [
      { "hooks": [{ "type": "command", "async": true,
        "command": "C:\\path\\to\\pythonw.exe", "args": ["C:\\path\\to\\bandbuzz\\buzz.py", "claude"] }] }
    ],
    "StopFailure": [
      { "hooks": [{ "type": "command", "async": true,
        "command": "C:\\path\\to\\pythonw.exe", "args": ["C:\\path\\to\\bandbuzz\\buzz.py", "claude"] }] }
    ],
    "Notification": [
      { "matcher": "permission_prompt|elicitation_dialog|elicitation_url_dialog",
        "hooks": [{ "type": "command", "async": true,
        "command": "C:\\path\\to\\pythonw.exe", "args": ["C:\\path\\to\\bandbuzz\\buzz.py", "claude"] }] }
    ]
  }
}
```

The band shows the project folder's name as the title and "Claude Code is done", "Claude Code stopped" (usage limit or API error) or "Claude Code needs you" as the message. "Needs you" comes a few seconds after Claude asks, and not at all if you answer first. For a different feel, add `needs you=triple` as a vibration pattern on the Rules tab; a pattern vibrates without showing text.

## If the band keeps disconnecting

`band.log` (next to the app) keeps every connect, disconnect and failed write with its time and reason. It holds no message text.

If the bar says **Bluetooth hears nothing**, the search found no Bluetooth device at all, not even a neighbour's. If the band is near, shut the laptop down fully (hold **Shift** and click **Shut down**) and start it again.

## Band settings

**Band settings...** writes the settings that only an app can set. The band replies to each command, and BandBuzz logs the answer. They're all reversible from the same window.
Clock sync is there too, because a reset band's clock is usually wrong. The commands are taken from the open-source [Gadgetbridge](https://gadgetbridge.org) Mi Band 3 code.

## Persian text on the band

The stock Mi Band 3 font (`.ft` from the Mi Fit app) has Arabic-script glyphs only in a table the notification screen doesn't read. `python fontpatch.py Mili_wuhan.ft Mili_wuhan_fa.ft` copies them into the table it does read, leaves English as it is, and checks the file still parses. Flash the new `.ft` with Gadgetbridge (Android).

Keep the original `.ft` to flash back. The band forgets its pairing after a flash, so pair it again. The font files are Xiaomi's and aren't in this repo.

## Private by design

Your settings and the band's login key live in `config.json`, and your sounds in `sounds/`. Neither is ever committed. Nothing leaves your laptop: no cloud, no account.

## Ideas that fit

Per-app vibration patterns, a daily Persian-date message, battery-low alerts for the band, start with Windows. Open an issue or a PR.

## Tests

`python test_buzz.py` (no hardware needed).
