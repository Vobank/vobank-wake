# Wake — bilgisayarınızı her yerden açın ve çalışmaya devam edin

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [**Türkçe**](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Web sitesi:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/tr/index.html) — Claude Code için tüm Vobank eklentileri tek yerde

Bilgisayarınız kapalı ve evde değilsiniz. Telefonunuzda **Bilgisayarı aç** düğmesine basın, *açık* yazana kadar bekleyin,
Uzak Masaüstü ile bağlanın, Windows parolanızı yazın — ve Visual Studio projenizle birlikte zaten açık.

Claude Code eklentilerinden oluşan [Vobank](https://github.com/Vobank) ailesinin bir parçasıdır. Tek başına çalışır;
[autopilot telefon uygulaması](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) da bu düğmeyi gösterebilir.
Yalnızca Python standart kütüphanesi; bize ait hesap ya da bulut yok.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Ne yapar
- Bilgisayarınızı telefondan tek düğmeyle açar; ardından Uzak Masaüstü ile bağlanırsınız ve projeniz açılır.
- Evde sürekli açık bir cihazla (yönlendiricinizin Wake-on-LAN özelliği veya küçük bir röle) ya da Uyku + check-in ile herhangi bir yönlendiriciyle çalışır.
- Uzak Masaüstü yalnızca Tailscale üzerinden erişilebilir; internete hiçbir şey açılmaz.
- `doctor` bilgisayarı denetler, `setup` hazırlar ve `undo` her şeyi eski hâline getirir.

## Gereksinimler
Windows bilgisayar (Uzak Masaüstü için Pro/Enterprise), bilgisayarda ve telefonda Tailscale, Python 3.9+; bize ait hesap ya da bulut yok.

## Kurulum
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Ardından Claude Code içinde `/wake:setup` komutunu çalıştırın. Diğer kurulum yolları (bağımsız eklenti, Claude Code olmadan): [kılavuza](docs/guide.md#install) (İngilizce) bakın.

## Kullanım
| Komut | Ne yapar |
|---|---|
| `doctor` | Bilgisayarın salt okunur denetimi; her sorun için bir çözüm sunar |
| `setup --project <folder>` | Bilgisayarı hazırlar (her değişiklikten önce sorar); `undo` geri alır |
| `wake --mac <MAC>` | Ev ağından bir magic packet gönderir |
| `relay init` / `serve` | Sürekli açık bir cihazda rölenin kurulumunu yapar ve çalıştırır |
| `checkin enable` | Herhangi bir yönlendirici için Uyku + check-in modu |

## Belgeler
- [Kılavuz: her şey ayrıntılı](docs/guide.md) (İngilizce)
- [Yönlendiriciler](docs/routers.md)
- [Mimari](docs/architecture.md)
- [Güvenlik politikası](SECURITY.md)

Lisans: MIT.
