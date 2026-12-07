# Changelog

## [Unreleased]

- Web page: Italian (13 languages).
- Web page: warm look shared with the autopilot phone app (ivory or warm charcoal, clay button, serif heading).

## 0.1.0 - 2026-12-05

First version.

- `doctor`, `setup`, `undo` for the Windows PC; `wake`, `relay init|rotate|serve|status` for the always-on device.
- Check-in mode for homes without an always-on device or a router with Wake-on-LAN: the PC sleeps (S3), a per-user
  scheduled task wakes it every N minutes to read a private ntfy.sh topic, and the phone's home-screen button publishes
  the wake word; on a match the PC holds itself awake (`checkin enable|run|status|release|disable|test`). A hold ends on
  time, on `checkin release`/`disable`, or when the user puts the PC to sleep (then it checks again at once); presses
  made while the PC was already awake never wake it later; ages use ntfy's clock.
- Hardened by 41 strict review rounds: no path from user-writable data to an elevated action; checks never undo
  rotate/disable; disk, network and clock failures are logged and never replay a press; `checkin test` tolerates a
  batching ntfy server.
- Firewall: our rule allows TCP 3389 only from 100.64.0.0/10 and only on the `Tailscale` network adapter. Setup refuses
  the Remote Desktop and firewall steps while that adapter does not exist, and stops without changes when the firewall
  cannot be read. The audit counts only rules that can actually reach Remote Desktop (inbound, enabled, Allow, not
  owner-scoped or package rules, Program Any/svchost (not System), Service Any/TermService, LocalPort naming 3389 as a port,
  range or list, or Any; read from the ActiveStore so GPO/MDM rules count; it flags rules that can let Remote Desktop
  in, not every open port), so stock Windows 11 rules (Store, Windows Security,
  Start ...) no longer fail it; a rule bound to the Tailscale adapter is fine and a rule with missing filters is only
  a warning. Stock and other rules are judged the same way: setup turns the stock Remote Desktop rules off (the Tailscale-only rule replaces them),
  and any rule that still certainly lets 3389 in from outside Tailscale (any profile) is a doctor FAIL and blocks the
  Remote Desktop step. The same read checks the firewall profiles: one that is off or allows inbound by default
  fails doctor and blocks that step (`NotConfigured` is fine). Doctor says the firewall needs an administrator prompt only when reading it was
  denied.
- PowerShell values are quoted with every single-quote character (U+0027, U+2018, U+2019, U+201A, U+201B) doubled.
- The undo record is one REG_SZ JSON value, `HKLM\SOFTWARE\Vobank\vobank-wake` `undo` (only administrators can
  write there; no file, no `C:\ProgramData` folder a user could pre-create or turn into a junction). It is written
  before any change, the first recorded value wins, every value is checked against an allowlist, and undo renames it
  to `undo-done-<timestamp>`. `undo` validates step by step: a stale step (renamed adapter ...) is skipped with a
  warning, the rest is restored, exit code 1; `undo --dry-run` only reads HKLM.
- A setting that cannot be read before setup is recorded as unknown and left unchanged; an unsupported or unknown
  recorded value is skipped with a warning on undo instead of failing it.
- The elevated command printed for non-admin runs changes into the plugin folder itself (an elevated cmd ignores
  `-WorkingDirectory` and starts in System32): `cd /d "<root>" && "<python>" "-E" ...` with every argument
  double-quoted (paths with `&`, spaces, apostrophes are safe; a `"` or `%` in a path is refused), as a
  `Start-Process -Verb RunAs ... -ArgumentList '/d', '/v:off', '/k', '...'` line and as a manual cmd line; a relative `--project` is resolved against the caller's folder
  (`VOBANK_WAKE_CWD`, set by both launchers) and must exist.
- Relay: binds only to Tailscale (100.64.0.0/10) or loopback without `--lan`; finds the Tailscale address without the
  CLI (Termux) and accepts it only when 100.100.100.100:53 answers a TCP connect within 1 s (not a carrier CGNAT
  address); `--bind` with an IPv6 address is refused; the "relay just started" text exists in all 12 languages; the pairing link uses the real address; answers `just_started` (503) like autopilot-remote and the page
  retries; the first wake packet is sent before replying (502 `{"sent": false}` on failure, failures logged); at most
  32 connections, 12 per client address (extra ones wait 2 s for a slot), a 5 s read timeout and a 10 s overall deadline per connection (slowloris).
- `undo` restores every value it recorded; skipped or unknown steps are named in its output. Setup refuses to run over an unreadable or invalid undo record instead of overwriting it.
- Setup refuses the Remote Desktop step while another enabled inbound rule can let 3389 in from outside Tailscale
  (not our rule, not bound to the Tailscale adapter or to Tailscale local addresses, not remote-limited to Tailscale);
  it prints each rule with the exact `Disable-NetFirewallRule` / `Set-NetFirewallRule -RemoteAddress` command; the other
  steps still run. The audit reads the LocalAddress filter (Tailscale's own `Tailscale-In` is fine) and a rule with
  Program `System` no longer counts (it cannot reach the svchost/TermService listener). `tools/dump-firewall.ps1`
  dumps the audited fields (read-only, ActiveStore) to a JSON file for use as a fixture.
- The undo record is merged per value (registry value, adapter, device, firewall rule): the first known value wins,
  an `unknown` one is replaced by a later known one, new items are added; undo restores per item. The merged record
  is validated before it is written. The logon-entry allowlist accepts exactly what setup writes (bare `code`,
  `code.cmd`); a value equal to ours is treated as ours (undo deletes it), any other value that cannot be restored is
  recorded as unknown and left alone instead of making setup refuse.
- Setup prints which account gets the sign-in entry and skips it when the elevated account differs from the one in
  `--for-user` (added to the elevated command that setup and doctor print, captured before elevation); the launchers
  no longer export it; both undo records keep the Run value they wrote and undo leaves an entry that no longer
  equals it, with a warning; `setup --project P --logon-only` / `undo --logon-only` need no
  administrator and keep a separate minimal record (the old Run value and the value setup wrote, `wrote`) in HKCU `logon-undo`; setup re-reads
  the firewall before turning RDP on and refuses while a rule can still let 3389 in from outside Tailscale.
- `relay rotate` replaces only the secret (atomic write, everything else kept) for a lost phone; `init --force` keeps
  every field not given and needs `--mac` only without a config; a reload clears nonces only when the secret changes.
- Docs: relay on Termux and on Linux (systemd --user), `docs/routers.md`.
