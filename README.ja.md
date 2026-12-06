# Wake — どこからでもPCの電源を入れて作業を続ける

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [**日本語**](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**ウェブサイト:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/ja/index.html) — Claude Code 向け Vobank プラグインをまとめて紹介

PCの電源は切れていて、あなたは家にいません。スマートフォンで **PCを起動** を押し、*起動中* と表示されるまで待ち、
リモートデスクトップ(Remote Desktop)で接続し、Windowsのパスワードを入力すると、Visual Studioがすでにプロジェクトを開いた状態で待っています。

Claude Codeプラグインの [Vobank](https://github.com/Vobank) ファミリーの一部です。単体で動作し、
[autopilotのスマートフォンアプリ](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) にもこのボタンを表示できます。
Pythonの標準ライブラリのみを使用し、当方のアカウントやクラウドは不要です。

## 仕組み

### 自宅にデバイスがない場合は、スリープ + チェックインを使います(どのルーターでも動作)
常時稼働のデバイスもルーターのWake-on-LANもない場合は、PCを **スリープ**(シャットダウンではなく)にして、チェックインモードを有効にします:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- ユーザー単位のタスクスケジューラのタスクが、N分ごと(5〜60、既定は10。「タスクを実行するためにコンピューターのスリープを解除する」)にPCをスリープから復帰させ、
  `checkin run` を実行します。このタスクは [ntfy.sh](https://ntfy.sh)(HTTPS上の無料のパブリッシュ/サブスクライブ)にある小さなメールボックスを読みます。
  スマートフォンがそこにウェイクワードを置いていれば、PCは `--stay` 時間(既定は3)起きたままになり、同じtopicに
  「PC is awake」と投稿します。置かれていなければ、確認は数秒で終わり、Windowsは再びスリープします。
- `enable` はスマートフォン用のボタン(リンクとQRコード)を表示します。スマートフォンで開き、Chromeのメニューから **ホーム画面に
  追加** を選び、*Turn on PC* という名前を付けます。その後はいつもどおりTailscale経由でRemote Desktopを使います。
- BIOSの変更、ルーターの変更、管理者権限、保存されたパスワードは不要です(タスクはサインインしている間だけ動くので、
  サインアウトではなく画面ロックにしてください)。
- トレードオフ: ボタンを押してから、PCが起きるまで **最大N分** かかります。スリープの消費電力は約2〜5 Wです。完全な **シャットダウン** は、
  自宅にデバイスがなければ復帰させられません。スリープを使ってください。スリープ(S3またはモダンスタンバイ)と、AC電源時のウェイクタイマーの許可が必要です
  (`doctor --checkin` が確認します)。また **スリープまでの時間** も必要です(「スリープする時間」が「なし」ではないこと。30分を推奨:
  `powercfg /change standby-timeout-ac 30`)。そうしないと、復帰後はスリープさせるまでPCが起きたままになります。チェックインモードは従来のS3スリープを対象としており、
  モダンスタンバイ(S0ix)のみのPCでは、保持がスリープに気づかないことがあります(`doctor --checkin` が警告します)。スリープさせる前に `checkin release` を実行してください。
- 保持は、時間が切れたとき、PCをスリープさせたとき(保持するプロセスは、壁時計の跳びではなくWindowsのスリープを含まない時計で気づくので、時刻補正は影響しません。その後すぐにメールボックスをもう一度確認するため、そのスリープ中に押された操作には
  すぐに応答します)、または `checkin release` で終わります。`checkin disable` でも解除されます。`enable` は現在のメールボックスの内容を
  基準として取り込むので、古い操作が発動することはありません。2 x `every` + 15分より古い操作(checkin.jsonの `wake_grace`。確認を1回逃しても耐えます)は
  破棄され、その経過時間はntfyサーバーの時計(HTTPの `Date`)から取るため、PCの時計が狂っていても問題ありません。PCがサインアウト中や再起動中だった場合は、もう一度押してください。PCがすでに
  起きている間に押された操作は、保持が終わった後に無視されるので、スリープさせた操作が次の確認で取り消されることはありません。
- その他のコマンド: `checkin status`(topicはマスク表示、タスク、最後の確認、最後の復帰)、`checkin test`(ウェイクワードを投稿して
  メールボックスを確認し、サーバーの反映が遅ければ最大2回まで再読込)、`checkin release`(保持を終了)、`checkin disable [--forget]`、`checkin enable --rotate`(新しいtopicとワード)。
- プライバシーとセキュリティ: **topicが秘密です。** topicを知っていてもできるのはPCを起こすことだけで、サインインには引き続き
  TailscaleとWindowsのパスワードが必要です。ntfy.shはtopicと、PCがそれをポーリングしていることを見ます。これを避けるには、自前のntfyサーバーを `--server` で指定してください。
  topicにそれ以外のものを入れないでください。スマートフォンのボタンのリンクはパスワードと同様に扱ってください。`--rotate` で
  置き換えられます。topicとウェイクワードは `%LOCALAPPDATA%\vobank-wake\checkin.json`(あなた自身のファイル)にあり、ログは
  その隣の `checkin.log` です。

### 常時稼働のデバイスがある場合
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- 電源が切れたPCは、ホームネットワークの **内側** で送られた *マジックパケット* でのみ起動します。そのため、自宅で常に
  動いている何かが送ります。**ルーター**(多くはアプリにWake-on-LANボタンがあります)か、古いAndroidスマートフォン、Raspberry Pi、NAS上の小さな **リレー** です。
- Remote Desktopは [Tailscale](https://tailscale.com)(自分のデバイス同士をつなぐ無料のプライベートネットワーク)の内側でのみ動作します。
  インターネットには **決して** 公開されません。ファイアウォールのルールは、Tailscaleのアドレスからのポート3389のみを許可します。
- サインインすると、Visual Studio(またはVS Code)がプロジェクトを開きます。

## インストール
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
単独版の代替(どちらか一方のみ。両方は入れないでください): `claude plugin marketplace add Vobank/vobank-wake` の後に `claude plugin install wake@vobank-wake`。
その後Claude Codeで `/wake:setup` を実行します。すべての手順を案内し、変更の前に確認します。Claude Codeを使わない場合は、
`launcher/vobank-wake`(Windowsでは `launcher\vobank-wake.cmd`)に下記のコマンドを渡します(Python 3.9以上)。

## コマンド
| コマンド | 内容 |
|---|---|
| `doctor` | PCの読み取り専用チェック: 有線ネットワークカードとそのMAC、復帰の設定、高速スタートアップ、Remote DesktopとNLA、ファイアウォール、Tailscale、サインインのエントリ。問題ごとに1行の修正方法と、BIOSの手順を表示します。スクリプト向けに `--json`。ファイアウォールのチェックには管理者のプロンプトが必要です(なければその旨とコマンドを表示します)。Tailscale以外からポート3389を通すすべてのルールを指摘します。 |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | PCを準備します(管理者のプロンプト): 有線カードでの復帰、高速スタートアップをオフ、NLA付きのRemote Desktop、Tailscale専用のファイアウォールルール(Tailscaleアダプターにバインドされるため、先にTailscaleのインストールが必要)、有効な標準のRemote Desktopルール(TCPとUDP、すべてのプロファイル)をすべてオフにします(Tailscale専用ルールが代わりになります。`undo` で元に戻ります)、サインインのエントリ。読み取れない設定には手を付けません。管理者のみが書き込めるレジストリ(`HKLM\SOFTWARE\Vobank\vobank-wake`、値 `undo`)に、まず古い値をすべて保存します。ファイアウォールを読み取れない場合は、変更せずに停止します。`--dry-run` は正確なコマンドを表示します。相対パスの `--project` は、コマンドを実行したフォルダーを基準にします。Tailscale以外からポート3389を通せる別のファイアウォールルールがある間は、Remote Desktopの有効化を拒否します(各ルールと、それを無効化または制限するコマンドを表示し、他の手順は実行されます)。また、昇格したアカウントがコマンドを起動したアカウントと異なる場合は、サインインのエントリをスキップします(どのアカウントがエントリを受け取るかを表示します。管理者権限なしで `setup --project <folder> --logon-only` を1回実行してください。そのエントリだけを書き込み、元に戻すための記録は `HKCU\Software\Vobank\vobank-wake` に保持します。`undo --logon-only` で元に戻ります)。 |
| `undo [--dry-run]` | `setup` が `HKLM\SOFTWARE\Vobank\vobank-wake` に記録した内容を元に戻します。このPCと一致しなくなった記録済みの手順(たとえばアダプター名の変更)は警告付きでスキップされ、残りは復元され、終了コードは1になります。 |
| `wake --mac <MAC> [--broadcast <addr>]` | ホームネットワーク内の任意のマシンからマジックパケットを送ります。 |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | 常時稼働のデバイスで、新しいシークレットで設定を書き込み、ペアリングのリンクとQRを表示します。 |
| `relay serve` | リレーを実行します(Tailscaleのアドレスにバインドします。`--lan` はホームネットワークを本当に使いたい場合のみ)。 |
| `relay status` | 設定とペアリングのリンクを再表示します。 |
| `relay rotate` | スマートフォンを紛失した場合: シークレットだけを置き換え、新しいペアリングのリンクとQRを表示します。 |

## 自分で行う一度きりの手順
1. **BIOS/UEFI:** *Wake on LAN* / *Power On By PCI-E* / *Resume by PME* をオンにし、*ErP* / *EuP* / *Deep Sleep* をオフにします。
2. **ケーブル:** Wi-Fiでの復帰はほとんど動作しません。有線のネットワークカードを使ってください。
3. PCとスマートフォン/ノートPCに **Tailscale** を入れ、同じアカウントを使います(セキュリティキーか2FAを推奨します)。
4. **ルーターまたはリレー:** ルーターのアプリにWake-on-LANがある場合(FRITZ!Box、Keenetic、ASUS、TP-Link Deco/Tether、MikroTik、
   OpenWrt)、`doctor` が表示するMACを追加します。プロバイダーのケーブルモデムには通常ありません。その場合は常時稼働のデバイスで
   リレーを動かします(Android: Termux + `pkg install python`。Raspberry Pi: python3は最初から入っています)。
5. **Remote Desktopアプリ:** *Windows App*(Android、iOS、macOS)またはWindowsの `mstsc`。アドレスはPCのTailscale名です。
   Remote Desktopを受ける側のPCは、Windows ProまたはEnterpriseが必要です。

## 常時稼働のデバイスでリレーを動かす
まずそのデバイスにTailscaleをインストールし、同じアカウントでサインインしてから、`relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` を1回実行し、QRを読み取るかスマートフォンでリンクを開きます。`relay serve` は、
デバイスのTailscaleアドレス(またはループバック)でのみ待ち受けます。`--lan` がなければ、それ以外の `--bind` アドレスは拒否されます。`tailscale`
コマンドがない場合(Android)、Tailscaleの `100.100.100.100` に対して使われる送信元アドレスをシステムに問い合わせてアドレスを見つけます。
その送信元アドレスは、`100.100.100.100:53`(Tailscale自身のリゾルバーで、tailnet内でのみ応答します)へのTCP接続が1秒以内に成功した場合にのみ受け入れられるため、携帯電話事業者の100.64/10のアドレスをTailscaleと取り違えることはありません。そうでない場合は `--bind <your Tailscale IPv4>` を渡してください。IPv6アドレスは拒否されます(IPv4のみ)。各接続は10秒以内にリクエストを送る必要があり、1つのクライアントアドレスが保持できる接続は最大12(合計32)です。

**Androidスマートフォン(Termux)。** Google Playから *Tailscale* アプリをインストールしてサインインし(そのVPNはオンのままにします)、F-Droidから
*Termux*(と *Termux:Boot*)をインストールして、次を実行します:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` は、AndroidがTermuxをスリープさせるのを防ぎます(TermuxとTailscaleのバッテリー最適化もオフにしてください)。
再起動後に自動で開始するには、`~/.termux/boot/vobank-wake` を作成します:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
リレーは起動後にTailscaleを待ちます(`--wait-tailscale 120` は、最長120秒間、5秒ごとにアドレスの検索を再試行します)。それでも終了した場合は、ループが30秒後に再起動します。その後 `chmod +x ~/.termux/boot/vobank-wake` を実行し、Androidが許可するようTermux:Bootを一度開いてください。

**Raspberry Pi / 任意のLinux(systemdのユーザーサービス)。** `relay init` の後、`~/.config/systemd/user/vobank-wake.service` を作成します:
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
次に `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` を実行し、ログインなしで動くように
`sudo loginctl enable-linger $USER` を実行します。ログは `journalctl --user -u vobank-wake` で見られます。Tailscaleがリレーより後に起動した場合
(リレーは最長120秒待ってから終了します)、`Restart=on-failure` が再起動します。

**スマートフォンを紛失した場合は?** まず、tailnetからそれを削除します(Tailscaleの管理コンソール、Machines、そのスマートフォン、Remove: https://login.tailscale.com/admin/machines)。次に、リレーのデバイスで `python -m vobank_wake relay rotate` を実行します(シークレットだけを置き換え、ポート、PC、その他は保持します)。古いペアリングはすぐに使えなくなります(動作中のリレーは次のリクエストで設定を再読み込みするため、再起動は不要です)。新しいスマートフォンは新しいQRでペアリングしてください。スマートフォンのRemote DesktopアプリにWindowsのパスワードを保存していた場合は、そのパスワードも変更してください。

リクエストが *the relay has just started* で失敗した場合、ページは数秒待って自動的にもう一度試します。

## セキュリティ
- インターネットには何も公開されません。リレーはTailscaleのアドレスで待ち受け、Remote DesktopはTailscaleからのみです。
- リレーができるのは2つだけです。マジックパケットの送信と、PCが起動しているかの通知です。リクエストは署名され(シークレットが
  送信されることはありません)、リプレイは拒否され、復帰にはレート制限(10分あたり6回)があり、ログに記録されます。
- セットアップは、パスワード、アカウント、BitLockerには一切触れず、ファイアウォールを無効にもしません。ファイアウォールのチェックは、Remote Desktopを通しうるルール(受信、有効、TCP/UDP 3389に届きうるAllowルールで、有効なポリシーストアから読み取ったもの)を指摘するもので、開いているすべてのポートを指摘するものではありません。`undo` は記録したすべての値を復元します(スキップせざるを得ない手順は、その出力に明記されます)。その記録はHKLM配下のレジストリ(管理者のみ)にあり、使用前にすべての値が許可リストと照合されます。
- 制限: 昇格したコマンドは、あなたが書き込めるフォルダーからPythonとプラグインを実行するため、それらのファイルを変更できる非管理者のプロセスは、昇格して実行される内容を変更できる可能性があります。HKLMの記録が守るのは元に戻すためのデータであり、コードではありません。より強固にするには、Pythonをすべてのユーザー向けにインストールし、プラグインは管理者のみが書き込めるフォルダーにインストールしてください。
- Windowsのパスワードを入力するのはRemote Desktopアプリだけです。このツールがそれを見たり保存したりすることはありません。

## テスト
`python -m unittest discover -s tests -q`

ライセンス: MIT。
