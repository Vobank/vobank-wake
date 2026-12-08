# Wake — włącz komputer z dowolnego miejsca i pracuj dalej

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [**Polski**](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Strona:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/pl/index.html) — wszystkie wtyczki Vobank dla Claude Code w jednym miejscu

Twój komputer jest wyłączony, a ciebie nie ma w domu. Naciśnij w telefonie **Włącz komputer**, poczekaj, aż pojawi się *online*,
połącz się przez Pulpit zdalny, wpisz hasło do Windows — a Visual Studio jest już otwarte z twoim projektem.

Część rodziny wtyczek do Claude Code [Vobank](https://github.com/Vobank). Działa samodzielnie; przycisk może też pokazywać
[aplikacja autopilota na telefon](https://github.com/Vobank/claude-code-autopilot/tree/main/remote).
Wyłącznie biblioteka standardowa Pythona, bez kont i bez naszej chmury.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Co robi
- Włącza komputer z telefonu jednym przyciskiem, potem łączysz się przez Pulpit zdalny i otwiera się twój projekt.
- Działa z urządzeniem stale włączonym w domu (Wake-on-LAN w routerze albo malutki przekaźnik) lub z dowolnym routerem dzięki trybowi uśpienia + check-in.
- Pulpit zdalny jest dostępny wyłącznie przez Tailscale; nic nie jest otwarte na internet.
- `doctor` sprawdza komputer, `setup` go przygotowuje, a `undo` przywraca wszystko do poprzedniego stanu.

## Wymagania
Komputer z Windows (Pro/Enterprise dla Pulpitu zdalnego), Tailscale na komputerze i w telefonie, Python 3.9+; bez kont i bez naszej chmury.

## Instalacja
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Następnie uruchom `/wake:setup` w Claude Code. Inne sposoby instalacji (samodzielna wtyczka, bez Claude Code): zobacz [przewodnik](docs/guide.md#install) (po angielsku).

## Użycie
| Polecenie | Co robi |
|---|---|
| `doctor` | Sprawdzenie komputera bez zmian, z rozwiązaniem każdego problemu |
| `setup --project <folder>` | Przygotowuje komputer (pyta przed każdą zmianą); `undo` ją cofa |
| `wake --mac <MAC>` | Wysyła pakiet magic packet z sieci domowej |
| `relay init` / `serve` | Konfiguruje i uruchamia przekaźnik na stale włączonym urządzeniu |
| `checkin enable` | Tryb uśpienia + check-in dla dowolnego routera |

## Dokumentacja
- [Przewodnik: wszystko szczegółowo](docs/guide.md) (po angielsku)
- [Routery](docs/routers.md)
- [Architektura](docs/architecture.md)
- [Polityka bezpieczeństwa](SECURITY.md)

Licencja: MIT.
