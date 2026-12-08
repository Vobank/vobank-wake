# Wake — allumez votre PC de n'importe où et continuez à travailler

[English](README.md) | [Deutsch](README.de.md) | [**Français**](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Site web :** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/fr/index.html) — tous les plugins Vobank pour Claude Code au même endroit

Votre PC est éteint et vous n'êtes pas chez vous. Appuyez sur **Allumer le PC** sur votre téléphone, attendez que s'affiche *en ligne*,
connectez-vous avec le Bureau à distance, saisissez votre mot de passe Windows — et Visual Studio est déjà ouvert avec votre projet.

Fait partie de la famille [Vobank](https://github.com/Vobank) de plugins pour Claude Code. Fonctionne seul ; l'
[application mobile d'autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) peut aussi afficher le bouton.
Bibliothèque standard Python uniquement, sans compte ni cloud de notre part.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Ce que ça fait
- Allume votre PC depuis votre téléphone d'un simple bouton ; vous vous connectez ensuite avec le Bureau à distance et votre projet s'ouvre.
- Fonctionne avec un appareil toujours allumé chez vous (le Wake-on-LAN de votre routeur ou un petit relais), ou avec n'importe quel routeur via Veille + check-in.
- Le Bureau à distance n'est accessible que via Tailscale ; rien n'est ouvert sur Internet.
- `doctor` vérifie le PC, `setup` le prépare et `undo` remet tout en place.

## Prérequis
PC Windows (Pro/Enterprise pour le Bureau à distance), Tailscale sur le PC et sur votre téléphone, Python 3.9+ ; sans compte ni cloud de notre part.

## Installation
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Lancez ensuite `/wake:setup` dans Claude Code. Autres façons d'installer (plugin autonome, sans Claude Code) : voir le [guide](docs/guide.md#install) (en anglais).

## Utilisation
| Commande | Ce qu'elle fait |
|---|---|
| `doctor` | Vérification en lecture seule du PC, avec un correctif pour chaque problème |
| `setup --project <folder>` | Prépare le PC (demande avant chaque modification) ; `undo` l'annule |
| `wake --mac <MAC>` | Envoie un paquet magique depuis le réseau domestique |
| `relay init` / `serve` | Configure et lance le relais sur un appareil toujours allumé |
| `checkin enable` | Mode Veille + check-in pour n'importe quel routeur |

## Documentation
- [Guide : tout en détail](docs/guide.md) (en anglais)
- [Routeurs](docs/routers.md)
- [Architecture](docs/architecture.md)
- [Politique de sécurité](SECURITY.md)

Licence : MIT.
