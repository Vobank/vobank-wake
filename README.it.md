# Wake — accendi il PC da ovunque e continua a lavorare

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [**Italiano**](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Sito web:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/it/index.html) — tutti i plugin Vobank per Claude Code in un unico posto

Il tuo PC è spento e non sei a casa. Premi **Accendi il PC** sul telefono, aspetta che compaia *online*,
connettiti con Desktop remoto, digita la password di Windows — e Visual Studio è già aperto con il tuo progetto.

Fa parte della famiglia [Vobank](https://github.com/Vobank) di plugin per Claude Code. Funziona da solo; anche l'
[app per telefono di autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) può mostrare il pulsante.
Solo libreria standard di Python, nessun account né cloud nostro.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Cosa fa
- Accende il PC dal telefono con un solo pulsante; poi ti connetti con Desktop remoto e il progetto si apre.
- Funziona con un dispositivo sempre acceso a casa (il Wake-on-LAN del router o un piccolo relay), oppure con qualsiasi router tramite Sospensione + check-in.
- Desktop remoto è raggiungibile solo tramite Tailscale; nulla viene aperto su Internet.
- `doctor` controlla il PC, `setup` lo prepara e `undo` rimette tutto a posto.

## Requisiti
PC Windows (Pro/Enterprise per Desktop remoto), Tailscale sul PC e sul telefono, Python 3.9+; nessun account né cloud nostro.

## Installazione
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Poi esegui `/wake:setup` in Claude Code. Altri modi di installare (plugin autonomo, senza Claude Code): vedi la [guida](docs/guide.md#install) (in inglese).

## Uso
| Comando | Cosa fa |
|---|---|
| `doctor` | Controllo in sola lettura del PC, con una soluzione per ogni problema |
| `setup --project <folder>` | Prepara il PC (chiede prima di ogni modifica); `undo` lo ripristina |
| `wake --mac <MAC>` | Invia un magic packet dalla rete domestica |
| `relay init` / `serve` | Configura e avvia il relay su un dispositivo sempre acceso |
| `checkin enable` | Modalità Sospensione + check-in per qualsiasi router |

## Documentazione
- [Guida: tutto nei dettagli](docs/guide.md) (in inglese)
- [Router](docs/routers.md)
- [Architettura](docs/architecture.md)
- [Politica di sicurezza](SECURITY.md)

Licenza: MIT.
