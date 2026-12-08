# Wake — увімкніть ПК звідки завгодно й працюйте далі

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [**Українська**](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Сайт:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/uk/index.html) — усі плагіни Vobank для Claude Code в одному місці

Ваш ПК вимкнений, а вас немає вдома. Натисніть на телефоні **Увімкнути ПК**, дочекайтеся *увімкнено*,
підключіться через Віддалений робочий стіл, введіть пароль Windows — і Visual Studio вже відкрита з вашим проєктом.

Частина родини плагінів [Vobank](https://github.com/Vobank) для Claude Code. Працює самостійно; кнопку також може показувати
[мобільний застосунок autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote).
Лише стандартна бібліотека Python, без облікових записів і без нашої хмари.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Що він робить
- Вмикає ваш ПК з телефона однією кнопкою, потім ви підключаєтеся через Віддалений робочий стіл, і відкривається ваш проєкт.
- Працює з пристроєм удома, який завжди ввімкнений (Wake-on-LAN вашого роутера або крихітне реле), або з будь-яким роутером через Сон + check-in.
- Віддалений робочий стіл доступний лише через Tailscale; в інтернет нічого не відкривається.
- `doctor` перевіряє ПК, `setup` готує його, а `undo` повертає все назад.

## Вимоги
ПК з Windows (Pro/Enterprise для Віддаленого робочого столу), Tailscale на ПК і на телефоні, Python 3.9+; без облікових записів і без нашої хмари.

## Встановлення
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Потім виконайте `/wake:setup` у Claude Code. Інші способи встановлення (окремий плагін, без Claude Code): див. [посібник](docs/guide.md#install) (англійською).

## Використання
| Команда | Що робить |
|---|---|
| `doctor` | Перевірка ПК лише для читання, з виправленням для кожної проблеми |
| `setup --project <folder>` | Готує ПК (питає перед кожною зміною); `undo` скасовує |
| `wake --mac <MAC>` | Надсилає magic packet із домашньої мережі |
| `relay init` / `serve` | Налаштовує й запускає реле на пристрої, який завжди ввімкнений |
| `checkin enable` | Режим Сон + check-in для будь-якого роутера |

## Документація
- [Посібник: усе докладно](docs/guide.md) (англійською)
- [Роутери](docs/routers.md)
- [Архітектура](docs/architecture.md)
- [Політика безпеки](SECURITY.md)

Ліцензія: MIT.
