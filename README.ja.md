# Wake — どこからでもPCの電源を入れて作業を続ける

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [**日本語**](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**ウェブサイト:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/ja/index.html) — Claude Code 向け Vobank プラグインをまとめて紹介

PC の電源は切れていて、あなたは家にいません。スマートフォンで **PC を起動** を押し、*起動中* と表示されるまで待ち、
リモートデスクトップで接続して Windows のパスワードを入力すれば、Visual Studio はすでにプロジェクトを開いた状態です。

Claude Code プラグインの [Vobank](https://github.com/Vobank) ファミリーの一員です。単体で動作し、
[autopilot スマートフォンアプリ](https://github.com/Vobank/claude-code-autopilot/tree/main/remote)にもこのボタンを表示できます。
Python 標準ライブラリのみ。アカウントも、こちらで用意するクラウドも不要です。

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## できること
- スマートフォンのボタン 1 つで PC の電源を入れます。そのあとリモートデスクトップで接続すると、プロジェクトが開きます。
- 自宅に常時稼働のデバイス(ルーターの Wake-on-LAN または小型リレー)があればそれを使い、どのルーターでもスリープ + チェックインで動作します。
- リモートデスクトップには Tailscale 経由でのみ接続でき、インターネットには何も公開されません。
- `doctor` が PC を点検し、`setup` が準備し、`undo` がすべて元に戻します。

## 必要なもの
Windows PC(リモートデスクトップには Pro/Enterprise)、PC とスマートフォンの Tailscale、Python 3.9 以上。アカウントも、こちらで用意するクラウドも不要です。

## インストール
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
その後、Claude Code で `/wake:setup` を実行してください。ほかのインストール方法(単体のプラグイン、Claude Code なし)は[ガイド](docs/guide.md#install)(英語)を参照してください。

## 使い方
| コマンド | 内容 |
|---|---|
| `doctor` | PC の読み取り専用チェック。問題ごとに対処法を示します |
| `setup --project <folder>` | PC を準備します(変更のたびに確認します)。`undo` で元に戻せます |
| `wake --mac <MAC>` | 自宅ネットワークからマジックパケットを送ります |
| `relay init` / `serve` | 常時稼働のデバイスでリレーを設定して実行します |
| `checkin enable` | どのルーターでも使えるスリープ + チェックインモード |

## ドキュメント
- [ガイド: すべてを詳しく](docs/guide.md)(英語)
- [ルーター](docs/routers.md)
- [アーキテクチャ](docs/architecture.md)
- [セキュリティポリシー](SECURITY.md)

ライセンス: MIT。
