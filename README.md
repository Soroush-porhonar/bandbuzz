<p align="center">
  <img src="assets/hero.png" alt="BandBuzz: step away from your desk, stay in the loop" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Mi%20Band-3-FF6900" alt="Mi Band 3">
  <img src="https://img.shields.io/badge/Bluetooth-LE-0082FC?logo=bluetooth&logoColor=white" alt="Bluetooth LE">
  <img src="https://img.shields.io/badge/runs-100%25%20local-2EA44F" alt="Runs fully on your laptop">
</p>

<p align="center">
  <a href="#use-the-time-in-between">What it's for</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#connect-your-tools">Connect your tools</a> ·
  <a href="#private-by-design">Privacy</a>
</p>

**BandBuzz turns a Mi Band 3 into a wrist notifier for your Windows laptop.** Start something, get up, and use the time: make a coffee, stretch, take care of something else. When a message arrives, a job finishes or a tool needs your answer, your wrist buzzes and shows what happened, as long as the band is within Bluetooth range of the laptop.

## Use the time in between

| While you are away... | ...your wrist tells you |
|---|---|
| A command-line render, build or conversion is running | Its program closed |
| You expect a reply in a chat inside Remote Desktop | Its "new message" sound played, even with no Windows notification |
| [Claude Code](#claude-code) is working on a task | It finished, or it needs your approval or answer |
| Your backup or script is running | Whatever it sends: `python buzz.py send "Backup" "finished"` |
| Something important might arrive | A Windows notification from the apps you chose, with its text |

## How it works

```mermaid
flowchart LR
    subgraph laptop["Your Windows laptop"]
        S["Chosen sounds"] --> B
        N["Windows notifications"] --> B
        P["A program closes"] --> B
        C["Your scripts and Claude Code"] --> B
        B["BandBuzz<br/>quiet hours · filters · patterns"]
    end
    B -- "Bluetooth LE" --> W["Mi Band 3<br/>vibration + text"]
```

## The app

Everything is set up in one window. No files to edit. The card at the top always says whether the band is connected, and each of the five pages has its own colour.

<p align="center">
  <img src="assets/screenshot-home.png" alt="Home page: the band is connected, tiles for sounds, notifications and rules, media keys and recent activity" width="100%">
</p>

<table>
  <tr>
    <td width="50%"><img src="assets/screenshot-sounds.png" alt="Sounds page: recorded sounds, matching sliders and the apps whose audio counts"></td>
    <td width="50%"><img src="assets/screenshot-rules.png" alt="Rules page: quiet hours, vibration patterns and watched programs"></td>
  </tr>
  <tr>
    <td align="center"><b>Sounds</b>: record the ding you care about</td>
    <td align="center"><b>Rules</b>: decide when and how it buzzes</td>
  </tr>
</table>

<sub>Screenshots use demo data.</sub>

## Features

### Catches what matters

| Feature | What it does |
|---|---|
| **Sound recognition** | Press **Record** and let the sound play, or add `.wav` files. BandBuzz compares what your speakers play with them, whatever the volume (85% similarity by default). By default it listens only to the Remote Desktop client, so music and calls elsewhere are ignored. |
| **Windows notifications** | Every app or only the ones you name, with an optional keyword filter. The band shows the app and the message. |
| **Program watcher** | Buzz when a program you name closes, such as a command-line render or build. A program that stays open does not trigger it: use `send` for those. |
| **Open to your tools** | Any script on the laptop can send an alert with one command. |

### Stays out of your way

| Feature | What it does |
|---|---|
| **Quiet hours** | Nothing buzzes between the times you set, including across midnight. |
| **Vibration patterns** | Single, double, triple, long or SOS per app or sound, so you know what it is without looking. |
| **Tray app** | Close or minimize the window and it keeps working next to the clock. |
| **Connection at a glance** | The card at the top and the tray icon turn green, red or grey and show the battery level. BandBuzz checks the band every 5 seconds and reconnects by itself. |

### More

| Feature | What it does |
|---|---|
| **Persian and Arabic** | Readable right-to-left text on the band, with a [patched font](#persian-and-arabic-text). |
| **Band settings from the PC** | Language, menu items, clock format, raise-to-wake, clock sync and more. |
| **Media keys** | Previous, play/pause, stop and next for the laptop's player. |

## Quick start

**You need:** Windows 10 or 11, Python 3.10+, Bluetooth 4.0+ (BLE) and a Mi Band 3.

```
git clone https://github.com/Soroush-porhonar/bandbuzz.git
cd bandbuzz
pip install -r requirements.txt
python gui.py          # or double-click BandBuzz.exe in this folder
```

Updating an older copy? Run `pip install -r requirements.txt` again: the window needs one more package.

1. **Free the band.** Remove it in the Mi Fit / Zepp Life phone app (a band talks to one device at a time). Don't pair it in Windows Bluetooth settings.
2. **Pair.** On the **Band** page press **Find band**, then **Use** next to your band, then **Pair (tap band)**, and tap the band when it vibrates. Once per band. If **Recent activity** on the **Home** page shows `auth failed`, tap sooner and try again.
3. **Test.** Press **Test buzz** at the top.
4. **Teach it a sound.** On the **Sounds** page press **Record**, then make the sound play within 60 s (up to 4 s long, music off). Or **Add file** to use a `.wav`.
5. **Press Start.** From now on BandBuzz starts watching by itself each time you open it.

Press **Stop** before finding, pairing or changing settings on the **Band** page: the band takes one connection. **Test buzz** and the pattern buttons also work while running.

## Connect your tools

### Your own programs

While BandBuzz is open and started:

```
python buzz.py send "Backup" "finished"
```

The alert follows the same quiet hours and vibration patterns as the others. It travels over `127.0.0.1` (UDP port 8763), so other computers can't reach it. If BandBuzz is closed, nothing happens and the command does not fail.

### Claude Code

Claude Code can run `buzz.py claude` from its [hooks](https://code.claude.com/docs/en/hooks), so you can leave it working and come back when it matters. This works for sessions that run on this laptop, such as VS Code and the terminal (not cloud or SSH sessions).

The band shows the project folder's name as the title and one of these messages:

| Message | When |
|---|---|
| Claude Code is done | It finished its turn |
| Claude Code needs you | It is waiting for approval or an answer (not sent if you answer first) |
| Claude Code stopped | Usage limit or API error |

<details>
<summary><b>Hook settings to copy</b></summary>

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

For a different feel when it needs you, add `needs you` with the **triple** pattern on the **Rules** page. A pattern vibrates without showing text.

</details>

## If the band keeps disconnecting

`band.log` (next to the app) keeps every connect, disconnect and failed write with its time and reason. It holds no message text.

If the card at the top says **Bluetooth hears nothing**, the search found no Bluetooth device at all, not even a neighbour's. If the band is near, shut the laptop down fully (hold **Shift** and click **Shut down**) and start it again.

## Reference

<details>
<summary><b>Band settings from the PC</b></summary>

The **Band** page writes the settings that only an app can set, when you press **Apply to band**. The band replies to each command, and BandBuzz logs the answer. All of them can be changed back from the same page. Clock sync is there too, because a reset band's clock is usually wrong.

</details>

<details>
<summary><b>Command line</b></summary>

```
python buzz.py scan | test [--pair] | apply [en_US] | meter | match | toasts | texttest | send TITLE [TEXT] | claude | run
```

`match` prints a live similarity score for your sounds, which helps pick the score needed.

</details>

### Persian and Arabic text

The stock Mi Band 3 font has Arabic-script letters only in a table that the notification screen doesn't read. `fontpatch.py` copies them into the table it does read, leaves English as it is, and checks that the file still parses. BandBuzz then joins and orders the letters and wraps the lines.

<details>
<summary><b>How to patch and flash the font</b></summary>

```
python fontpatch.py Mili_wuhan.ft Mili_wuhan_fa.ft
```

Take the `.ft` file from the Mi Fit app and flash the new one with [Gadgetbridge](https://gadgetbridge.org) (Android). Keep the original to flash back. The band forgets its pairing after a flash, so pair it again. The font files are Xiaomi's and aren't in this repo.

</details>

## Private by design

No phone, no cloud, no account. BandBuzz talks to the band over Bluetooth and takes alerts only from your own laptop. Your settings and the band's login key stay in `config.json`, and your sounds in `sounds/`. Neither is ever committed.

## Contributing

Ideas that fit: a daily Persian-date message, low-battery alerts for the band, start with Windows. Open an issue or a pull request.

Run the tests with `python test_buzz.py` and `python test_gui.py` (no hardware needed; the second one opens the window for a few seconds).

## Credits

The Mi Band 3 commands follow the open-source [Gadgetbridge](https://gadgetbridge.org) project. BandBuzz is an independent project, not affiliated with Xiaomi or Anthropic.
