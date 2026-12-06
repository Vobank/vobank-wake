# Wake — bilgisayarınızı her yerden açın ve çalışmaya devam edin

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [**Türkçe**](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Web sitesi:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/tr/index.html) — Claude Code için tüm Vobank eklentileri tek yerde

Bilgisayarınız kapalı ve evde değilsiniz. Telefonunuzda **Bilgisayarı aç**'a basın, *açık* yazana kadar bekleyin,
Uzak Masaüstü (Remote Desktop) ile bağlanın, Windows parolanızı yazın — ve Visual Studio projenizle birlikte zaten açık.

Claude Code eklentilerinden oluşan [Vobank](https://github.com/Vobank) ailesinin parçası. Tek başına çalışır;
[autopilot telefon uygulaması](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) da düğmeyi gösterebilir.
Yalnızca Python standart kütüphanesi, bize ait hesap veya bulut yok.

## Nasıl çalışır

### Evde cihaz yok mu? Uyku + check-in kullanın (her yönlendiriciyle çalışır)
Sürekli açık bir cihazınız ve yönlendiricinizde Wake-on-LAN yok mu? Bilgisayarı **Uyku** moduna alın (Kapat değil) ve check-in modunu açın:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Kullanıcıya özel bir Görev Zamanlayıcı görevi, bilgisayarı her N dakikada bir Uyku'dan uyandırır (5-60, varsayılan 10; "Bu görevi çalıştırmak için
  bilgisayarı uyandır") ve `checkin run` çalıştırır. [ntfy.sh](https://ntfy.sh) üzerindeki küçük bir posta kutusunu okur (HTTPS üzerinden
  ücretsiz yayınla/abone ol). Telefonunuz oraya uyandırma sözcüğünü bıraktıysa bilgisayar `--stay` saat boyunca uyanık kalır (varsayılan 3) ve aynı topic'e
  "PC is awake" yazar; aksi halde kontrol saniyeler içinde biter ve Windows yeniden uyur.
- `enable` telefon düğmesini yazdırır (bir bağlantı ve bir QR kodu): telefonda açın, sonra Chrome menüsü, **Ana ekrana
  ekle**, adını *Turn on PC* yapın. Ardından her zamanki gibi Tailscale üzerinden Remote Desktop.
- BIOS değişikliği yok, yönlendirici değişikliği yok, yönetici hakkı yok, saklanan parola yok (görev yalnızca oturum açıkken
  çalışır, bu yüzden oturumu kapatmak yerine ekranı kilitleyin).
- Ödünler: bilgisayar, düğmeye bastıktan sonra **en fazla N dakika** içinde uyanır. Uyku yaklaşık 2-5 W çeker. Tam **Kapatma**,
  evde bir cihaz olmadan uyandırılamaz: Uyku'yu kullanın. Uyku (S3 veya modern standby) ve şebeke gücünde uyandırma zamanlayıcılarına
  izin verilmesi gerekir (`doctor --checkin` bunu denetler). Ayrıca bir **uyku zaman aşımı** gerekir ("Şu süre sonra uyut", Hiçbir zaman
  değil; 30 dakika önerilir: `powercfg /change standby-timeout-ac 30`), aksi halde uyanmadan sonra bilgisayar siz
  uykuya alana kadar açık kalır. Check-in modu klasik S3 uykusunu hedefler; yalnızca Modern Standby (S0ix) olan bir bilgisayarda
  tutma uykuyu fark etmeyebilir (`doctor --checkin` uyarır): uykuya almadan önce `checkin release` çalıştırın.
- Tutma, süre dolduğunda, bilgisayarı uykuya aldığınızda (tutan süreç bunu duvar saatindeki bir sıçramayla değil, Windows'un uykuyu saymayan saatiyle fark eder, bu yüzden saat düzeltmeleri önemli değildir; ardından hemen posta kutusuna bir kez daha bakar, böylece o uyku sırasında yapılan bir basış
  hemen yanıtlanır) veya `checkin release` ile sona erer. `checkin disable` de onu bırakır. `enable`, posta kutusunun mevcut içeriğini
  başlangıç noktası olarak alır, böylece eski basışlar hiçbir zaman tetiklemez. 2 x `every` + 15 dakikadan eski bir basış (checkin.json içinde `wake_grace`; bir kaçırılan
  kontrolü atlatır) atılır, yaşı ntfy sunucusunun saatinden (HTTP `Date`) alınır, bu yüzden bilgisayar saatinin yanlış olması önemli değildir: bilgisayarın oturumu kapalıysa veya yeniden başlıyorsa tekrar basın. Bilgisayar
  zaten uyanıkken yapılan basışlar, tutma bittikten sonra yok sayılır, böylece uykuya almanız bir sonraki kontrolde geri alınmaz.
- Diğer komutlar: `checkin status` (maskelenmiş topic, görev, son kontrol, son uyanma), `checkin test` (uyandırma sözcüğünü yayınlar
  ve posta kutusunu kontrol eder, sunucu yavaşsa en fazla iki kez daha yeniden okur), `checkin release` (tutmayı bitirir), `checkin disable [--forget]`, `checkin enable --rotate` (yeni topic ve sözcük).
- Gizlilik ve güvenlik: **topic gizli bilgidir.** Ona sahip olan yalnızca bilgisayarı uyandırabilir: oturum açmak yine
  Tailscale ve Windows parolasını gerektirir. ntfy.sh topic'i ve bilgisayarın onu sorguladığını görür; bunu önlemek için kendi ntfy
  sunucunuzla `--server` kullanın. Topic'e asla başka bir şey koymayın. Telefon düğmesinin bağlantısına parola gibi davranın; `--rotate`
  onu değiştirir. Topic ve uyandırma sözcüğü `%LOCALAPPDATA%\vobank-wake\checkin.json` içinde durur (kendi dosyanız); günlük
  yanındaki `checkin.log` dosyasıdır.

### Sürekli açık bir cihazla
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Kapalı bir bilgisayar yalnızca ev ağınızın **içinde** gönderilen bir *sihirli paket* ile uyanır. Bu yüzden evde sürekli açık olan bir şey
  onu gönderir: **yönlendiriciniz** (çoğunun uygulamasında bir Wake-on-LAN düğmesi vardır) veya eski bir Android telefonda, bir Raspberry Pi'de
  ya da bir NAS'ta çalışan küçük bir **relay**.
- Remote Desktop yalnızca kendi cihazlarınız arasındaki ücretsiz özel ağ olan [Tailscale](https://tailscale.com) içinde çalışır.
  İnternete **asla** açılmaz: güvenlik duvarı kuralı 3389 numaralı bağlantı noktasına yalnızca Tailscale adreslerinden izin verir.
- Oturum açtığınızda Visual Studio (veya VS Code) projenizle birlikte açılır.

## Kurulum
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Bağımsız alternatif (birini seçin; ikisini birden kurmayın): `claude plugin marketplace add Vobank/vobank-wake`, ardından `claude plugin install wake@vobank-wake`.
Sonra Claude Code içinde: `/wake:setup` — her adımda size rehberlik eder ve her değişiklikten önce sorar. Claude Code olmadan:
aşağıdaki komutlarla `launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) (Python 3.9+).

## Komutlar
| Komut | Ne yapar |
|---|---|
| `doctor` | Bilgisayarın salt okunur denetimi: kablolu ağ kartı ve MAC adresi, uyandırma ayarları, hızlı başlatma, Remote Desktop ve NLA, güvenlik duvarı, Tailscale, oturum açma girdisi; her sorun için tek satırlık bir çözüm; BIOS adımları. Betikler için `--json`. Güvenlik duvarı denetimi bir yönetici istemi gerektirir (aksi halde bunu söyler ve komutu yazdırır); 3389 numaralı bağlantı noktasını Tailscale dışından içeri alan her kuralı işaretler. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Bilgisayarı hazırlar (yönetici istemi): kablolu kartta uyandırma, hızlı başlatma kapalı, NLA ile Remote Desktop, yalnızca Tailscale için bir güvenlik duvarı kuralı (Tailscale bağdaştırıcısına bağlıdır, bu yüzden Tailscale önce kurulu olmalıdır), etkin olan her hazır Remote Desktop kuralı (TCP ve UDP, herhangi bir profil) kapatılır (yalnızca Tailscale kuralı onların yerini alır; `undo` onları yeniden açar), oturum açma girdisi. Okunamayan bir ayara dokunulmaz. Önce her eski değeri, yalnızca yöneticilerin yazabildiği kayıt defterine kaydeder (`HKLM\SOFTWARE\Vobank\vobank-wake`, değer `undo`); güvenlik duvarı okunamazsa hiçbir değişiklik yapmadan durur; `--dry-run` tam komutları gösterir. Göreli bir `--project`, komutu çalıştırdığınız klasöre göre alınır. Başka bir güvenlik duvarı kuralı 3389 numaralı bağlantı noktasını Tailscale dışından içeri alabildiği sürece Remote Desktop'ı açmayı reddeder (her kuralı ve onu devre dışı bırakma veya sınırlama komutunu yazdırır; diğer adımlar yine çalışır) ve yükseltilmiş hesap komutu başlatan hesap değilse oturum açma girdisini atlar (girdiyi hangi hesabın alacağını yazdırır; yönetici hakkı olmadan bir kez `setup --project <folder> --logon-only` çalıştırın: yalnızca o girdiyi yazar ve geri alma kaydını `HKCU\Software\Vobank\vobank-wake` içinde tutar; `undo --logon-only` onu geri koyar). |
| `undo [--dry-run]` | `setup`'ın `HKLM\SOFTWARE\Vobank\vobank-wake` içine kaydettiklerini geri koyar. Artık bu bilgisayarla uyuşmayan kayıtlı bir adım (örneğin yeniden adlandırılmış bir bağdaştırıcı) uyarıyla atlanır, geri kalanı geri yüklenir ve çıkış kodu 1 olur. |
| `wake --mac <MAC> [--broadcast <addr>]` | Ev ağındaki herhangi bir makineden sihirli paket gönderir. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | Sürekli açık cihazda: yeni bir gizli anahtarla yapılandırmayı yazar ve eşleştirme bağlantısını ve QR kodunu yazdırır. |
| `relay serve` | Relay'i çalıştırır (Tailscale adresine bağlanır; `--lan` yalnızca ev ağını gerçekten istiyorsanız). |
| `relay status` | Yapılandırmayı ve eşleştirme bağlantısını yeniden gösterir. |
| `relay rotate` | Telefon kayboldu: yalnızca gizli anahtarı değiştirir, yeni eşleştirme bağlantısını ve QR kodunu yazdırır. |

## Kendinizin yaptığı tek seferlik adımlar
1. **BIOS/UEFI:** *Wake on LAN* / *Power On By PCI-E* / *Resume by PME* seçeneklerini açın; *ErP* / *EuP* / *Deep Sleep* seçeneklerini kapatın.
2. **Kablo:** Wi-Fi ile uyandırma nadiren çalışır; kablolu ağ kartını kullanın.
3. Bilgisayarda ve telefonunuzda/dizüstünüzde **Tailscale**, aynı hesap (güvenlik anahtarı veya 2FA iyi bir fikirdir).
4. **Yönlendirici veya relay:** yönlendiricinizin uygulamasında Wake-on-LAN varsa (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), `doctor`'ın yazdırdığı MAC adresini ekleyin. Operatör kablo modemlerinde genellikle yoktur: relay'i sürekli açık bir
   cihazda çalıştırın (Android: Termux + `pkg install python`; Raspberry Pi: python3 önceden kuruludur).
5. **Remote Desktop uygulaması:** *Windows App* (Android, iOS, macOS) veya Windows'ta `mstsc`, adres = bilgisayarın Tailscale adı.
   Remote Desktop, bilgisayarda Windows Pro/Enterprise gerektirir.

## Relay'i sürekli açık bir cihazda çalıştırma
Önce o cihaza Tailscale kurun, aynı hesapla oturum açın, sonra bir kez `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` çalıştırın ve QR'ı tarayın / bağlantıyı telefonunuzda açın. `relay serve` yalnızca
cihazın Tailscale adresinde (veya loopback'te) dinler; `--lan` olmadan başka her `--bind` adresi reddedilir. `tailscale`
komutu yoksa (Android), adres, sisteme Tailscale'in `100.100.100.100` adresi için hangi kaynak adresi kullanacağı sorularak bulunur;
bu kaynak adresi yalnızca `100.100.100.100:53` adresine (Tailscale'in kendi çözümleyicisi, yalnızca tailnet'iniz içinde yanıt verir) bir TCP bağlantısı 1 sn içinde başarılı olursa kabul edilir, böylece bir mobil operatörün 100.64/10 adresi asla Tailscale sanılmaz. Aksi halde `--bind <your Tailscale IPv4>` verin. IPv6 adresleri reddedilir (yalnızca IPv4). Her bağlantı isteğini 10 sn içinde iletmelidir ve bir istemci adresi en fazla 12 bağlantı tutabilir (toplamda 32).

**Android telefon (Termux).** Google Play'den *Tailscale* uygulamasını kurun ve oturum açın (VPN'ini açık tutun), F-Droid'den
*Termux*'u (ve *Termux:Boot*'u) kurun, sonra:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock`, Android'in Termux'u uykuya almasını engeller (Termux ve Tailscale için pil optimizasyonunu da
kapatın). Yeniden başlatmadan sonra başlatmak için `~/.termux/boot/vobank-wake` dosyasını oluşturun:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
Relay, açılıştan sonra Tailscale'i bekler (`--wait-tailscale 120` adres aramasını 120 sn'ye kadar her 5 sn'de bir yeniler); yine de çıkarsa döngü onu 30 sn sonra yeniden başlatır. Sonra `chmod +x ~/.termux/boot/vobank-wake` çalıştırın; Android'in izin vermesi için Termux:Boot'u bir kez açın.

**Raspberry Pi / herhangi bir Linux (systemd kullanıcı servisi).** `relay init` sonrasında `~/.config/systemd/user/vobank-wake.service` dosyasını oluşturun:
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
sonra `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` ve oturum açmadan çalışması için
`sudo loginctl enable-linger $USER`. Günlükler: `journalctl --user -u vobank-wake`. Tailscale relay'den sonra açılırsa
(relay onu 120 sn'ye kadar bekler, sonra çıkar), `Restart=on-failure` onu yeniden başlatır.

**Telefonu mu kaybettiniz?** Önce onu tailnet'inizden kaldırın (Tailscale yönetim konsolu, Machines, telefon, Remove: https://login.tailscale.com/admin/machines). Sonra relay cihazında `python -m vobank_wake relay rotate` çalıştırın (yalnızca gizli anahtarı değiştirir; bağlantı noktasını, bilgisayarı ve geri kalanı korur): eski eşleştirme hemen çalışmaz olur (çalışan relay yapılandırmasını bir sonraki istekte yeniden okur, yeniden başlatma gerekmez); yeni telefonu yeni QR ile eşleştirin. Telefonda Windows parolası Remote Desktop uygulamasında kayıtlıysa o parolayı da değiştirin.

Bir istek *the relay has just started* hatasıyla başarısız olursa sayfa birkaç saniye bekler ve kendiliğinden yeniden dener.

## Güvenlik
- İnternete hiçbir şey açılmaz: relay Tailscale adresinde dinler; Remote Desktop yalnızca Tailscale'den.
- Relay iki şey yapabilir: sihirli paket göndermek ve bilgisayarın açık olup olmadığını söylemek. İstekler imzalıdır (gizli anahtar
  hiçbir zaman iletilmez), tekrarlar reddedilir, uyandırmalar hız sınırlıdır (10 dakikada 6) ve günlüğe kaydedilir.
- Setup parolalara, hesaplara veya BitLocker'a asla dokunmaz ve güvenlik duvarını asla kapatmaz; güvenlik duvarı denetimi Remote Desktop'ı içeri alabilecek kuralları işaretler (gelen, etkin, TCP/UDP 3389'a ulaşabilen Allow kuralları, etkin ilke deposundan okunur), her açık bağlantı noktasını değil; `undo` kaydettiği her değeri geri yükler (atlamak zorunda kaldığı bir adım çıktısında belirtilir). Kaydı, kayıt defterinde HKLM altında durur (yalnızca yöneticiler) ve her değer kullanılmadan önce bir izin listesine karşı denetlenir.
- Sınır: yükseltilmiş komut Python'u ve eklentiyi yazabildiğiniz klasörlerden çalıştırır, bu yüzden bu dosyaları değiştirebilen yönetici olmayan bir süreç, yükseltilmiş çalışanı değiştirebilir; HKLM kaydı geri alma verisini korur, kodu değil. Daha güçlü bir kurulum için Python'u tüm kullanıcılar için, eklentiyi ise yalnızca yöneticilerin yazabildiği bir klasöre kurun.
- Windows parolanız yalnızca Remote Desktop uygulamasına yazılır; bu araç onu asla görmez veya saklamaz.

## Testler
`python -m unittest discover -s tests -q`

Lisans: MIT.
