# Wake — den PC von überall einschalten und weiterarbeiten

[English](README.md) | [**Deutsch**](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Website:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/de/index.html) — alle Vobank-Plugins für Claude Code an einem Ort

Dein PC ist aus und du bist nicht zu Hause. Tippe auf dem Handy auf **PC einschalten**, warte, bis *online* erscheint,
verbinde dich per Remote Desktop, gib dein Windows-Passwort ein — und Visual Studio ist schon mit deinem Projekt geöffnet.

Teil der [Vobank](https://github.com/Vobank)-Familie von Claude-Code-Plugins. Funktioniert eigenständig; die
[Autopilot-Handy-App](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) kann den Button ebenfalls anzeigen.
Reine Python-Standardbibliothek, keine Konten und keine Cloud von uns.

## So funktioniert es

### Kein Gerät zu Hause? Nutze Standby + Check-in (funktioniert mit jedem Router)
Kein dauerhaft laufendes Gerät und kein Wake-on-LAN am Router? Versetze den PC in den **Standby** (nicht Herunterfahren) und aktiviere den Check-in-Modus:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Eine Aufgabe der Aufgabenplanung (pro Benutzer) weckt den PC alle N Minuten aus dem Standby (5-60, Standard 10; „Computer zum Ausführen dieser Aufgabe reaktivieren“) und startet `checkin run`. Sie liest ein kleines Postfach auf [ntfy.sh](https://ntfy.sh) (kostenloses Publish/Subscribe
  über HTTPS). Hat dein Handy dort das Weckwort hinterlassen, bleibt der PC `--stay` Stunden wach (Standard 3) und postet
  „PC is awake“ im selben Topic; andernfalls endet die Prüfung in Sekunden und Windows schläft wieder ein.
- `enable` gibt den Handy-Button aus (Link plus QR-Code): Öffne ihn auf dem Handy, dann Chrome-Menü, **Zum Startbildschirm
  hinzufügen**, Name *Turn on PC*. Danach Remote Desktop über Tailscale wie gewohnt.
- Keine BIOS-Änderung, keine Router-Änderung, keine Administratorrechte, kein gespeichertes Passwort (die Aufgabe läuft nur, solange du
  angemeldet bist; sperre also den Bildschirm, statt dich abzumelden).
- Kompromisse: Der PC wacht **bis zu N Minuten** nach dem Tastendruck auf. Der Standby verbraucht etwa 2-5 W. Ein vollständiges **Herunterfahren**
  lässt sich ohne Gerät zu Hause nicht aufwecken: nutze den Standby. Erforderlich sind Standby (S3 oder Modern Standby) und erlaubte Weckzeitgeber
  im Netzbetrieb (`doctor --checkin` prüft das). Außerdem wird ein **Standby-Timeout** benötigt („Standby nach“, nicht
  Nie; empfohlen sind 30 Minuten: `powercfg /change standby-timeout-ac 30`), sonst bleibt der PC nach einem Aufwecken
  an, bis du ihn in den Standby schickst. Der Check-in-Modus zielt auf klassischen S3-Standby; bei einem PC nur mit Modern Standby (S0ix) bemerkt
  die Haltephase den Standby womöglich nicht (`doctor --checkin` warnt): führe `checkin release` aus, bevor du ihn in den Standby schickst.
- Eine Haltephase endet, wenn die Zeit abgelaufen ist, wenn du den PC in den Standby schickst (der haltende Prozess bemerkt das über die standbyfreie Uhr von Windows, nicht über einen Sprung der Wanduhr, daher spielen Uhrkorrekturen keine Rolle; danach prüft er sofort noch einmal das Postfach, sodass ein Tastendruck während dieses Standbys
  sofort beantwortet wird) oder bei `checkin release`. Auch `checkin disable` beendet sie. `enable` übernimmt den aktuellen Postfachinhalt als
  Ausgangsbasis, sodass alte Tastendrücke nie etwas auslösen. Ein Tastendruck, der älter als 2 x `every` + 15 Minuten ist (`wake_grace` in checkin.json; er übersteht eine verpasste
  Prüfung), wird verworfen; sein Alter wird anhand der Uhr des ntfy-Servers (HTTP `Date`) bestimmt, eine falsche PC-Uhr spielt also keine Rolle: War der PC abgemeldet oder startete er neu, drücke erneut. Tastendrücke, die erfolgen, während der PC
  schon wach ist, werden nach dem Ende der Haltephase ignoriert, damit das Schlafenlegen beim nächsten Check nicht rückgängig gemacht wird.
- Weitere Befehle: `checkin status` (Topic maskiert, Aufgabe, letzte Prüfung, letztes Aufwecken), `checkin test` (veröffentlicht das Weckwort
  und prüft das Postfach, liest es bei langsamem Server bis zu zweimal erneut), `checkin release` (beendet eine Haltephase), `checkin disable [--forget]`, `checkin enable --rotate` (neues Topic und neues Wort).
- Datenschutz und Sicherheit: **Das Topic ist das Geheimnis.** Wer es hat, kann den PC nur aufwecken: Für die Anmeldung braucht es weiterhin
  Tailscale und das Windows-Passwort. ntfy.sh sieht das Topic und dass der PC es abfragt; mit `--server` und einem eigenen ntfy-Server
  lässt sich das vermeiden. Lege nie etwas anderes im Topic ab. Behandle den Link des Handy-Buttons wie ein Passwort; `--rotate`
  ersetzt ihn. Topic und Weckwort liegen in `%LOCALAPPDATA%\vobank-wake\checkin.json` (deine eigene Datei); das Log ist
  `checkin.log` daneben.

### Mit einem dauerhaft laufenden Gerät
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Ein ausgeschalteter PC wacht nur durch ein *Magic Packet* auf, das **innerhalb** deines Heimnetzes gesendet wird. Also sendet es etwas zu Hause, das
  immer an ist: **dein Router** (viele haben in ihrer App eine Wake-on-LAN-Schaltfläche) oder ein winziges **Relay** auf einem alten Android-
  Handy, einem Raspberry Pi oder einem NAS.
- Remote Desktop läuft nur innerhalb von [Tailscale](https://tailscale.com), einem kostenlosen privaten Netzwerk zwischen deinen eigenen Geräten.
  Es wird **nie** zum Internet hin geöffnet: Die Firewallregel erlaubt Port 3389 nur von Tailscale-Adressen.
- Wenn du dich anmeldest, öffnet sich Visual Studio (oder VS Code) mit deinem Projekt.

## Installation
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Eigenständige Alternative (eines wählen; nicht beide installieren): `claude plugin marketplace add Vobank/vobank-wake`, dann `claude plugin install wake@vobank-wake`.
Dann in Claude Code: `/wake:setup` — es führt dich durch jeden Schritt und fragt vor jeder Änderung nach. Ohne Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) mit den unten stehenden Befehlen (Python 3.9+).

## Befehle
| Befehl | Was er tut |
|---|---|
| `doctor` | Schreibgeschützte Prüfung des PCs: kabelgebundene Netzwerkkarte und ihre MAC, Weckeinstellungen, Schnellstart, Remote Desktop und NLA, Firewall, Tailscale, der Anmeldeeintrag; zu jedem Problem eine einzeilige Lösung; BIOS-Schritte. `--json` für Skripte. Die Firewallprüfung braucht eine Administratorabfrage (sonst sagt er das und gibt den Befehl aus); sie markiert jede Regel, die Port 3389 von außerhalb von Tailscale hereinlässt. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Bereitet den PC vor (Administratorabfrage): Wecken über die kabelgebundene Karte, Schnellstart aus, Remote Desktop mit NLA, eine Firewallregel nur für Tailscale (an den Tailscale-Adapter gebunden, Tailscale muss also zuerst installiert sein), jede aktivierte Standard-Regel für Remote Desktop (TCP und UDP, beliebiges Profil) wird ausgeschaltet (die Nur-Tailscale-Regel ersetzt sie; `undo` schaltet sie wieder ein), der Anmeldeeintrag. Eine Einstellung, die sich nicht lesen lässt, bleibt unberührt. Speichert zuerst jeden alten Wert in der Registry, wo nur Administratoren schreiben dürfen (`HKLM\SOFTWARE\Vobank\vobank-wake`, Wert `undo`); bricht ohne Änderungen ab, wenn die Firewall nicht gelesen werden kann; `--dry-run` zeigt die genauen Befehle. Ein relatives `--project` wird vom Ordner aus aufgelöst, in dem du den Befehl ausführst. Es weigert sich, Remote Desktop einzuschalten, solange eine andere Firewallregel Port 3389 von außerhalb von Tailscale hereinlassen kann (es gibt jede Regel und den Befehl zum Deaktivieren oder Einschränken aus; die übrigen Schritte laufen weiter), und überspringt den Anmeldeeintrag, wenn das erhöhte Konto nicht das ist, das den Befehl gestartet hat (es gibt aus, welches Konto den Eintrag bekommt; führe `setup --project <folder> --logon-only` einmal ohne Administratorrechte aus: Es schreibt nur diesen Eintrag und legt seinen Undo-Eintrag in `HKCU\Software\Vobank\vobank-wake` ab; `undo --logon-only` stellt ihn wieder her). |
| `undo [--dry-run]` | Stellt wieder her, was `setup` in `HKLM\SOFTWARE\Vobank\vobank-wake` aufgezeichnet hat. Ein aufgezeichneter Schritt, der nicht mehr zu diesem PC passt (zum Beispiel ein umbenannter Adapter), wird mit einer Warnung übersprungen, der Rest wird wiederhergestellt, und der Exitcode ist 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Sendet ein Magic Packet von einem beliebigen Rechner im Heimnetz. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | Auf dem dauerhaft laufenden Gerät: schreibt die Konfiguration mit einem frischen Geheimnis und gibt den Kopplungslink und QR-Code aus. |
| `relay serve` | Startet das Relay (bindet an die Tailscale-Adresse; `--lan` nur, wenn du wirklich das Heimnetz willst). |
| `relay status` | Zeigt die Konfiguration und den Kopplungslink erneut an. |
| `relay rotate` | Handy verloren: ersetzt nur das Geheimnis, gibt den neuen Kopplungslink und QR-Code aus. |

## Einmalige Schritte, die du selbst erledigst
1. **BIOS/UEFI:** *Wake on LAN* / *Power On By PCI-E* / *Resume by PME* einschalten; *ErP* / *EuP* / *Deep Sleep* ausschalten.
2. **Kabel:** Wecken über WLAN funktioniert selten; nutze die kabelgebundene Netzwerkkarte.
3. **Tailscale** auf dem PC und auf deinem Handy/Laptop, dasselbe Konto (ein Sicherheitsschlüssel oder 2FA ist eine gute Idee).
4. **Router oder Relay:** Wenn die App deines Routers Wake-on-LAN hat (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), trage die MAC ein, die `doctor` ausgibt. Provider-Kabelboxen haben meist keins: Betreibe das Relay auf einem dauerhaft laufenden
   Gerät (Android: Termux + `pkg install python`; Raspberry Pi: python3 ist vorinstalliert).
5. **Remote-Desktop-App:** *Windows App* (Android, iOS, macOS) oder `mstsc` unter Windows, Adresse = der Tailscale-Name des PCs.
   Remote Desktop braucht Windows Pro/Enterprise auf dem PC.

## Das Relay auf einem dauerhaft laufenden Gerät betreiben
Installiere zuerst Tailscale auf diesem Gerät, melde dich mit demselben Konto an, führe dann einmal `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` aus und scanne den QR-Code / öffne den Link auf deinem Handy. `relay serve` lauscht nur auf der
Tailscale-Adresse des Geräts (oder Loopback); ohne `--lan` wird jede andere `--bind`-Adresse abgelehnt. Fehlt der Befehl `tailscale`
(Android), wird die Adresse ermittelt, indem das System gefragt wird, welche Quelladresse es für
Tailscales `100.100.100.100` verwenden würde; diese Quelladresse wird nur akzeptiert, wenn ein TCP-Connect zu `100.100.100.100:53` (Tailscales eigener Resolver, der nur innerhalb deines Tailnets antwortet) innerhalb von 1 s gelingt, sodass die 100.64/10-Adresse eines Mobilfunkanbieters nie für Tailscale gehalten wird. Andernfalls übergib `--bind <your Tailscale IPv4>`. IPv6-Adressen werden abgelehnt (nur IPv4). Jede Verbindung muss ihre Anfrage innerhalb von 10 s liefern, und eine Client-Adresse darf höchstens 12 Verbindungen halten (insgesamt 32).

**Android-Handy (Termux).** Installiere die App *Tailscale* aus Google Play und melde dich an (lass ihr VPN eingeschaltet), installiere
*Termux* (und *Termux:Boot*) aus F-Droid, dann:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` verhindert, dass Android Termux schlafen legt (schalte auch die Akkuoptimierung für Termux und
Tailscale aus). Um es nach einem Neustart zu starten, erstelle `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
Das Relay wartet nach dem Booten auf Tailscale (`--wait-tailscale 120` wiederholt die Adresssuche alle 5 s für bis zu 120 s); beendet es sich trotzdem, startet die Schleife es nach 30 s erneut. Führe dann `chmod +x ~/.termux/boot/vobank-wake` aus; öffne Termux:Boot einmal, damit Android es erlaubt.

**Raspberry Pi / beliebiges Linux (systemd-Benutzerdienst).** Erstelle nach `relay init` die Datei `~/.config/systemd/user/vobank-wake.service`:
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
dann `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` und, damit es ohne Anmeldung läuft,
`sudo loginctl enable-linger $USER`. Logs: `journalctl --user -u vobank-wake`. Kommt Tailscale nach dem Relay hoch
(das Relay wartet bis zu 120 s darauf und beendet sich dann), startet `Restart=on-failure` es erneut.

**Handy verloren?** Entferne es zuerst aus deinem Tailnet (Tailscale-Adminkonsole, Machines, das Handy, Remove: https://login.tailscale.com/admin/machines). Führe dann `python -m vobank_wake relay rotate` auf dem Relay-Gerät aus (es ersetzt nur das Geheimnis und behält Port, PC und den Rest): Die alte Kopplung funktioniert sofort nicht mehr (das laufende Relay liest seine Konfiguration bei der nächsten Anfrage neu ein, ohne Neustart); koppele das neue Handy mit dem neuen QR-Code. Hatte das Handy das Windows-Passwort in der Remote-Desktop-App gespeichert, ändere auch dieses Passwort.

Schlägt eine Anfrage mit *the relay has just started* fehl, wartet die Seite einige Sekunden und versucht es von selbst erneut.

## Sicherheit
- Nichts wird zum Internet hin geöffnet: Das Relay lauscht auf seiner Tailscale-Adresse; Remote Desktop nur von Tailscale aus.
- Das Relay kann zwei Dinge: ein Magic Packet senden und sagen, ob der PC läuft. Anfragen sind signiert (das Geheimnis
  wird nie übertragen), Wiederholungen werden abgelehnt, Weckvorgänge sind ratenbegrenzt (6 pro 10 Minuten) und werden protokolliert.
- Setup berührt nie Passwörter, Konten oder BitLocker und schaltet die Firewall nie aus; die Firewallprüfung markiert die Regeln, die Remote Desktop hereinlassen können (eingehend, aktiviert, Allow-Regeln, die TCP/UDP 3389 erreichen können, gelesen aus dem aktiven Richtlinienspeicher), nicht jeden offenen Port; `undo` stellt jeden aufgezeichneten Wert wieder her (ein Schritt, den es überspringen muss, wird in der Ausgabe genannt). Die Aufzeichnung liegt in der Registry unter HKLM (nur Administratoren), und jeder Wert wird vor der Verwendung gegen eine Allowlist geprüft.
- Einschränkung: Der erhöhte Befehl führt Python und das Plugin aus Ordnern aus, in die du schreiben kannst; ein Nicht-Admin-Prozess, der diese Dateien ändern kann, könnte also ändern, was erhöht läuft; die HKLM-Aufzeichnung schützt die Undo-Daten, nicht den Code. Für ein stärkeres Setup installiere Python für alle Benutzer und das Plugin in einen Ordner, in den nur Administratoren schreiben dürfen.
- Dein Windows-Passwort wird nur in die Remote-Desktop-App getippt; dieses Tool sieht oder speichert es nie.

## Tests
`python -m unittest discover -s tests -q`

Lizenz: MIT.
