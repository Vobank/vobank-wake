# vobank-wake — architecture

**Goal (the user's words, 04.12):** the PC is off and you are away. You press a button, the PC turns on, you type your
Windows password, Visual Studio opens with the project and you go on working. A separate program of the Vobank
family, which the autopilot phone app (autopilot-remote) can use as an optional extra.

## Facts that shape it
- A powered-off PC wakes only on a Wake-on-LAN *magic packet* that arrives **inside the home network** (a UDP
  broadcast with the MAC address repeated 16 times). Routers do not forward broadcasts from the internet. So something
  at home that is always on must send it: the router itself (many have a WOL button in their app or web UI) or a small
  always-on device (an old Android phone with Termux, a Raspberry Pi, a NAS, a TV box) running our **relay**.
- WOL from full shutdown (S5) needs: the NIC set to wake on magic packet, "Wake on LAN"/"Power on by PCI-E" enabled
  and ErP disabled in the BIOS, and Windows *fast startup* off (with it, many boards keep the NIC unarmed after a
  shutdown). It works reliably over Ethernet, rarely over Wi-Fi.
- Remote work: Windows' own Remote Desktop (RDP, Windows Pro) through **Tailscale** (a free private network between the
  user's devices; its sign-in can require a security key). RDP is **never** exposed to the internet: the firewall
  allows TCP 3389 only from the Tailscale range 100.64.0.0/10. The Windows password is typed into the RDP client
  ("Windows App" on Android/iOS/macOS, mstsc on Windows); we never see or store it.
- After sign-in, a logon entry opens Visual Studio with the project (and the autopilot phone server already has
  `--autostart on`).

## Parts
```
phone / laptop ── Tailscale ──► relay (always-on device at home) ── magic packet (LAN broadcast) ──► PC
      │                              ▲  GET /status: is the PC up? (TCP connect to PC:3389)          │
      └──────────── RDP over Tailscale (password typed by the user) ─────────────────────────────────┘
```
1. `vobank_wake/magic.py` — build and send a magic packet (UDP, broadcast 255.255.255.255 and/or a subnet broadcast,
   ports 9 and 7); MAC parsing (`aa:bb:..`, `aa-bb-..`, `aabb...`), validation. Pure stdlib.
2. `vobank_wake/pcsetup.py` (Windows) — `doctor` (read-only), `setup` and `undo`:
   - doctor checks and explains, each with a one-line fix: the wired NIC and its MAC/IP; NIC "Wake on Magic Packet" and
     power management "allow this device to wake the computer" (`powercfg /devicequery wake_armed`); fast startup
     (`HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power\HiberbootEnabled`); RDP on (`fDenyTSConnections`)
     with NLA (`...\WinStations\RDP-Tcp\UserAuthentication=1`); firewall: no rule lets 3389 in from anywhere but
     100.64.0.0/10 (and the stock "Remote Desktop" rules are off); Tailscale installed and up
     (`tailscale ip -4`); the logon entry for Visual Studio; BIOS items it cannot read are listed as manual steps.
   - setup (needs an elevated prompt; refuses otherwise with the exact command to run): saves every value it changes as one REG_SZ JSON value
     `HKLM\SOFTWARE\Vobank\vobank-wake` `undo` (administrators only can create or write there, so a non-admin cannot
     plant or redirect it, unlike a folder under `C:\ProgramData`; first recorded value wins; every value read back is
     checked against an allowlist) BEFORE changing it, then enables wake on the wired NIC, turns fast startup
     off, turns RDP on with NLA, adds the firewall rule "vobank-wake RDP via Tailscale" (TCP 3389, remote
     100.64.0.0/10, `-InterfaceAlias Tailscale`, profiles any; the RDP and firewall steps are refused while no
     `Tailscale` adapter exists) and turns the enabled stock RDP rules (TCP and UDP) off, writes the logon entry
     (HKCU Run "vobank-wake-open" → `devenv.exe "<solution or folder>"`, found via vswhere; or VS Code `code <folder>`).
     `--dry-run` prints every command without running it. Each step is idempotent.
   - A value that cannot be read is recorded as unknown and left unchanged; setup stops without changes when the
     firewall cannot be read. undo restores every value the record holds (skipped or unknown ones are named in its output), validated step by step (an unknown or unsupported
     value, or a stale step such as a renamed adapter, is skipped with a warning, the rest is restored, exit code 1),
     removes our firewall rule, and touches the Run entry only when its record wrote it and the entry is unchanged since, then renames the value to `undo-done-<timestamp>`. `undo --dry-run` reads the HKLM record only and writes nothing.
   - `setup --logon-only` / `undo --logon-only` (no administrator) use a SEPARATE minimal record, because HKCU is
     writable by the user: `HKCU\Software\Vobank\vobank-wake` value `logon-undo` holding only
     `{"run_entry": {"value": <old Run value>, "wrote": <value setup wrote>}}`. `undo --logon-only` reads only that value, refuses any other key
     (nothing changed), validates the old value against the Run allowlist and its operations can touch only the HKCU
     Run entry `vobank-wake-open`; it never reads the HKLM record, and the full `undo` never reads HKCU.
   - Firewall rules are judged one way, by `reach()`, whether they are stock `RemoteDesktop-*` rules or someone else's.
     Setup turns the enabled stock rules off (the Tailscale-only rule replaces them; undo turns them back on with
     their old profiles). After that, any rule that still reaches 3389 from outside Tailscale, on any profile (Domain and Private included),
     blocks the RDP step; setup re-reads the firewall (ActiveStore, so Group Policy copies count) to check, and doctor
     reports the same rules as FAIL.
   - The same read lists the firewall profiles (`Get-NetFirewallProfile -PolicyStore ActiveStore`). Doctor FAILs and
     setup refuses the RDP step when a profile has Enabled=False or DefaultInboundAction=Allow (the message names
     the profile and the fix, `Set-NetFirewallProfile -Profile <name> -Enabled True -DefaultInboundAction Block`);
     `NotConfigured` means the Windows default (on, inbound blocked) and is fine.
   - The sign-in entry belongs to the account that started setup. The elevated command printed by `setup` and `doctor`
     carries `--for-user "<DOMAIN\user>"`, captured before elevation; if the elevated account differs, the entry is
     skipped with a message to run `setup --logon-only --project ...` without elevation. Without `--for-user` (an admin
     terminal opened by hand) setup proceeds and prints the account.
   - Both undo records store the Run value they WROTE next to the old one; undo restores the old value only while the
     entry still equals what that record wrote, otherwise it leaves the entry alone and warns (so two records, undone
     in either order, end with the original entry or an entry left with a warning, never a silent wrong value).
   - The elevated command printed for non-admin runs changes folder itself (an elevated cmd starts in System32):
     `cd /d "<root>" && "<python>" "-E" ... ` with every argument double-quoted; a path with `"` or `%` is refused.
   - The firewall audit counts only rules that can reach Remote Desktop: inbound, enabled, Allow, not owner-scoped
     (Owner SID) and not package rules, Program Any/svchost (not System), Service Any/TermService, LocalPort naming 3389 or Any (a rule tied to a specific other program or service is not counted); read from the
     ActiveStore (also GPO/MDM rules). It flags rules that can let Remote Desktop in, not every open port. A rule on the Tailscale adapter is fine; a rule whose filters are missing is
     "unknown" (warn). Only a rule that certainly reaches 3389 from outside Tailscale is a FAIL.
   - All system commands go through one runner (`_run(argv)`), so tests replace it with a fake and assert the argv.
3. `vobank_wake/relay.py` — the always-on helper (Linux, Termux, macOS, Windows; stdlib only):
   - `relay init --mac <PC MAC> [--pc-host <tailscale name or IP>] [--broadcast <addr>]` writes the config
     `~/.config/vobank-wake/relay.json` (0600) with a fresh 32-byte secret, prints a pairing link + QR (text QR, as
     autopilot-remote does) for the phone.
   - `relay serve [--bind <addr>] [--port 8765]`: binds to the Tailscale address by default (without `--lan` only 100.64.0.0/10 or
     loopback is accepted; 0.0.0.0, LAN addresses and names are refused). The address comes from `tailscale ip -4`, else
     from `connect()` on a UDP socket to 100.100.100.100:53 (Termux has no CLI), accepted only when a TCP connect to
     100.100.100.100:53 succeeds within 1 s (a carrier CGNAT address is also in 100.64/10). IPv6 `--bind` is refused.
     At most 32 connections in total and 12 per client address; an extra one waits up to 2 s for a slot (at most 64 waiting in total, 4 per address; more are closed at once), then is closed; each connection has a 10 s overall deadline (slowloris). `--wait-tailscale <s>` retries the address lookup every 5 s for up to s seconds (default 0). The running relay re-reads the config when its mtime/size change; an unusable file means every request is refused (fail closed), so `relay rotate` (new secret, everything else kept; the config is written atomically) revokes a lost phone at once; a reload clears the nonce memory only when the secret changed. Endpoints: `GET /` the small web page (button "Turn on PC", status, "Connect" =
     `rdp://full%20address=s:<pc>` link, built from the configured PC host), `GET /api/status` → `{"pc":"up|down","since":…}` (TCP connect to
     PC:3389 with 1.5 s timeout, cached 3 s), `POST /api/wake` → sends 3 magic packets 1 s apart, returns
     `{"sent":true}`; rate limit 6 wakes / 10 min; every request signed exactly like autopilot-remote (HMAC-SHA256
     over timestamp, nonce, method, path, body hash; nonces remembered 10 min; clock window: a request dated up to 120 s before the relay's clock is accepted, one dated more than 10 s ahead is refused, and so is one dated before the relay started (+10 s)) — reuse its `sign.js`
     and the server-side check algorithm (copy, credited). Log of wakes (time, client address) in
     `~/.local/state/vobank-wake/wake.log`. Never runs commands from requests; no shell.
   - The web page is in 13 languages (en ru de es fr it ja ko pl pt-BR tr uk zh-CN), dark/light like autopilot-remote.
4. `vobank_wake/__main__.py` — CLI: `python -m vobank_wake {doctor,setup,undo,wake,relay}`; `wake --mac … [--broadcast
   …]` sends a packet from any machine on the LAN (and is what router-less users can run from an always-on PC).
5. Router path (no relay): `docs/routers.md` gives honest pointers per common router (FRITZ!Box, Keenetic, ASUS,
   TP-Link, MikroTik, OpenWrt) to where its WOL feature usually is, without exact menu paths; `doctor` prints the MAC to enter there. ISP cable boxes (Vodafone/UPC Connect Box …) usually have no
   WOL → relay.
6. Plugin: `.claude-plugin/plugin.json` (name `wake`), skill `/wake:setup` (guides the user through doctor → setup →
   BIOS → Tailscale → relay/router → test, asks before every system change), launcher `launcher/vobank-wake(.cmd)`.
7. Integration with autopilot-remote (optional): the Android app's "can't reach the computer" screen and the PWA's
   settings get a "Turn on PC" entry when a relay link is saved (scan the relay's pairing QR). The phone page itself is
   served by the PC, so the button lives in the APK's local page / a saved link to the relay page — nothing depends on
   the PC being up.

## Check-in mode (no device at home)
For a PC that sleeps (S3/S0ix) instead of shutting down; `vobank_wake/checkin.py`, stdlib only.
- `checkin enable` writes `%LOCALAPPDATA%\vobank-wake\checkin.json` (server, topic `vw-`+24 random bytes urlsafe,
  wake word, every, stay, last message id/time, last check/wake) and creates a per-user Task Scheduler task with
  `<System32>\schtasks.exe /Create /XML` (XML generated here: TimeTrigger repeating every N min, `WakeToRun`, battery
  flags off, `IgnoreNew`, InteractiveToken + LeastPrivilege: only while the user is logged on, no password, no admin).
  Command: `<python(w)> -E -s -m vobank_wake checkin run`, working dir = plugin folder, all paths absolute.
  ExecutionTimeLimit is a fixed 24 h (not 5 min): the process itself holds the PC awake after a wake (one run may hold
  several times after sleeps; its holds share 22 h), and a shorter limit would kill it; `IgnoreNew` skips the
  repetitions that fall inside the hold.
- `checkin run`: GET `<server>/<topic>/json?poll=1&since=<last id | (2 x every + wake_grace) m>` (https only, 10 s timeout, TLS verified, no
  redirect to http, 256 KiB cap, retries for ~45 s while the network comes up). A message whose text equals the word
  exactly and that is not the handled one nor older than it wakes: `last_id` is saved first, an ack "PC is awake" is
  posted, `SetThreadExecutionState(ES_CONTINUOUS|ES_SYSTEM_REQUIRED)` is held for `stay` hours, then released. When a
  hold ends (stay over, release, sleep) the baseline moves to that moment (on the server clock: the poll's HTTP `Date` plus the
  monotonic time since, so a PC clock correction during the hold does not move it):
  presses made while the PC was already awake never wake it again later. No
  match: exit at once, Windows returns the PC to sleep after its unattended timeout (~2 min).
- Hold lifecycle: `enable` polls once to record the mailbox baseline (failure: `baseline_time = now`, `baseline_source: "pc"`; the first good poll moves it onto the server's clock by the
  measured offset (HTTP `Date` minus the PC clock), minus 60 s, and sets `"server"`; messages below the baseline are logged "ignored: older than the baseline"). A wake older
  than 2 x `every` + `wake_grace` (15) min is dropped but marked seen; its age uses the poll response's HTTP `Date`
  (PC clock if absent). The hold loop steps 5 s; each step checks the stop
  file (`checkin release` / `disable` create it; no process killing) and sleep: Windows `GetTickCount64` minus
  `QueryUnbiasedInterruptTime` growing > 5 s = the PC slept (immune to clock corrections; elsewhere wall vs monotonic,
  jump > 90 s): release, then check the mailbox once more at once (the trigger that woke the PC was
  skipped while this run held: IgnoreNew), so a press made during that sleep is answered without another interval. One
  task run may hold several times this way; the task limit is a fixed 24 h and the holds of one run share 22 h. Check-in targets S3 sleep: with Modern Standby (S0ix) the unbiased clock may keep
  counting, so the hold may miss a sleep (doctor warns; use `checkin release` first). `hold_info` also checks the
  holder pid is alive (`_pid_alive`) and has the recorded creation time (`ctime`, `_proc_start`; pid reuse); a dead one shows
  "none (the last holder ended)". All output streams use errors="replace" (piped cp1252). `checkin-hold.json` holds pid/start/end/ctime (a dead holder's record is removed when noticed). The poll reads the answer
  line by line up to 256 KiB, keeps complete lines, advances `since` to the last one and logs "truncated".
  `checkin.json` is validated field by field on load; `run` logs a bad file to checkin.log.
- `disabled` (bool in `checkin.json`): `disable` (without `--forget`) deletes the task and sets it; `enable` clears it;
  `run` logs "disabled" and exits 0 (a poll in progress does not hold); `test` refuses (exit 2, publishes nothing);
  `status` shows "disabled (run `checkin enable` ...)"; `doctor` reports "ok: disabled by the user" instead of a missing-task FAIL.
  `save_config` writes a unique temp file (`checkin.json.<pid>.<random>.tmp`, same folder, atomic `os.replace`), removes
  it on failure and raises `CheckinError`; at a hold's end (retry once after 1 s) and in `test` a failed save is logged
  ("could not move the floor: ...") and does not crash.
- `doctor` adds `checkin_*` checks (task + WakeToRun, Sleep-after `STANDBYIDLE` AC != 0, `UNATTENDSLEEP` if readable,
  `powercfg /q SCHEME_CURRENT SUB_SLEEP RTCWAKE` AC = 1,
  `powercfg /a` has S3 or S0 low power idle, hibernate-after on AC) when check-in is configured or with `--checkin`.
- Threat model: the topic is the secret and only wakes the PC; RDP still needs Tailscale and the Windows password.
  ntfy.sh sees the topic and the polling (self-host with `--server`). Seams for tests: `_run`, `_http_get`,
  `_http_post`, `_set_execution_state`, `_sleep`, `_monotonic`, `_now`, `_awake_clocks`, `_pid_alive`, `_proc_start`, `data_dir`.

## Security
- No open ports to the internet anywhere: the relay binds to Tailscale; RDP only from Tailscale.
- The relay can only send a magic packet and report up/down: the worst a stolen phone does is turn the PC on.
  Requests are signed (no token on the wire), replayed requests rejected, wakes rate-limited and logged.
- setup changes system settings only after the user's explicit yes, with an exact undo; it never touches passwords,
  accounts or BitLocker; it never disables the firewall, only adds one narrow rule.
- Elevated code starts system tools only by absolute paths from Windows' known folders (`vobank_wake/winpaths.py`:
  `GetSystemDirectoryW`, `SHGetKnownFolderPath`), never through PATH or environment variables such as
  `ProgramFiles(x86)` (user-writable via HKCU\Environment); children get a cleaned environment. Tailscale and vswhere
  only from their standard folders; devenv must lie under Program Files; VS Code only from standard install paths.
- Limit: the elevated command runs Python and the plugin from folders the user can write to, so a non-admin process
  that can change those files could change what runs elevated. The HKLM record protects the undo data, not the code.
  For a stronger setup, install Python for all users and the plugin to a folder only administrators can write.

## Tests
unittest, stdlib: magic packet bytes; MAC parsing; signing vectors shared with autopilot-remote; relay endpoints over a
real local socket (wake sends to a fake UDP listener; status against a fake TCP listener); rate limit; replay; bind
refusal; pcsetup with a fake runner and fake registry (argv for every step, undo record written first, idempotence, dry-run, non-admin
refusal); doctor parsing of real command outputs (fixtures).
