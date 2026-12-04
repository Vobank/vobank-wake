# Wake — включить ПК из любого места и работать дальше

[English](README.md) · **Русский**

ПК выключен, а вы не дома. Нажимаете на телефоне **«Включить ПК»**, ждёте надписи «в сети», подключаетесь через
удалённый рабочий стол, вводите пароль Windows — а Visual Studio уже открыта с вашим проектом.

Часть семейства плагинов Claude Code [Vobank](https://github.com/Vobank). Работает сама по себе; кнопку может
показывать и [приложение автопилота для телефона](https://github.com/Vobank/claude-code-autopilot/tree/main/remote).
Только стандартная библиотека Python, без наших аккаунтов и облаков.

## Как это работает
```
телефон / ноутбук ── Tailscale ──► relay дома (всегда включён) ── Wake-on-LAN ──► ПК
      └──────────── удалённый рабочий стол через Tailscale (пароль вводите вы) ──────┘
```
- Выключенный ПК просыпается только от «волшебного пакета», отправленного **внутри** домашней сети. Поэтому его
  отправляет что-то дома, что включено всегда: **ваш роутер** (у многих есть кнопка Wake-on-LAN в приложении) или
  маленький **relay** на старом Android-телефоне, Raspberry Pi или NAS.
- Удалённый рабочий стол работает только внутри [Tailscale](https://tailscale.com) — бесплатной частной сети между
  вашими устройствами. В интернет он **никогда** не открывается: правило брандмауэра пускает порт 3389 только с адресов
  Tailscale.
- При входе в Windows открывается Visual Studio (или VS Code) с вашим проектом.

## Установка
```
claude plugin marketplace add Vobank/vobank-wake
claude plugin install wake@vobank-wake
```
Затем в Claude Code: `/wake:setup` — проведёт по всем шагам и спросит перед каждым изменением. Без Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) с командами ниже (Python 3.9+).

## Команды
| Команда | Что делает |
|---|---|
| `doctor` | Проверка ПК только на чтение: проводная сетевая карта и её MAC, настройки пробуждения, быстрый запуск, удалённый рабочий стол и NLA, брандмауэр, Tailscale, запуск при входе; к каждой проблеме — исправление в одну строку; шаги в BIOS. `--json` для скриптов. Проверка брандмауэра требует окна администратора (иначе пишет об этом и показывает команду); отмечает каждое правило, пускающее порт 3389 не из Tailscale. |
| `setup --project <папка> [--editor vs\|code] [--dry-run] [--yes]` | Готовит ПК (окно администратора): пробуждение по проводной карте, быстрый запуск выкл., удалённый рабочий стол с NLA, правило брандмауэра только для Tailscale (привязано к адаптеру Tailscale, поэтому Tailscale нужно поставить заранее), стандартные правила удалённого рабочего стола (TCP и UDP) закрыты для общественных сетей, запуск при входе. Значение, которое не удалось прочитать, не трогается. Сначала сохраняет все старые значения в папке только для администраторов (`%ProgramData%\vobank-wake`); если брандмауэр не прочитался, останавливается без изменений; `--dry-run` показывает точные команды. Относительный `--project` берётся от папки, где вы запустили команду. |
| `undo [--dry-run]` | Возвращает ровно то, что изменил setup. |
| `wake --mac <MAC> [--broadcast <адрес>]` | Отправляет волшебный пакет с любой машины домашней сети. |
| `relay init --mac <MAC> --pc-host <имя в Tailscale>` | На всегда включённом устройстве: пишет настройки с новым секретом и показывает ссылку и QR для сопряжения. |
| `relay serve` | Запускает relay (слушает адрес Tailscale; `--lan` — только если действительно нужна домашняя сеть). |
| `relay status` | Снова показывает настройки и ссылку сопряжения. |

## Разовые шаги, которые делаете вы
1. **BIOS/UEFI:** включить *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; выключить *ErP* / *EuP* / *Deep Sleep*.
2. **Кабель:** по Wi-Fi пробуждение почти никогда не работает; нужна проводная сетевая карта.
3. **Tailscale** на ПК и на телефоне/ноутбуке, один аккаунт (лучше с ключом безопасности или 2FA).
4. **Роутер или relay:** если в приложении роутера есть Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether,
   MikroTik, OpenWrt), добавьте туда MAC, который показывает `doctor`. У коробок провайдеров кабельного интернета его
   обычно нет: запустите relay на всегда включённом устройстве (Android: Termux + `pkg install python`; Raspberry Pi:
   python3 уже есть).
5. **Приложение удалённого рабочего стола:** *Windows App* (Android, iOS, macOS) или `mstsc` в Windows, адрес — имя ПК в
   Tailscale. Удалённому рабочему столу нужна Windows Pro/Enterprise на ПК.

## Relay на всегда включённом устройстве
Сначала поставьте Tailscale на это устройство и войдите в тот же аккаунт, затем один раз выполните `relay init --mac
<MAC ПК> --pc-host <имя ПК в Tailscale>` и отсканируйте QR / откройте ссылку на телефоне. `relay serve` слушает только
адрес Tailscale этого устройства (или loopback); без `--lan` любой другой адрес в `--bind` отклоняется. Если команды
`tailscale` нет (Android), адрес определяется запросом к системе: какой исходящий адрес она выберет для
`100.100.100.100` (адрес Tailscale).

**Телефон на Android (Termux).** Установите приложение *Tailscale* из Google Play и войдите (VPN должен быть включён),
установите *Termux* (и *Termux:Boot*) из F-Droid, затем:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve
```
`termux-wake-lock` не даёт Android усыпить Termux (отключите также оптимизацию батареи для Termux и Tailscale). Чтобы
relay запускался после перезагрузки, создайте `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake && python -m vobank_wake relay serve >> ~/vobank-wake-relay.log 2>&1
```
и выполните `chmod +x ~/.termux/boot/vobank-wake`; один раз откройте Termux:Boot, чтобы Android это разрешил.

**Raspberry Pi / любой Linux (служба systemd --user).** После `relay init` создайте
`~/.config/systemd/user/vobank-wake.service`:
```
[Unit]
Description=vobank-wake relay
After=network-online.target tailscaled.service

[Service]
WorkingDirectory=%h/vobank-wake
ExecStart=/usr/bin/python3 -m vobank_wake relay serve
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```
затем `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` и, чтобы служба работала без входа
в систему, `sudo loginctl enable-linger $USER`. Журнал: `journalctl --user -u vobank-wake`. Если Tailscale поднимается
позже relay (без адреса Tailscale relay завершается), `Restart=on-failure` запустит его снова.

Если запрос не прошёл с сообщением «relay только что запустился», страница сама подождёт несколько секунд и повторит.

## Безопасность
- В интернет не открывается ничего: relay слушает свой адрес Tailscale; удалённый рабочий стол — только из Tailscale.
- Relay умеет две вещи: отправить волшебный пакет и сказать, включён ли ПК. Запросы подписаны (секрет не передаётся),
  повторы отклоняются, включения ограничены (6 за 10 минут) и записываются в журнал.
- Setup не трогает пароли, учётные записи и BitLocker и никогда не выключает брандмауэр; `undo` возвращает все значения. Запись для отката проверяется по белому списку и доступна для изменения только администраторам.
- Пароль Windows вводится только в приложение удалённого рабочего стола; эта программа его не видит и не хранит.

## Тесты
`python -m unittest discover -s tests -q`

Лицензия: MIT.
