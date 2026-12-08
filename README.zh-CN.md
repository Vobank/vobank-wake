# Wake — 随时随地开机你的电脑，继续工作

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [**简体中文**](README.zh-CN.md) | [한국어](README.ko.md)

**网站:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/zh-CN/index.html) — Vobank 全部 Claude Code 插件一览

你的电脑关着机，而你不在家。在手机上点击 **开机**，等它显示 *已开机*，
用远程桌面连接，输入你的 Windows 密码——Visual Studio 已经带着你的项目打开了。

属于 [Vobank](https://github.com/Vobank) 这一系列 Claude Code 插件。可单独使用；
[autopilot 手机应用](https://github.com/Vobank/claude-code-autopilot/tree/main/remote)也可以显示这个按钮。
仅使用 Python 标准库，无需账号，也没有我们的云服务。

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## 它能做什么
- 在手机上点一个按钮就能给电脑开机，随后用远程桌面连接，你的项目就会打开。
- 可配合家里一台常开的设备（路由器的 Wake-on-LAN 或一个小型中继），也可通过休眠 + 签到配合任何路由器使用。
- 远程桌面只能通过 Tailscale 访问；不会向互联网开放任何东西。
- `doctor` 检查电脑，`setup` 做好准备，`undo` 把一切还原。

## 环境要求
Windows 电脑（远程桌面需要 Pro/Enterprise 版），电脑和手机上都装 Tailscale，Python 3.9+；无需账号，也没有我们的云服务。

## 安装
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
然后在 Claude Code 中运行 `/wake:setup`。其他安装方式（独立插件，不使用 Claude Code）：见[指南](docs/guide.md#install)（英文）。

## 使用
| 命令 | 作用 |
|---|---|
| `doctor` | 只读检查电脑，并为每个问题给出修复办法 |
| `setup --project <folder>` | 准备电脑（每次改动前都会询问）；`undo` 可还原 |
| `wake --mac <MAC>` | 从家庭网络发送魔术包 |
| `relay init` / `serve` | 在常开设备上设置并运行中继 |
| `checkin enable` | 适用于任何路由器的休眠 + 签到模式 |

## 文档
- [指南：一切细节](docs/guide.md)（英文）
- [路由器](docs/routers.md)
- [架构](docs/architecture.md)
- [安全策略](SECURITY.md)

许可证：MIT。
