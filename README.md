# Wake — turn your PC on from anywhere and keep working

[**English**](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Website:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/en/index.html) — all Vobank plugins for Claude Code in one place

Your PC is off and you are not at home. Press **Turn on PC** on your phone, wait until it says *up*, connect with
Remote Desktop, type your Windows password — and Visual Studio is already open with your project.

Part of the [Vobank](https://github.com/Vobank) family of Claude Code plugins. Works on its own; the
[autopilot phone app](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) can show the button too.
Pure Python standard library, no accounts or cloud of ours.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## What it does
- Turns your PC on from your phone with one button, then you connect with Remote Desktop and your project opens.
- Works with an always-on device at home (your router's Wake-on-LAN or a tiny relay), or with any router via Sleep + check-in.
- Remote Desktop is reachable only through Tailscale; nothing is opened to the internet.
- `doctor` checks the PC, `setup` prepares it and `undo` puts everything back.

## Requirements
Windows PC (Pro/Enterprise for Remote Desktop), Tailscale on the PC and your phone, Python 3.9+; no accounts or cloud of ours.

## Install
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Then run `/wake:setup` in Claude Code. Other ways to install (standalone plugin, without Claude Code): see the [guide](docs/guide.md#install).

## Use
| Command | What it does |
|---|---|
| `doctor` | Read-only check of the PC, with a fix for each problem |
| `setup --project <folder>` | Prepares the PC (asks before each change); `undo` reverts it |
| `wake --mac <MAC>` | Sends a magic packet from the home network |
| `relay init` / `serve` | Sets up and runs the relay on an always-on device |
| `checkin enable` | Sleep + check-in mode for any router |

## Documentation
- [Guide: everything in detail](docs/guide.md)
- [Routers](docs/routers.md)
- [Architecture](docs/architecture.md)
- [Security policy](SECURITY.md)

License: MIT.
