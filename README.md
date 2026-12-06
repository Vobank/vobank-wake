# Wake — turn your PC on from anywhere and keep working

[**English**](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Website:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/en/index.html) — all Vobank plugins for Claude Code in one place

Your PC is off and you are not at home. Press **Turn on PC** on your phone, wait until it says *up*, connect with
Remote Desktop, type your Windows password — and Visual Studio is already open with your project.

Part of the [Vobank](https://github.com/Vobank) family of Claude Code plugins. Works on its own; the
[autopilot phone app](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) can show the button too.
Pure Python standard library, no accounts or cloud of ours.

## How it works

### No device at home? Use Sleep + check-in (works with any router)
No always-on device and no Wake-on-LAN on your router? Put the PC to **Sleep** (not Shut down) and turn on check-in mode:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- A per-user Task Scheduler task wakes the PC from Sleep every N minutes (5-60, default 10; "Wake the computer to run
  this task") and runs `checkin run`. It reads a small mailbox on [ntfy.sh](https://ntfy.sh) (free publish/subscribe
  over HTTPS). If your phone left the wake word there, the PC stays awake for `--stay` hours (default 3) and posts
  "PC is awake" to the same topic; otherwise the check ends in seconds and Windows sleeps again.
- `enable` prints the phone button (a link plus a QR code): open it on the phone, then Chrome menu, **Add to Home
  screen**, name it *Turn on PC*. Then Remote Desktop over Tailscale as usual.
- No BIOS change, no router change, no administrator rights, no stored password (the task runs only while you are
  signed in, so lock the screen instead of signing out).
- Trade-offs: the PC wakes **up to N minutes** after you press the button. Sleep draws about 2-5 W. A full **Shut
  down** cannot be woken without a device at home: use Sleep. Needs Sleep (S3 or modern standby) and wake timers
  allowed on AC power (`doctor --checkin` checks this). It also needs a **sleep timeout** ("Sleep after", not
  Never; 30 minutes is recommended: `powercfg /change standby-timeout-ac 30`), otherwise after a wake the PC stays
  on until you put it to sleep. Check-in mode targets classic S3 sleep; on a PC with only Modern Standby (S0ix) the
  hold may not notice a sleep (`doctor --checkin` warns): run `checkin release` before putting it to sleep.
- A hold ends when the time is up, when you put the PC to sleep (the holding process notices it through Windows' sleep-free clock, not a wall-clock
  jump, so clock corrections do not matter; it then checks the mailbox once more right away, so a press made during that sleep
  is answered at once), or on `checkin release`. `checkin disable` also releases it. `enable` takes the current mailbox content as
  the baseline, so old presses never trigger. A press older than 2 x `every` + 15 minutes (`wake_grace` in checkin.json; it survives one missed
  check) is dropped, with its age taken from the ntfy server's clock (HTTP `Date`), so a wrong PC clock does not matter: if the PC was signed out or restarting, press again. Presses made while the PC is
  already awake are ignored after the hold ends, so putting it to sleep is not undone at the next check.
- Other commands: `checkin status` (topic masked, task, last check, last wake), `checkin test` (publishes the wake word
  and checks the mailbox, re-reading up to twice more if the server is slow to show it), `checkin release` (ends a hold), `checkin disable [--forget]`, `checkin enable --rotate` (new topic and word).
- After updating the plugin or Python, run `checkin enable` again: the task stores the program's path, and `doctor`
  reports a task that points to a removed version.
- Privacy and security: **the topic is the secret.** Whoever has it can only wake the PC: signing in still needs
  Tailscale and the Windows password. ntfy.sh sees the topic and that the PC polls it; use `--server` for your own ntfy
  server to avoid that. Never put anything else in the topic. Treat the phone button's link like a password; `--rotate`
  replaces it. The topic and wake word live in `%LOCALAPPDATA%\vobank-wake\checkin.json` (your own file); the log is
  `checkin.log` next to it.

### With an always-on device
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- A powered-off PC wakes only on a *magic packet* sent **inside** your home network. So something at home that is
  always on sends it: **your router** (many have a Wake-on-LAN button in their app) or a tiny **relay** on an old Android
  phone, a Raspberry Pi or a NAS.
- Remote Desktop runs only inside [Tailscale](https://tailscale.com), a free private network between your own devices.
  It is **never** opened to the internet: the firewall rule allows port 3389 only from Tailscale addresses.
- When you sign in, Visual Studio (or VS Code) opens with your project.

## Install
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Standalone alternative (pick one; don't install both): `claude plugin marketplace add Vobank/vobank-wake` then `claude plugin install wake@vobank-wake`.
Then in Claude Code: `/wake:setup` — it walks you through every step and asks before each change. Without Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) with the commands below (Python 3.9+).

## Commands
| Command | What it does |
|---|---|
| `doctor` | Read-only check of the PC: wired network card and its MAC, wake settings, fast startup, Remote Desktop and NLA, firewall, Tailscale, the sign-in entry; a one-line fix for each problem; BIOS steps. `--json` for scripts. The firewall check needs an administrator prompt (otherwise it says so and prints the command); it flags every rule that lets port 3389 in from outside Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Prepares the PC (administrator prompt): wake on the wired card, fast startup off, Remote Desktop with NLA, a firewall rule for Tailscale only (bound to the Tailscale adapter, so Tailscale must be installed first), every enabled stock Remote Desktop rule (TCP and UDP, any profile) turned off (the Tailscale-only rule replaces them; undo turns them back on), the sign-in entry. A setting that cannot be read is left alone. Saves every old value first, in the registry, where only administrators can write (`HKLM\SOFTWARE\Vobank\vobank-wake`, value `undo`); stops without changes if the firewall cannot be read; `--dry-run` shows the exact commands. A relative `--project` is taken from the folder you run it in. It refuses to turn Remote Desktop on while another firewall rule can let port 3389 in from outside Tailscale (it prints each rule and the command to disable or limit it; the other steps still run), and skips the sign-in entry when the elevated account is not the one that started the command (it prints which account gets the entry; run `setup --project <folder> --logon-only` once without administrator rights: it writes only that entry and keeps its undo record in `HKCU\Software\Vobank\vobank-wake`; `undo --logon-only` puts it back). |
| `undo [--dry-run]` | Puts back what setup recorded in `HKLM\SOFTWARE\Vobank\vobank-wake`. A recorded step that no longer matches this PC (for example a renamed adapter) is skipped with a warning, the rest is restored, and the exit code is 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Sends a magic packet from any machine on the home network. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | On the always-on device: writes the config with a fresh secret and prints the pairing link and QR. |
| `relay serve` | Runs the relay (binds to the Tailscale address; `--lan` only if you really want the home network). |
| `relay status` | Shows the config and the pairing link again. |
| `relay rotate` | Lost phone: replaces only the secret, prints the new pairing link and QR. |

## One-time steps you do yourself
1. **BIOS/UEFI:** turn on *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; turn off *ErP* / *EuP* / *Deep Sleep*.
2. **Cable:** wake over Wi-Fi rarely works; use the wired network card.
3. **Tailscale** on the PC and on your phone/laptop, same account (a security key or 2FA is a good idea).
4. **Router or relay:** if your router's app has Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), add the MAC that `doctor` prints. Provider cable boxes usually have none: run the relay on an always-on
   device (Android: Termux + `pkg install python`; Raspberry Pi: python3 is preinstalled).
5. **Remote Desktop app:** *Windows App* (Android, iOS, macOS) or `mstsc` on Windows, address = the PC's Tailscale name.
   Remote Desktop needs Windows Pro/Enterprise on the PC.

## Running the relay on an always-on device
Install Tailscale on that device first, sign in with the same account, then run `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` once and scan the QR / open the link on your phone. `relay serve` listens only on the
device's Tailscale address (or loopback); without `--lan` any other `--bind` address is refused. If the `tailscale`
command is missing (Android), the address is found by asking the system which source address it would use for
Tailscale's `100.100.100.100`; that source address is accepted only if a TCP connect to `100.100.100.100:53` (Tailscale's own resolver, answering only inside your tailnet) succeeds within 1 s, so a mobile carrier's 100.64/10 address is never taken for Tailscale. Otherwise pass `--bind <your Tailscale IPv4>`. IPv6 addresses are refused (IPv4 only). Each connection must deliver its request within 10 s, and one client address may hold at most 12 connections (32 in total).

**Android phone (Termux).** Install the *Tailscale* app from Google Play and sign in (keep its VPN on), install
*Termux* (and *Termux:Boot*) from F-Droid, then:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` keeps Android from putting Termux to sleep (also switch off battery optimisation for Termux and
Tailscale). To start it after a reboot, create `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
The relay waits for Tailscale after boot (`--wait-tailscale 120` retries the address lookup every 5 s for up to 120 s); if it still exits, the loop starts it again after 30 s. Then run `chmod +x ~/.termux/boot/vobank-wake`; open Termux:Boot once so Android allows it.

**Raspberry Pi / any Linux (systemd user service).** After `relay init`, create `~/.config/systemd/user/vobank-wake.service`:
```
[Unit]
Description=vobank-wake relay
After=network-online.target tailscaled.service

[Service]
WorkingDirectory=%h/vobank-wake
ExecStart=/usr/bin/python3 -m vobank_wake relay serve --wait-tailscale 120
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```
then `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` and, so it runs without a login,
`sudo loginctl enable-linger $USER`. Logs: `journalctl --user -u vobank-wake`. If Tailscale comes up after the relay
(the relay waits up to 120 s for it, then exits), `Restart=on-failure` starts it again.

**Lost the phone?** First remove it from your tailnet (Tailscale admin console, Machines, the phone, Remove: https://login.tailscale.com/admin/machines). Then run `python -m vobank_wake relay rotate` on the relay device (it replaces only the secret and keeps port, PC and the rest): the old pairing stops working at once (the running relay re-reads its config on the next request, no restart); pair the new phone with the new QR. If the phone had the Windows password saved in the Remote Desktop app, change that password too.

If a request fails with *the relay has just started*, the page waits a few seconds and tries again by itself.

## Security
- Nothing is opened to the internet: the relay listens on its Tailscale address; Remote Desktop only from Tailscale.
- The relay can do two things: send a magic packet and say whether the PC is up. Requests are signed (the secret never
  travels), replays are refused, wakes are rate-limited (6 per 10 minutes) and logged.
- Setup never touches passwords, accounts or BitLocker and never turns the firewall off; the firewall check flags the rules that can let Remote Desktop in (inbound, enabled, Allow rules that can reach TCP/UDP 3389, read from the active policy store), not every open port; `undo` restores every value it recorded (a step it has to skip is named in its output). Its record lives in the registry under HKLM (administrators only), and every value is checked against an allowlist before use.
- Limit: the elevated command runs Python and the plugin from folders you can write to, so a non-admin process that can change those files could change what runs elevated; the HKLM record protects the undo data, not the code. For a stronger setup, install Python for all users and the plugin to a folder only administrators can write.
- Your Windows password is typed into the Remote Desktop app only; this tool never sees or stores it.

## Tests
`python -m unittest discover -s tests -q`

License: MIT.
