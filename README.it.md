# Wake — accendi il PC da ovunque e continua a lavorare

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [**Italiano**](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Sito web:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/it/index.html) — tutti i plugin Vobank per Claude Code in un unico posto

Il tuo PC è spento e non sei a casa. Tocca **Accendi PC** sul telefono, aspetta che compaia *acceso*,
collegati con Desktop remoto, digita la password di Windows — e Visual Studio è già aperto con il tuo progetto.

Fa parte della famiglia [Vobank](https://github.com/Vobank) di plugin per Claude Code. Funziona anche da solo; l'
[app per telefono di autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) può mostrare anch'essa il pulsante.
Solo libreria standard di Python, nessun account e nessun cloud nostro.

## Come funziona

### Nessun dispositivo a casa? Usa sospensione + check-in (funziona con qualsiasi router)
Nessun dispositivo sempre acceso e nessun Wake-on-LAN sul router? Metti il PC in **sospensione** (non spegnerlo) e attiva la modalità check-in:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Un'attività di Utilità di pianificazione (per utente) riattiva il PC dalla sospensione ogni N minuti (5-60, predefinito 10; «Riattiva il computer per eseguire questa attività») e avvia `checkin run`. Legge una piccola casella su [ntfy.sh](https://ntfy.sh) (publish/subscribe gratuito
  via HTTPS). Se il tuo telefono vi ha lasciato la parola di risveglio, il PC resta sveglio per `--stay` ore (predefinito 3) e pubblica
  «PC is awake» nello stesso topic; altrimenti il controllo termina in pochi secondi e Windows si riaddormenta.
- `enable` stampa il pulsante per il telefono (link più codice QR): aprilo sul telefono, poi menu di Chrome, **Aggiungi a schermata
  Home**, nome *Turn on PC*. Poi Desktop remoto tramite Tailscale come sempre.
- Nessuna modifica al BIOS, nessuna modifica al router, nessun diritto di amministratore, nessuna password salvata (l'attività gira solo mentre sei
  connesso; quindi blocca lo schermo invece di disconnetterti).
- Compromessi: il PC si sveglia **fino a N minuti** dopo la pressione del pulsante. La sospensione consuma circa 2-5 W. Uno **spegnimento** completo
  non si può risvegliare senza un dispositivo a casa: usa la sospensione. Servono la sospensione (S3 o Modern Standby) e i timer di risveglio consentiti
  con alimentazione di rete (`doctor --checkin` lo verifica). Serve anche un **timeout di sospensione** («Sospendi dopo», non
  Mai; consigliati 30 minuti: `powercfg /change standby-timeout-ac 30`), altrimenti dopo un risveglio il PC resta
  acceso finché non lo metti tu in sospensione. La modalità check-in punta alla classica sospensione S3; su un PC con solo Modern Standby (S0ix) la
  fase di mantenimento potrebbe non accorgersi della sospensione (`doctor --checkin` avvisa): esegui `checkin release` prima di metterlo in sospensione.
- Una fase di mantenimento termina quando scade il tempo, quando metti il PC in sospensione (il processo che la mantiene se ne accorge con l'orologio di Windows che non conta la sospensione, non con un salto dell'orologio da parete, perciò le correzioni dell'orologio non contano; poi ricontrolla subito la casella, così una pressione del pulsante durante quella sospensione
  riceve risposta immediata) oppure con `checkin release`. Anche `checkin disable` la termina. `enable` assume il contenuto attuale della casella come
  base di partenza, così le vecchie pressioni non fanno mai nulla. Una pressione più vecchia di 2 x `every` + 15 minuti (`wake_grace` in checkin.json; sopravvive a un
  controllo saltato) viene scartata; la sua età è determinata con l'orologio del server ntfy (HTTP `Date`), quindi un orologio errato del PC non conta: se il PC era disconnesso o si è riavviato, premi di nuovo. Le pressioni che avvengono mentre il PC
  è già sveglio vengono ignorate quando termina la fase di mantenimento, in modo che la messa in sospensione non venga annullata dal controllo successivo.
- Altri comandi: `checkin status` (topic mascherato, attività, ultimo controllo, ultimo risveglio), `checkin test` (pubblica la parola di risveglio
  e controlla la casella, rileggendola fino a due volte se il server è lento), `checkin release` (termina una fase di mantenimento), `checkin disable [--forget]`, `checkin enable --rotate` (nuovo topic e nuova parola).
- Privacy e sicurezza: **il topic è il segreto.** Chi lo ha può solo svegliare il PC: per accedere servono comunque
  Tailscale e la password di Windows. ntfy.sh vede il topic e che il PC lo interroga; con `--server` e un server ntfy proprio
  lo si può evitare. Non mettere mai nient'altro nel topic. Tratta il link del pulsante per il telefono come una password; `--rotate`
  lo sostituisce. Topic e parola di risveglio sono in `%LOCALAPPDATA%\vobank-wake\checkin.json` (un file tuo); il log è
  `checkin.log` accanto.

### Con un dispositivo sempre acceso
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Un PC spento si sveglia solo con un *magic packet* inviato **dall'interno** della tua rete domestica. Quindi lo invia qualcosa che a casa è
  sempre acceso: **il tuo router** (molti hanno un pulsante Wake-on-LAN nella loro app) oppure un minuscolo **relay** su un vecchio telefono Android,
  un Raspberry Pi o un NAS.
- Desktop remoto funziona solo all'interno di [Tailscale](https://tailscale.com), una rete privata gratuita tra i tuoi dispositivi.
  **Non** viene mai aperto verso Internet: la regola del firewall consente la porta 3389 solo da indirizzi Tailscale.
- Quando accedi, Visual Studio (o VS Code) si apre con il tuo progetto.

## Installazione
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Alternativa autonoma (scegline una; non installarle entrambe): `claude plugin marketplace add Vobank/vobank-wake`, poi `claude plugin install wake@vobank-wake`.
Poi in Claude Code: `/wake:setup` — ti guida passo per passo e chiede prima di ogni modifica. Senza Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) con i comandi qui sotto (Python 3.9+).

## Comandi
| Comando | Cosa fa |
|---|---|
| `doctor` | Controllo del PC in sola lettura: scheda di rete cablata e relativo MAC, impostazioni di risveglio, avvio rapido, Desktop remoto e NLA, firewall, Tailscale, la voce di accesso; per ogni problema una correzione in una riga; passaggi del BIOS. `--json` per gli script. Il controllo del firewall richiede una richiesta di amministratore (altrimenti lo dice e stampa il comando); segnala ogni regola che fa entrare la porta 3389 da fuori di Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Prepara il PC (richiesta di amministratore): risveglio tramite la scheda cablata, avvio rapido disattivato, Desktop remoto con NLA, una regola del firewall solo per Tailscale (legata all'adattatore Tailscale, quindi Tailscale deve essere installato prima), ogni regola predefinita attiva di Desktop remoto (TCP e UDP, qualsiasi profilo) viene disattivata (la regola solo Tailscale la sostituisce; `undo` la riattiva), la voce di accesso. Un'impostazione che non si riesce a leggere resta intatta. Prima salva ogni vecchio valore nel registro, dove possono scrivere solo gli amministratori (`HKLM\SOFTWARE\Vobank\vobank-wake`, valore `undo`); si interrompe senza modifiche se il firewall non può essere letto; `--dry-run` mostra i comandi esatti. Un `--project` relativo viene risolto a partire dalla cartella in cui esegui il comando. Si rifiuta di attivare Desktop remoto finché un'altra regola del firewall può far entrare la porta 3389 da fuori di Tailscale (stampa ogni regola e il comando per disattivarla o restringerla; i passaggi restanti proseguono) e salta la voce di accesso se l'account con privilegi elevati non è quello che ha avviato il comando (stampa quale account riceve la voce; esegui `setup --project <folder> --logon-only` una volta senza diritti di amministratore: scrive solo quella voce e registra il suo undo in `HKCU\Software\Vobank\vobank-wake`; `undo --logon-only` la ripristina). |
| `undo [--dry-run]` | Ripristina ciò che `setup` ha registrato in `HKLM\SOFTWARE\Vobank\vobank-wake`. Un passaggio registrato che non corrisponde più a questo PC (per esempio un adattatore rinominato) viene saltato con un avviso, il resto viene ripristinato e il codice di uscita è 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Invia un magic packet da qualsiasi macchina della rete domestica. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | Sul dispositivo sempre acceso: scrive la configurazione con un segreto nuovo e stampa il link di abbinamento e il codice QR. |
| `relay serve` | Avvia il relay (si lega all'indirizzo Tailscale; `--lan` solo se vuoi davvero la rete domestica). |
| `relay status` | Mostra di nuovo la configurazione e il link di abbinamento. |
| `relay rotate` | Telefono perso: sostituisce solo il segreto, stampa il nuovo link di abbinamento e il codice QR. |

## Passaggi una tantum da fare tu
1. **BIOS/UEFI:** attiva *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; disattiva *ErP* / *EuP* / *Deep Sleep*.
2. **Cavo:** il risveglio via Wi-Fi funziona di rado; usa la scheda di rete cablata.
3. **Tailscale** sul PC e sul tuo telefono/laptop, stesso account (una chiave di sicurezza o la 2FA è una buona idea).
4. **Router o relay:** se l'app del tuo router ha il Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), inserisci il MAC che stampa `doctor`. I modem dei provider di solito non lo hanno: esegui il relay su un dispositivo sempre
   acceso (Android: Termux + `pkg install python`; Raspberry Pi: python3 è preinstallato).
5. **App Desktop remoto:** *Windows App* (Android, iOS, macOS) oppure `mstsc` su Windows, indirizzo = il nome Tailscale del PC.
   Desktop remoto richiede Windows Pro/Enterprise sul PC.

## Eseguire il relay su un dispositivo sempre acceso
Installa prima Tailscale su quel dispositivo, accedi con lo stesso account, poi esegui una volta `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` e scansiona il codice QR / apri il link sul telefono. `relay serve` ascolta solo sull'indirizzo
Tailscale del dispositivo (o sul loopback); senza `--lan` qualsiasi altro indirizzo `--bind` viene rifiutato. Se manca il comando `tailscale`
(Android), l'indirizzo si ricava chiedendo al sistema quale indirizzo di origine userebbe per
il `100.100.100.100` di Tailscale; quell'indirizzo di origine viene accettato solo se una connessione TCP a `100.100.100.100:53` (il resolver di Tailscale, che risponde solo all'interno del tuo tailnet) riesce entro 1 s, così l'indirizzo 100.64/10 di un operatore mobile non viene mai scambiato per Tailscale. Altrimenti passa `--bind <your Tailscale IPv4>`. Gli indirizzi IPv6 vengono rifiutati (solo IPv4). Ogni connessione deve consegnare la propria richiesta entro 10 s, e un indirizzo client può tenere al massimo 12 connessioni (32 in totale).

**Telefono Android (Termux).** Installa l'app *Tailscale* da Google Play e accedi (lascia attiva la sua VPN), installa
*Termux* (e *Termux:Boot*) da F-Droid, poi:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` impedisce ad Android di mettere Termux in sospensione (disattiva anche l'ottimizzazione della batteria per Termux e
Tailscale). Per avviarlo dopo un riavvio, crea `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
Dopo l'avvio il relay aspetta Tailscale (`--wait-tailscale 120` ripete la ricerca dell'indirizzo ogni 5 s fino a 120 s); se termina comunque, il ciclo lo riavvia dopo 30 s. Poi esegui `chmod +x ~/.termux/boot/vobank-wake`; apri Termux:Boot una volta perché Android lo autorizzi.

**Raspberry Pi / qualsiasi Linux (servizio utente systemd).** Dopo `relay init` crea `~/.config/systemd/user/vobank-wake.service`:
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
poi `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` e, perché giri senza accesso,
`sudo loginctl enable-linger $USER`. Log: `journalctl --user -u vobank-wake`. Se Tailscale parte dopo il relay
(il relay lo aspetta fino a 120 s, poi termina), `Restart=on-failure` lo riavvia.

**Telefono perso?** Rimuovilo prima dal tuo tailnet (console di amministrazione di Tailscale, Machines, il telefono, Remove: https://login.tailscale.com/admin/machines). Poi esegui `python -m vobank_wake relay rotate` sul dispositivo relay (sostituisce solo il segreto e mantiene porta, PC e il resto): il vecchio abbinamento smette subito di funzionare (il relay in esecuzione rilegge la propria configurazione alla richiesta successiva, senza riavvio); abbina il nuovo telefono con il nuovo codice QR. Se il telefono aveva salvato la password di Windows nell'app Desktop remoto, cambia anche quella password.

Se una richiesta fallisce con *the relay has just started*, la pagina attende qualche secondo e riprova da sola.

## Sicurezza
- Nulla viene aperto verso Internet: il relay ascolta sul suo indirizzo Tailscale; Desktop remoto solo da Tailscale.
- Il relay sa fare due cose: inviare un magic packet e dire se il PC è acceso. Le richieste sono firmate (il segreto
  non viene mai trasmesso), i replay vengono rifiutati, i risvegli sono limitati nella frequenza (6 ogni 10 minuti) e registrati nel log.
- Setup non tocca mai password, account o BitLocker e non disattiva mai il firewall; il controllo del firewall segnala le regole che possono far entrare Desktop remoto (in ingresso, attive, regole Allow che possono raggiungere TCP/UDP 3389, lette dall'archivio dei criteri attivo), non ogni porta aperta; `undo` ripristina ogni valore registrato (un passaggio che deve saltare viene indicato nell'output). La registrazione sta nel registro sotto HKLM (solo amministratori) e ogni valore viene verificato rispetto a una allowlist prima dell'uso.
- Limitazione: il comando con privilegi elevati esegue Python e il plugin da cartelle in cui puoi scrivere; un processo senza privilegi di amministratore che può modificare quei file potrebbe quindi cambiare ciò che gira con privilegi elevati; la registrazione in HKLM protegge i dati di undo, non il codice. Per una configurazione più solida installa Python per tutti gli utenti e il plugin in una cartella in cui possono scrivere solo gli amministratori.
- La tua password di Windows viene digitata solo nell'app Desktop remoto; questo strumento non la vede né la salva mai.

## Test
`python -m unittest discover -s tests -q`

Licenza: MIT.
