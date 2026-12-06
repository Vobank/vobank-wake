# Wake — 어디서든 PC를 켜고 계속 작업하세요

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [**한국어**](README.ko.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Українська](README.uk.md)

**웹사이트:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/ko/index.html) — Claude Code용 Vobank 플러그인을 한곳에서

PC가 꺼져 있고 집에 없습니다. 휴대폰에서 **PC 켜기**를 누르고 *켜짐*이라고 표시될 때까지 기다린 뒤,
원격 데스크톱(Remote Desktop)으로 연결해 Windows 비밀번호를 입력하면, Visual Studio가 이미 프로젝트를 연 채로 기다리고 있습니다.

Claude Code 플러그인 [Vobank](https://github.com/Vobank) 제품군의 일부입니다. 단독으로 동작하며,
[autopilot 휴대폰 앱](https://github.com/Vobank/claude-code-autopilot/tree/main/remote)에서도 이 버튼을 표시할 수 있습니다.
순수 Python 표준 라이브러리만 사용하며, 당사의 계정이나 클라우드는 필요 없습니다.

## 동작 방식

### 집에 기기가 없나요? 절전 + 체크인을 사용하세요 (어떤 공유기에서도 동작)
항상 켜져 있는 기기도 없고 공유기에 Wake-on-LAN도 없나요? PC를 **절전**(시스템 종료가 아님) 상태로 두고 체크인 모드를 켜세요:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- 사용자별 작업 스케줄러 작업이 N분마다(5-60, 기본값 10; "이 작업을 실행하기 위해 컴퓨터의 절전 모드 해제") PC를 절전에서 깨우고
  `checkin run`을 실행합니다. 이 작업은 [ntfy.sh](https://ntfy.sh)(HTTPS 기반 무료 게시/구독)의 작은 메일함을 읽습니다.
  휴대폰이 그곳에 깨우기 단어를 남겼다면 PC는 `--stay`시간(기본값 3) 동안 깨어 있고 같은 topic에
  "PC is awake"를 게시합니다. 그렇지 않으면 확인은 몇 초 만에 끝나고 Windows는 다시 절전합니다.
- `enable`은 휴대폰 버튼(링크와 QR 코드)을 출력합니다. 휴대폰에서 열고 Chrome 메뉴의 **홈 화면에
  추가**를 선택해 *Turn on PC*라는 이름을 붙이세요. 그 뒤에는 평소처럼 Tailscale을 통한 Remote Desktop을 사용합니다.
- BIOS 변경 없음, 공유기 변경 없음, 관리자 권한 없음, 저장된 비밀번호 없음(작업은 로그인한 동안에만 실행되므로
  로그아웃하지 말고 화면을 잠그세요).
- 절충점: 버튼을 누른 뒤 PC가 깨어나기까지 **최대 N분**이 걸립니다. 절전 상태는 약 2-5 W를 소비합니다. 완전한 **시스템 종료**는
  집에 기기가 없으면 깨울 수 없으니 절전을 사용하세요. 절전(S3 또는 모던 대기)과 AC 전원에서 허용된 깨우기 타이머가 필요합니다
  (`doctor --checkin`이 확인합니다). **절전 제한 시간**도 필요합니다("절전 모드 전환 시간"이 '해당 없음'이 아니어야 하며,
  30분을 권장합니다: `powercfg /change standby-timeout-ac 30`). 그렇지 않으면 깨어난 뒤 직접 절전시킬 때까지 PC가
  켜진 상태로 남습니다. 체크인 모드는 기존 S3 절전을 대상으로 하며, 모던 대기(S0ix)만 있는 PC에서는
  유지 기능이 절전을 인식하지 못할 수 있습니다(`doctor --checkin`이 경고합니다). 절전시키기 전에 `checkin release`를 실행하세요.
- 유지는 시간이 다 되었을 때, PC를 절전시켰을 때(유지하는 프로세스는 벽시계의 점프가 아니라 절전 시간을 세지 않는 Windows 시계로 이를 알아차리므로 시각 보정은 영향을 주지 않으며, 그 뒤 즉시 메일함을 한 번 더 확인하므로 그 절전 중에 누른 요청에도
  바로 응답합니다), 또는 `checkin release`로 끝납니다. `checkin disable`도 유지를 해제합니다. `enable`은 현재 메일함 내용을
  기준선으로 삼으므로 오래된 누름은 절대 동작을 일으키지 않습니다. 2 x `every` + 15분보다 오래된 누름(checkin.json의 `wake_grace`, 확인 한 번을 놓쳐도 견딥니다)은
  버려지며, 그 경과 시간은 ntfy 서버의 시계(HTTP `Date`)로 계산하므로 PC 시계가 틀려도 상관없습니다. PC가 로그아웃되어 있었거나 다시 시작 중이었다면 다시 누르세요. PC가 이미
  깨어 있을 때 누른 것은 유지가 끝난 뒤 무시되므로, 절전시킨 동작이 다음 확인에서 취소되지 않습니다.
- 그 밖의 명령: `checkin status`(마스킹된 topic, 작업, 마지막 확인, 마지막 깨우기), `checkin test`(깨우기 단어를 게시하고
  메일박스를 확인하고, 서버가 느리면 최대 두 번 더 다시 읽음), `checkin release`(유지 종료), `checkin disable [--forget]`, `checkin enable --rotate`(새 topic과 단어).
- 개인정보 및 보안: **topic이 비밀입니다.** topic을 가진 사람은 PC를 깨울 수만 있으며, 로그인에는 여전히
  Tailscale과 Windows 비밀번호가 필요합니다. ntfy.sh는 topic과 PC가 이를 폴링한다는 사실을 볼 수 있습니다. 이를 피하려면 자체 ntfy 서버와 함께 `--server`를 사용하세요.
  topic에 다른 것은 절대 넣지 마세요. 휴대폰 버튼의 링크는 비밀번호처럼 다루세요. `--rotate`로
  교체할 수 있습니다. topic과 깨우기 단어는 `%LOCALAPPDATA%\vobank-wake\checkin.json`(본인의 파일)에 있으며, 로그는
  그 옆의 `checkin.log`입니다.

### 항상 켜져 있는 기기가 있는 경우
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- 꺼진 PC는 홈 네트워크 **내부**에서 보낸 *매직 패킷*으로만 깨어납니다. 그래서 집에서 항상
  켜져 있는 무언가가 이를 보냅니다. **공유기**(많은 공유기가 앱에 Wake-on-LAN 버튼을 제공합니다)나 오래된 Android
  휴대폰, Raspberry Pi, NAS의 작은 **릴레이**입니다.
- Remote Desktop은 내 기기들 사이의 무료 사설 네트워크인 [Tailscale](https://tailscale.com) 안에서만 동작합니다.
  인터넷에는 **절대** 열리지 않습니다. 방화벽 규칙은 Tailscale 주소에서 오는 포트 3389만 허용합니다.
- 로그인하면 Visual Studio(또는 VS Code)가 프로젝트와 함께 열립니다.

## 설치
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
단독 대안(하나만 선택, 둘 다 설치하지 마세요): `claude plugin marketplace add Vobank/vobank-wake` 후 `claude plugin install wake@vobank-wake`.
그다음 Claude Code에서 `/wake:setup`을 실행하세요. 모든 단계를 안내하며 변경하기 전에 확인합니다. Claude Code 없이 사용하려면
아래 명령과 함께 `launcher/vobank-wake`(Windows: `launcher\vobank-wake.cmd`)를 사용하세요(Python 3.9+).

## 명령
| 명령 | 동작 |
|---|---|
| `doctor` | PC를 읽기 전용으로 점검합니다. 유선 네트워크 카드와 MAC, 깨우기 설정, 빠른 시작, Remote Desktop과 NLA, 방화벽, Tailscale, 로그인 항목을 확인하고, 문제마다 한 줄짜리 해결 방법과 BIOS 단계를 알려줍니다. 스크립트용 `--json`. 방화벽 점검에는 관리자 프롬프트가 필요합니다(없으면 그렇다고 알리고 명령을 출력합니다). Tailscale 밖에서 포트 3389를 들여보내는 모든 규칙을 표시합니다. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | PC를 준비합니다(관리자 프롬프트). 유선 카드로 깨우기, 빠른 시작 끄기, NLA를 사용한 Remote Desktop, Tailscale 전용 방화벽 규칙(Tailscale 어댑터에 바인딩되므로 Tailscale을 먼저 설치해야 함), 활성화된 모든 기본 Remote Desktop 규칙(TCP와 UDP, 모든 프로필)을 끄기(Tailscale 전용 규칙이 이를 대체하며, `undo`가 다시 켭니다), 로그인 항목. 읽을 수 없는 설정은 그대로 둡니다. 먼저 모든 이전 값을 관리자만 쓸 수 있는 레지스트리(`HKLM\SOFTWARE\Vobank\vobank-wake`, 값 `undo`)에 저장하며, 방화벽을 읽을 수 없으면 변경 없이 중단합니다. `--dry-run`은 정확한 명령을 보여줍니다. 상대 경로 `--project`는 명령을 실행한 폴더를 기준으로 합니다. 다른 방화벽 규칙이 Tailscale 밖에서 포트 3389를 들여보낼 수 있는 동안에는 Remote Desktop 켜기를 거부하며(각 규칙과 이를 비활성화하거나 제한하는 명령을 출력하고, 나머지 단계는 계속 실행됩니다), 권한이 상승된 계정이 명령을 시작한 계정이 아니면 로그인 항목을 건너뜁니다(어느 계정이 항목을 받는지 출력합니다. 관리자 권한 없이 `setup --project <folder> --logon-only`를 한 번 실행하세요. 그 항목만 쓰고 되돌리기 기록은 `HKCU\Software\Vobank\vobank-wake`에 보관하며, `undo --logon-only`가 원래대로 되돌립니다). |
| `undo [--dry-run]` | `setup`이 `HKLM\SOFTWARE\Vobank\vobank-wake`에 기록한 내용을 되돌립니다. 이 PC와 더 이상 맞지 않는 기록된 단계(예: 이름이 바뀐 어댑터)는 경고와 함께 건너뛰고, 나머지는 복원하며, 종료 코드는 1입니다. |
| `wake --mac <MAC> [--broadcast <addr>]` | 홈 네트워크의 아무 컴퓨터에서나 매직 패킷을 보냅니다. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | 항상 켜져 있는 기기에서: 새 시크릿으로 설정을 쓰고 페어링 링크와 QR을 출력합니다. |
| `relay serve` | 릴레이를 실행합니다(Tailscale 주소에 바인딩하며, `--lan`은 홈 네트워크를 정말 원할 때만 사용). |
| `relay status` | 설정과 페어링 링크를 다시 보여줍니다. |
| `relay rotate` | 휴대폰을 잃어버렸을 때: 시크릿만 교체하고 새 페어링 링크와 QR을 출력합니다. |

## 직접 해야 하는 일회성 단계
1. **BIOS/UEFI:** *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*를 켜고, *ErP* / *EuP* / *Deep Sleep*을 끄세요.
2. **케이블:** Wi-Fi로 깨우는 것은 거의 되지 않으니 유선 네트워크 카드를 사용하세요.
3. PC와 휴대폰/노트북에 **Tailscale**을 설치하고 같은 계정을 사용하세요(보안 키나 2FA를 권장합니다).
4. **공유기 또는 릴레이:** 공유기 앱에 Wake-on-LAN이 있다면(FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), `doctor`가 출력하는 MAC을 추가하세요. 통신사 케이블 모뎀에는 대개 없으니 항상 켜져 있는
   기기에서 릴레이를 실행하세요(Android: Termux + `pkg install python`, Raspberry Pi: python3가 사전 설치되어 있음).
5. **Remote Desktop 앱:** *Windows App*(Android, iOS, macOS) 또는 Windows의 `mstsc`, 주소 = PC의 Tailscale 이름.
   Remote Desktop을 받는 PC는 Windows Pro/Enterprise여야 합니다.

## 항상 켜져 있는 기기에서 릴레이 실행하기
먼저 그 기기에 Tailscale을 설치하고 같은 계정으로 로그인한 뒤, `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>`을 한 번 실행하고 QR을 스캔하거나 휴대폰에서 링크를 여세요. `relay serve`는
기기의 Tailscale 주소(또는 루프백)에서만 수신 대기합니다. `--lan` 없이는 다른 모든 `--bind` 주소가 거부됩니다. `tailscale`
명령이 없으면(Android), Tailscale의 `100.100.100.100`에 사용할 소스 주소를 시스템에 물어서 주소를 찾습니다.
그 소스 주소는 `100.100.100.100:53`(Tailscale 자체 리졸버로, tailnet 안에서만 응답)으로의 TCP 연결이 1초 안에 성공할 때만 받아들여지므로, 이동통신사의 100.64/10 주소를 Tailscale로 착각하는 일은 없습니다. 그렇지 않으면 `--bind <your Tailscale IPv4>`를 전달하세요. IPv6 주소는 거부됩니다(IPv4만). 각 연결은 10초 안에 요청을 전달해야 하며, 하나의 클라이언트 주소는 최대 12개의 연결(전체 32개)만 유지할 수 있습니다.

**Android 휴대폰(Termux).** Google Play에서 *Tailscale* 앱을 설치하고 로그인하세요(해당 VPN을 켜 두세요). F-Droid에서
*Termux*(와 *Termux:Boot*)를 설치한 뒤:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock`은 Android가 Termux를 절전시키지 못하게 합니다(Termux와 Tailscale의 배터리 최적화도
꺼 두세요). 재부팅 뒤에 자동으로 시작하려면 `~/.termux/boot/vobank-wake`를 만드세요:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
릴레이는 부팅 후 Tailscale을 기다립니다(`--wait-tailscale 120`은 최대 120초 동안 5초마다 주소 조회를 재시도합니다). 그래도 종료되면 루프가 30초 뒤에 다시 시작합니다. 그다음 `chmod +x ~/.termux/boot/vobank-wake`를 실행하고, Android가 허용하도록 Termux:Boot를 한 번 여세요.

**Raspberry Pi / 모든 Linux(systemd 사용자 서비스).** `relay init` 뒤에 `~/.config/systemd/user/vobank-wake.service`를 만드세요:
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
그다음 `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake`를 실행하고, 로그인 없이도 실행되도록
`sudo loginctl enable-linger $USER`를 실행하세요. 로그: `journalctl --user -u vobank-wake`. Tailscale이 릴레이보다 늦게 올라오면
(릴레이는 최대 120초 기다린 뒤 종료합니다), `Restart=on-failure`가 다시 시작합니다.

**휴대폰을 잃어버렸나요?** 먼저 tailnet에서 제거하세요(Tailscale 관리 콘솔, Machines, 해당 휴대폰, Remove: https://login.tailscale.com/admin/machines). 그다음 릴레이 기기에서 `python -m vobank_wake relay rotate`를 실행하세요(시크릿만 교체하고 포트, PC, 나머지는 유지합니다). 이전 페어링은 즉시 동작하지 않게 됩니다(실행 중인 릴레이가 다음 요청에서 설정을 다시 읽으므로 재시작은 필요 없습니다). 새 휴대폰은 새 QR로 페어링하세요. 휴대폰의 Remote Desktop 앱에 Windows 비밀번호가 저장되어 있었다면 그 비밀번호도 변경하세요.

요청이 *the relay has just started*로 실패하면 페이지가 몇 초 기다렸다가 스스로 다시 시도합니다.

## 보안
- 인터넷에는 아무것도 열리지 않습니다. 릴레이는 Tailscale 주소에서만 수신 대기하고, Remote Desktop은 Tailscale에서만 접근됩니다.
- 릴레이가 할 수 있는 일은 두 가지입니다. 매직 패킷을 보내는 것과 PC가 켜져 있는지 알려주는 것입니다. 요청은 서명되며(시크릿은
  전송되지 않습니다), 재전송은 거부되고, 깨우기는 속도가 제한되며(10분에 6회) 기록됩니다.
- Setup은 비밀번호, 계정, BitLocker를 절대 건드리지 않고 방화벽을 끄지도 않습니다. 방화벽 점검은 Remote Desktop을 들여보낼 수 있는 규칙(인바운드, 활성화됨, TCP/UDP 3389에 도달할 수 있는 Allow 규칙, 활성 정책 저장소에서 읽음)을 표시하며, 열려 있는 모든 포트를 표시하는 것은 아닙니다. `undo`는 기록한 모든 값을 복원합니다(건너뛰어야 하는 단계는 출력에 명시됩니다). 그 기록은 HKLM 아래 레지스트리(관리자 전용)에 있으며, 모든 값은 사용 전에 허용 목록과 대조됩니다.
- 제한: 권한이 상승된 명령은 쓰기 가능한 폴더에서 Python과 플러그인을 실행하므로, 그 파일을 바꿀 수 있는 비관리자 프로세스가 상승된 권한으로 실행되는 내용을 바꿀 수 있습니다. HKLM 기록은 되돌리기 데이터를 보호할 뿐 코드를 보호하지 않습니다. 더 강력한 구성을 원하면 Python은 모든 사용자용으로, 플러그인은 관리자만 쓸 수 있는 폴더에 설치하세요.
- Windows 비밀번호는 Remote Desktop 앱에만 입력합니다. 이 도구는 이를 보거나 저장하지 않습니다.

## 테스트
`python -m unittest discover -s tests -q`

라이선스: MIT.
