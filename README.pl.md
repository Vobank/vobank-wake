# Wake — włącz komputer z dowolnego miejsca i pracuj dalej

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [**Polski**](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Strona:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/pl/index.html) — wszystkie wtyczki Vobank dla Claude Code w jednym miejscu

Twój komputer jest wyłączony, a ty nie jesteś w domu. Naciśnij w telefonie **Włącz komputer**, poczekaj, aż pojawi się *online*, połącz się
przez Pulpit zdalny (Remote Desktop), wpisz hasło do Windows — a Visual Studio jest już otwarte z twoim projektem.

Część rodziny wtyczek Claude Code [Vobank](https://github.com/Vobank). Działa samodzielnie; [aplikacja autopilot na telefon](https://github.com/Vobank/claude-code-autopilot/tree/main/remote)
też może pokazywać ten przycisk.
Wyłącznie biblioteka standardowa Pythona, bez kont i bez naszej chmury.

## Jak to działa

### Brak urządzenia w domu? Użyj Uśpienia + check-in (działa z każdym routerem)
Nie masz stale włączonego urządzenia ani Wake-on-LAN w routerze? Przełącz komputer w **Uśpienie** (nie Zamknij) i włącz tryb check-in:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Zadanie Harmonogramu zadań (dla użytkownika) budzi komputer z Uśpienia co N minut (5-60, domyślnie 10; „Wznów komputer, aby uruchomić
  to zadanie”) i uruchamia `checkin run`. Odczytuje małą skrzynkę na [ntfy.sh](https://ntfy.sh) (bezpłatne publikowanie/subskrypcja
  przez HTTPS). Jeśli telefon zostawił tam słowo budzące, komputer pozostaje włączony przez `--stay` godzin (domyślnie 3) i publikuje
  „PC is awake” w tym samym topicu; w przeciwnym razie sprawdzenie kończy się w kilka sekund i Windows znów zasypia.
- `enable` wypisuje przycisk na telefon (link i kod QR): otwórz go w telefonie, potem menu Chrome, **Dodaj do ekranu
  głównego**, nazwij go *Turn on PC*. Potem Remote Desktop przez Tailscale jak zwykle.
- Bez zmian w BIOS, bez zmian w routerze, bez uprawnień administratora, bez zapisanego hasła (zadanie działa tylko wtedy, gdy jesteś
  zalogowany, więc zablokuj ekran zamiast się wylogowywać).
- Kompromisy: komputer budzi się **do N minut** po naciśnięciu przycisku. Uśpienie pobiera około 2-5 W. Pełnego **Zamknięcia**
  nie da się obudzić bez urządzenia w domu: używaj Uśpienia. Wymagane jest Uśpienie (S3 lub modern standby) i zezwolenie na timery budzenia
  przy zasilaniu sieciowym (`doctor --checkin` to sprawdza). Potrzebny jest też **limit czasu uśpienia** („Uśpij po”, nie
  Nigdy; zalecane 30 minut: `powercfg /change standby-timeout-ac 30`), inaczej po obudzeniu komputer zostaje
  włączony, dopóki go nie uśpisz. Tryb check-in jest przeznaczony dla klasycznego uśpienia S3; na komputerze z samym Modern Standby (S0ix)
  podtrzymanie może nie zauważyć uśpienia (`doctor --checkin` ostrzega): uruchom `checkin release` przed uśpieniem.
- Podtrzymanie kończy się, gdy minie czas, gdy uśpisz komputer (proces podtrzymujący zauważa to dzięki zegarowi Windows, który nie liczy uśpienia, a nie skokowi zegara ściennego, więc korekty zegara nie mają znaczenia; potem od razu jeszcze raz sprawdza skrzynkę, dzięki czemu naciśnięcie wykonane podczas tego uśpienia
  jest obsłużone natychmiast) albo po `checkin release`. `checkin disable` również je kończy. `enable` przyjmuje bieżącą zawartość skrzynki jako
  punkt odniesienia, więc stare naciśnięcia nigdy niczego nie uruchamiają. Naciśnięcie starsze niż 2 x `every` + 15 minut (`wake_grace` w checkin.json; przetrwa jedno pominięte
  sprawdzenie) jest odrzucane, a jego wiek jest liczony według zegara serwera ntfy (HTTP `Date`), więc błędny zegar komputera nie ma znaczenia: jeśli komputer był wylogowany lub się restartował, naciśnij ponownie. Naciśnięcia wykonane, gdy komputer
  już jest obudzony, są ignorowane po zakończeniu podtrzymania, więc uśpienie nie zostanie cofnięte przy następnym sprawdzeniu.
- Inne polecenia: `checkin status` (zamaskowany topic, zadanie, ostatnie sprawdzenie, ostatnie obudzenie), `checkin test` (publikuje słowo budzące
  i sprawdza skrzynkę, a przy wolnym serwerze czyta ją ponownie do dwóch razy), `checkin release` (kończy podtrzymanie), `checkin disable [--forget]`, `checkin enable --rotate` (nowy topic i nowe słowo).
- Prywatność i bezpieczeństwo: **topic jest sekretem.** Kto go zna, może tylko obudzić komputer: do zalogowania nadal potrzebne są
  Tailscale i hasło do Windows. ntfy.sh widzi topic i to, że komputer go odpytuje; użyj `--server` z własnym serwerem ntfy,
  aby tego uniknąć. Nigdy nie umieszczaj w topicu niczego innego. Traktuj link przycisku na telefonie jak hasło; `--rotate`
  go zastępuje. Topic i słowo budzące są w `%LOCALAPPDATA%\vobank-wake\checkin.json` (twój własny plik); log to
  `checkin.log` obok niego.

### Ze stale włączonym urządzeniem
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Wyłączony komputer budzi się tylko od *magicznego pakietu* wysłanego **wewnątrz** twojej sieci domowej. Wysyła go więc coś w domu, co jest
  stale włączone: **twój router** (wiele ma przycisk Wake-on-LAN w aplikacji) albo malutki **relay** na starym telefonie z Androidem,
  Raspberry Pi lub NAS-ie.
- Remote Desktop działa wyłącznie wewnątrz [Tailscale](https://tailscale.com), bezpłatnej sieci prywatnej między twoimi własnymi urządzeniami.
  **Nigdy** nie jest wystawiony do internetu: reguła zapory zezwala na port 3389 tylko z adresów Tailscale.
- Po zalogowaniu otwiera się Visual Studio (lub VS Code) z twoim projektem.

## Instalacja
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Samodzielna alternatywa (wybierz jedno; nie instaluj obu): `claude plugin marketplace add Vobank/vobank-wake`, potem `claude plugin install wake@vobank-wake`.
Następnie w Claude Code: `/wake:setup` — poprowadzi cię przez każdy krok i zapyta przed każdą zmianą. Bez Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) z poleceniami poniżej (Python 3.9+).

## Polecenia
| Polecenie | Co robi |
|---|---|
| `doctor` | Sprawdzenie komputera tylko do odczytu: przewodowa karta sieciowa i jej MAC, ustawienia budzenia, szybkie uruchamianie, Remote Desktop i NLA, zapora, Tailscale, wpis logowania; jednowierszowa poprawka dla każdego problemu; kroki BIOS. `--json` dla skryptów. Sprawdzenie zapory wymaga monitu administratora (w przeciwnym razie mówi o tym i wypisuje polecenie); oznacza każdą regułę, która wpuszcza port 3389 spoza Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Przygotowuje komputer (monit administratora): budzenie przez kartę przewodową, szybkie uruchamianie wyłączone, Remote Desktop z NLA, reguła zapory tylko dla Tailscale (powiązana z adapterem Tailscale, więc Tailscale musi być zainstalowany wcześniej), każda włączona fabryczna reguła Remote Desktop (TCP i UDP, dowolny profil) zostaje wyłączona (zastępuje je reguła tylko dla Tailscale; `undo` włącza je z powrotem), wpis logowania. Ustawienie, którego nie można odczytać, pozostaje nietknięte. Najpierw zapisuje każdą starą wartość w rejestrze, gdzie mogą zapisywać tylko administratorzy (`HKLM\SOFTWARE\Vobank\vobank-wake`, wartość `undo`); kończy bez zmian, jeśli nie można odczytać zapory; `--dry-run` pokazuje dokładne polecenia. Względny `--project` jest brany z folderu, w którym uruchamiasz polecenie. Odmawia włączenia Remote Desktop, dopóki inna reguła zapory może wpuścić port 3389 spoza Tailscale (wypisuje każdą regułę i polecenie jej wyłączenia lub ograniczenia; pozostałe kroki nadal się wykonują) i pomija wpis logowania, gdy konto z podwyższonymi uprawnieniami nie jest tym, które uruchomiło polecenie (wypisuje, które konto dostanie wpis; uruchom raz `setup --project <folder> --logon-only` bez uprawnień administratora: zapisuje tylko ten wpis i trzyma jego zapis cofania w `HKCU\Software\Vobank\vobank-wake`; `undo --logon-only` go przywraca). |
| `undo [--dry-run]` | Przywraca to, co `setup` zapisał w `HKLM\SOFTWARE\Vobank\vobank-wake`. Zapisany krok, który nie pasuje już do tego komputera (na przykład zmieniona nazwa adaptera), jest pomijany z ostrzeżeniem, reszta zostaje przywrócona, a kod wyjścia to 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Wysyła magiczny pakiet z dowolnej maszyny w sieci domowej. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | Na stale włączonym urządzeniu: zapisuje konfigurację z nowym sekretem i wypisuje link parowania oraz kod QR. |
| `relay serve` | Uruchamia relay (wiąże się z adresem Tailscale; `--lan` tylko jeśli naprawdę chcesz sieć domową). |
| `relay status` | Ponownie pokazuje konfigurację i link parowania. |
| `relay rotate` | Zgubiony telefon: zastępuje tylko sekret, wypisuje nowy link parowania i kod QR. |

## Jednorazowe kroki, które wykonujesz sam
1. **BIOS/UEFI:** włącz *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; wyłącz *ErP* / *EuP* / *Deep Sleep*.
2. **Kabel:** budzenie przez Wi-Fi rzadko działa; używaj przewodowej karty sieciowej.
3. **Tailscale** na komputerze i na telefonie/laptopie, to samo konto (klucz bezpieczeństwa lub 2FA to dobry pomysł).
4. **Router lub relay:** jeśli aplikacja twojego routera ma Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), dodaj MAC, który wypisuje `doctor`. Modemy kablowe od operatorów zwykle go nie mają: uruchom relay na stale
   włączonym urządzeniu (Android: Termux + `pkg install python`; Raspberry Pi: python3 jest preinstalowany).
5. **Aplikacja Remote Desktop:** *Windows App* (Android, iOS, macOS) lub `mstsc` w Windows, adres = nazwa komputera w Tailscale.
   Remote Desktop wymaga na komputerze Windows Pro/Enterprise.

## Uruchamianie relaya na stale włączonym urządzeniu
Najpierw zainstaluj Tailscale na tym urządzeniu, zaloguj się na to samo konto, potem uruchom raz `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` i zeskanuj kod QR / otwórz link w telefonie. `relay serve` nasłuchuje tylko na
adresie Tailscale urządzenia (lub pętli zwrotnej); bez `--lan` każdy inny adres `--bind` jest odrzucany. Jeśli brakuje polecenia
`tailscale` (Android), adres jest ustalany przez zapytanie systemu, jakiego adresu źródłowego użyłby dla
`100.100.100.100` Tailscale; ten adres źródłowy jest akceptowany tylko wtedy, gdy połączenie TCP z `100.100.100.100:53` (własny resolver Tailscale, odpowiadający tylko wewnątrz twojego tailnetu) uda się w ciągu 1 s, więc adres 100.64/10 operatora komórkowego nigdy nie zostanie wzięty za Tailscale. W przeciwnym razie podaj `--bind <your Tailscale IPv4>`. Adresy IPv6 są odrzucane (tylko IPv4). Każde połączenie musi dostarczyć żądanie w ciągu 10 s, a jeden adres klienta może trzymać najwyżej 12 połączeń (32 łącznie).

**Telefon z Androidem (Termux).** Zainstaluj aplikację *Tailscale* z Google Play i zaloguj się (zostaw jej VPN włączony), zainstaluj
*Termux* (oraz *Termux:Boot*) z F-Droid, potem:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` zapobiega usypianiu Termuksa przez Androida (wyłącz też optymalizację baterii dla Termux i
Tailscale). Aby uruchamiał się po restarcie, utwórz `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
Relay po uruchomieniu systemu czeka na Tailscale (`--wait-tailscale 120` ponawia szukanie adresu co 5 s przez maksymalnie 120 s); jeśli mimo to się zakończy, pętla uruchomi go ponownie po 30 s. Potem uruchom `chmod +x ~/.termux/boot/vobank-wake`; otwórz raz Termux:Boot, aby Android na to pozwolił.

**Raspberry Pi / dowolny Linux (usługa użytkownika systemd).** Po `relay init` utwórz `~/.config/systemd/user/vobank-wake.service`:
```
[Unit]
Description=vobank-wake relay
After=network-online.target tailscaled.service

[Service]
WorkingDirectory=%h/vobank-wake
ExecStart=/usr/bin/python3 -m vobank_wake relay serve --wait-tailscale 120
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```
następnie `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` i, aby działał bez logowania,
`sudo loginctl enable-linger $USER`. Logi: `journalctl --user -u vobank-wake`. Jeśli Tailscale wstanie po relayu
(relay czeka na niego do 120 s, po czym kończy działanie), `Restart=on-failure` uruchomi go ponownie.

**Zgubiony telefon?** Najpierw usuń go ze swojego tailnetu (konsola administracyjna Tailscale, Machines, telefon, Remove: https://login.tailscale.com/admin/machines). Potem uruchom `python -m vobank_wake relay rotate` na urządzeniu z relayem (zastępuje tylko sekret i zachowuje port, komputer i resztę): stare parowanie przestaje działać natychmiast (działający relay odczytuje konfigurację ponownie przy następnym żądaniu, bez restartu); sparuj nowy telefon z nowym kodem QR. Jeśli w telefonie było zapisane hasło do Windows w aplikacji Remote Desktop, zmień również to hasło.

Jeśli żądanie kończy się błędem *the relay has just started*, strona czeka kilka sekund i sama próbuje ponownie.

## Bezpieczeństwo
- Nic nie jest wystawione do internetu: relay nasłuchuje na swoim adresie Tailscale; Remote Desktop tylko z Tailscale.
- Relay potrafi dwie rzeczy: wysłać magiczny pakiet i powiedzieć, czy komputer jest włączony. Żądania są podpisane (sekret nigdy
  nie jest przesyłany), powtórki są odrzucane, budzenia mają limit częstotliwości (6 na 10 minut) i są logowane.
- Setup nigdy nie rusza haseł, kont ani BitLockera i nigdy nie wyłącza zapory; sprawdzenie zapory oznacza reguły, które mogą wpuścić Remote Desktop (przychodzące, włączone, reguły Allow mogące dotrzeć do TCP/UDP 3389, odczytane z aktywnego magazynu zasad), a nie każdy otwarty port; `undo` przywraca każdą zapisaną wartość (krok, który musi pominąć, jest wymieniony w jego wyjściu). Jego zapis znajduje się w rejestrze pod HKLM (tylko administratorzy), a każda wartość jest przed użyciem sprawdzana względem listy dozwolonych.
- Ograniczenie: polecenie z podwyższonymi uprawnieniami uruchamia Pythona i wtyczkę z folderów, do których możesz zapisywać, więc proces bez uprawnień administratora, który może zmienić te pliki, mógłby zmienić to, co działa z podwyższonymi uprawnieniami; zapis w HKLM chroni dane cofania, nie kod. Dla mocniejszej konfiguracji zainstaluj Pythona dla wszystkich użytkowników, a wtyczkę w folderze, do którego zapisywać mogą tylko administratorzy.
- Twoje hasło do Windows jest wpisywane wyłącznie w aplikacji Remote Desktop; to narzędzie nigdy go nie widzi ani nie przechowuje.

## Testy
`python -m unittest discover -s tests -q`

Licencja: MIT.
