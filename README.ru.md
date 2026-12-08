# Wake — включить ПК из любого места и работать дальше

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [**Русский**](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Сайт:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/ru/index.html) — все плагины Vobank для Claude Code в одном месте

ПК выключен, а вы не дома. Нажимаете на телефоне **«Включить ПК»**, ждёте надписи «в сети», подключаетесь через
удалённый рабочий стол, вводите пароль Windows — а Visual Studio уже открыта с вашим проектом.

Часть семейства плагинов Claude Code [Vobank](https://github.com/Vobank). Работает сама по себе; кнопку может
показывать и [приложение автопилота для телефона](https://github.com/Vobank/claude-code-autopilot/tree/main/remote).
Только стандартная библиотека Python, без наших аккаунтов и облаков.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Что умеет
- Включает ПК с телефона одной кнопкой, затем вы подключаетесь по удалённому рабочему столу, и проект открывается.
- Работает со всегда включённым устройством дома (Wake-on-LAN роутера или маленький relay) или с любым роутером через сон + check-in.
- Удалённый рабочий стол доступен только через Tailscale; в интернет не открывается ничего.
- `doctor` проверяет ПК, `setup` готовит его, `undo` возвращает всё обратно.

## Требования
ПК с Windows (для удалённого рабочего стола нужна Pro/Enterprise), Tailscale на ПК и телефоне, Python 3.9+; без наших аккаунтов и облаков.

## Установка
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Затем выполните `/wake:setup` в Claude Code. Другие способы установки (отдельный плагин, без Claude Code): см. [руководство](docs/guide.ru.md#установка).

## Использование
| Команда | Что делает |
|---|---|
| `doctor` | Проверка ПК только на чтение, с исправлением к каждой проблеме |
| `setup --project <папка>` | Готовит ПК (спрашивает перед каждым изменением); `undo` отменяет |
| `wake --mac <MAC>` | Отправляет волшебный пакет из домашней сети |
| `relay init` / `serve` | Настраивает и запускает relay на всегда включённом устройстве |
| `checkin enable` | Режим сон + check-in для любого роутера |

## Документация
- [Руководство: всё подробно](docs/guide.ru.md)
- [Роутеры (англ.)](docs/routers.md)
- [Архитектура (англ.)](docs/architecture.md)
- [Политика безопасности](SECURITY.md)

Лицензия: MIT.
