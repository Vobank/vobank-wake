# Wake — 어디서든 PC를 켜고 계속 작업하세요

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [**한국어**](README.ko.md)

**웹사이트:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/ko/index.html) — Claude Code용 Vobank 플러그인을 한곳에서

PC는 꺼져 있고 당신은 집에 없습니다. 휴대폰에서 **PC 켜기**를 누르고 *켜짐*이 표시될 때까지 기다린 다음,
원격 데스크톱으로 연결해 Windows 비밀번호를 입력하면 — Visual Studio가 이미 프로젝트와 함께 열려 있습니다.

Claude Code 플러그인 [Vobank](https://github.com/Vobank) 제품군의 일부입니다. 단독으로 동작하며,
[autopilot 휴대폰 앱](https://github.com/Vobank/claude-code-autopilot/tree/main/remote)에서도 이 버튼을 표시할 수 있습니다.
순수 Python 표준 라이브러리만 사용하며, 계정도 우리 쪽 클라우드도 필요 없습니다.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## 하는 일
- 휴대폰의 버튼 하나로 PC를 켭니다. 그다음 원격 데스크톱으로 연결하면 프로젝트가 열립니다.
- 집에 항상 켜져 있는 장치(공유기의 Wake-on-LAN 또는 작은 릴레이)와 함께 쓰거나, 절전 + 체크인 방식으로 어떤 공유기에서도 동작합니다.
- 원격 데스크톱은 Tailscale을 통해서만 접속할 수 있으며, 인터넷에는 아무것도 열리지 않습니다.
- `doctor`는 PC를 점검하고, `setup`은 PC를 준비하고, `undo`는 모든 것을 원래대로 되돌립니다.

## 요구 사항
Windows PC(원격 데스크톱은 Pro/Enterprise), PC와 휴대폰의 Tailscale, Python 3.9+. 계정도 우리 쪽 클라우드도 필요 없습니다.

## 설치
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
그런 다음 Claude Code에서 `/wake:setup`을 실행하세요. 다른 설치 방법(독립 실행형 플러그인, Claude Code 없이)은 [가이드](docs/guide.md#install)(영어)를 참고하세요.

## 사용법
| 명령 | 하는 일 |
|---|---|
| `doctor` | PC를 읽기 전용으로 점검하고, 문제마다 해결 방법을 알려 줍니다 |
| `setup --project <folder>` | PC를 준비합니다(변경할 때마다 먼저 묻습니다). `undo`로 되돌립니다 |
| `wake --mac <MAC>` | 가정 내 네트워크에서 매직 패킷을 보냅니다 |
| `relay init` / `serve` | 항상 켜져 있는 장치에서 릴레이를 설정하고 실행합니다 |
| `checkin enable` | 어떤 공유기에서든 쓸 수 있는 절전 + 체크인 모드 |

## 문서
- [가이드: 모든 것을 자세히](docs/guide.md)(영어)
- [공유기](docs/routers.md)
- [아키텍처](docs/architecture.md)
- [보안 정책](SECURITY.md)

라이선스: MIT.
