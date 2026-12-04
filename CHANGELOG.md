# Changelog

## 0.1.0 - Unreleased

First version.

- `doctor`, `setup`, `undo` for the Windows PC; `wake`, `relay init|serve|status` for the always-on device.
- Firewall: our rule allows TCP 3389 only from 100.64.0.0/10 and only on the `Tailscale` network adapter. Setup refuses
  the Remote Desktop and firewall steps while that adapter does not exist, and stops without changes when the firewall
  cannot be read. The audit covers every enabled inbound allow rule that can reach 3389 (TCP and UDP, port Any, ranges,
  lists, the stock `RemoteDesktop-*` rules including UDP); setup closes the Public profile of the stock rules, doctor
  reports any other rule that lets 3389 in from outside Tailscale. Without administrator rights doctor says the
  firewall was not checked and prints the elevated command.
- PowerShell values are quoted with every single-quote character (U+0027, U+2018, U+2019, U+201A, U+201B) doubled.
- `undo.json` lives in `%ProgramData%\vobank-wake` (administrators/SYSTEM can write, set with `icacls`), every value
  read from it is checked against an allowlist, adapter names must exist; invalid records are refused.
- A setting that cannot be read before setup is recorded as unknown and left unchanged; an unsupported or unknown
  recorded value is skipped with a warning on undo instead of failing it.
- The elevated command printed for non-admin runs is a working `Start-Process -Verb RunAs` line with the plugin folder
  as working directory and a manual alternative; a relative `--project` is resolved against the caller's folder
  (`VOBANK_WAKE_CWD`, set by both launchers) and must exist.
- Relay: binds only to Tailscale (100.64.0.0/10) or loopback without `--lan`; finds the Tailscale address without the
  CLI (Termux); the pairing link uses the real address; answers `just_started` (503) like autopilot-remote and the page
  retries; the first wake packet is sent before replying (502 `{"sent": false}` on failure, failures logged); at most
  16 connections and a 5 s read timeout.
- Docs: relay on Termux and on Linux (systemd --user), `docs/routers.md`.
