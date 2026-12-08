# Wake — den PC von überall einschalten und weiterarbeiten

[English](README.md) | [**Deutsch**](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Website:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/de/index.html) — alle Vobank-Plugins für Claude Code an einem Ort

Dein PC ist aus und du bist nicht zu Hause. Tippe auf dem Handy auf **PC einschalten**, warte, bis *online* erscheint,
verbinde dich per Remote Desktop, gib dein Windows-Passwort ein — und Visual Studio ist schon mit deinem Projekt geöffnet.

Teil der [Vobank](https://github.com/Vobank)-Familie von Claude-Code-Plugins. Funktioniert eigenständig; die
[Autopilot-Handy-App](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) kann den Button ebenfalls anzeigen.
Reine Python-Standardbibliothek, keine Konten und keine Cloud von uns.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Was es macht
- Schaltet deinen PC per Handy mit einem Button ein; danach verbindest du dich per Remote Desktop und dein Projekt öffnet sich.
- Funktioniert mit einem Always-on-Gerät zu Hause (Wake-on-LAN deines Routers oder ein winziges Relay) oder mit jedem Router über Sleep + Check-in.
- Remote Desktop ist nur über Tailscale erreichbar; nichts wird ins Internet geöffnet.
- `doctor` prüft den PC, `setup` bereitet ihn vor und `undo` stellt alles wieder her.

## Voraussetzungen
Windows-PC (Pro/Enterprise für Remote Desktop), Tailscale auf PC und Handy, Python 3.9+; keine Konten und keine Cloud von uns.

## Installation
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Führe danach `/wake:setup` in Claude Code aus. Weitere Installationswege (eigenständiges Plugin, ohne Claude Code): siehe den [Guide](docs/guide.md#install) (Englisch).

## Benutzung
| Befehl | Was er macht |
|---|---|
| `doctor` | Nur lesende Prüfung des PCs, mit einer Lösung für jedes Problem |
| `setup --project <folder>` | Bereitet den PC vor (fragt vor jeder Änderung); `undo` macht es rückgängig |
| `wake --mac <MAC>` | Sendet ein Magic Packet aus dem Heimnetz |
| `relay init` / `serve` | Richtet das Relay auf einem Always-on-Gerät ein und startet es |
| `checkin enable` | Sleep + Check-in-Modus für jeden Router |

## Dokumentation
- [Guide: alles im Detail](docs/guide.md) (Englisch)
- [Router](docs/routers.md)
- [Architektur](docs/architecture.md)
- [Sicherheitsrichtlinie](SECURITY.md)

Lizenz: MIT.
