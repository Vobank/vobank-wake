# Wake — 随时随地开机你的电脑，继续工作

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [日本語](README.ja.md) | [**简体中文**](README.zh-CN.md) | [한국어](README.ko.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Українська](README.uk.md)

**网站:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/zh-CN/index.html) — Vobank 全部 Claude Code 插件一览

你的电脑关着机，而你不在家。在手机上点 **开机**，等到显示 *在线*，用
远程桌面（Remote Desktop）连接，输入 Windows 密码——Visual Studio 已经带着你的项目打开了。

属于 Claude Code 插件的 [Vobank](https://github.com/Vobank) 系列。可独立使用；
[autopilot 手机应用](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) 也可以显示这个按钮。
仅使用 Python 标准库，不需要我们的账号或云服务。

## 工作原理

### 家里没有设备？使用睡眠 + 签到（适用于任何路由器）
没有常开的设备，路由器也没有 Wake-on-LAN？让电脑进入 **睡眠**（不是关机），并开启签到模式：
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- 一个按用户创建的任务计划程序任务每隔 N 分钟（5-60，默认 10；“唤醒计算机运行此任务”）把电脑从睡眠中唤醒，
  并运行 `checkin run`。它会读取 [ntfy.sh](https://ntfy.sh)（基于 HTTPS 的免费发布/订阅服务）上的一个小邮箱。
  如果你的手机在那里留下了唤醒词，电脑会保持唤醒 `--stay` 小时（默认 3），并向同一个 topic 发布
  “PC is awake”；否则检查在几秒内结束，Windows 会再次睡眠。
- `enable` 会打印手机按钮（一个链接和一个二维码）：在手机上打开它，然后点 Chrome 菜单中的 **添加到主
  屏幕**，命名为 *Turn on PC*。之后照常通过 Tailscale 使用 Remote Desktop。
- 无需修改 BIOS，无需修改路由器，无需管理员权限，不保存密码（任务只在你登录期间运行，
  所以请锁定屏幕，而不是注销）。
- 取舍：按下按钮后，电脑最多需要 **N 分钟** 才会唤醒。睡眠功耗约 2-5 W。完全 **关机** 的电脑
  在家里没有设备的情况下无法唤醒：请使用睡眠。需要睡眠（S3 或现代待机）以及在接通电源时允许唤醒定时器
  （`doctor --checkin` 会检查）。还需要设置 **睡眠超时**（“使计算机进入睡眠状态”不能是从不；
  建议 30 分钟：`powercfg /change standby-timeout-ac 30`），否则唤醒后电脑会一直保持
  开机，直到你让它睡眠。签到模式面向传统的 S3 睡眠；对于只有现代待机（S0ix）的电脑，
  保持可能察觉不到睡眠（`doctor --checkin` 会发出警告）：在让它睡眠之前运行 `checkin release`。
- 保持会在时间到、你让电脑睡眠（保持进程通过 Windows 不计睡眠时间的时钟察觉这一点，而不是通过挂钟的跳变，所以时间校正不受影响；随后它会立即再检查一次邮箱，因此在那次睡眠期间按下的按钮
  会立刻得到响应）或执行 `checkin release` 时结束。`checkin disable` 也会释放它。`enable` 会把邮箱的当前内容作为
  基准，所以旧的按键不会触发任何动作。早于 2 x `every` + 15 分钟的按键（checkin.json 中的 `wake_grace`；可容忍错过一次
  检查）会被丢弃，其时长取自 ntfy 服务器的时钟（HTTP `Date`），因此电脑时钟不准也没有关系：如果电脑当时已注销或正在重启，请再按一次。电脑
  已经唤醒时按下的按键会在保持结束后被忽略，因此让它睡眠的操作不会在下一次检查时被撤销。
- 其他命令：`checkin status`（topic 已遮蔽、任务、上次检查、上次唤醒）、`checkin test`（发布唤醒词
  并检查邮箱，服务器反应慢时最多再重读两次）、`checkin release`（结束保持）、`checkin disable [--forget]`、`checkin enable --rotate`（新的 topic 和唤醒词）。
- 隐私与安全：**topic 就是秘密。** 拥有它的人只能唤醒电脑：登录仍然需要
  Tailscale 和 Windows 密码。ntfy.sh 能看到 topic 以及电脑在轮询它；若要避免这一点，请用 `--server` 指向你自己的 ntfy
  服务器。千万不要往 topic 里放其他任何东西。把手机按钮的链接当作密码对待；`--rotate`
  可以替换它。topic 和唤醒词保存在 `%LOCALAPPDATA%\vobank-wake\checkin.json`（你自己的文件）中；日志是
  它旁边的 `checkin.log`。

### 有常开设备时
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- 关机的电脑只会被在你的家庭网络 **内部** 发出的 *魔术包* 唤醒。所以需要家里一个始终
  开着的东西来发送它：**你的路由器**（许多路由器的应用里有 Wake-on-LAN 按钮），或者一台旧 Android
  手机、树莓派（Raspberry Pi）或 NAS 上的小型 **中继**。
- Remote Desktop 只在 [Tailscale](https://tailscale.com)（你自己设备之间的免费专用网络）内运行。
  它 **绝不会** 暴露到互联网：防火墙规则只允许来自 Tailscale 地址的 3389 端口。
- 你登录后，Visual Studio（或 VS Code）会带着你的项目打开。

## 安装
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
独立替代方案（二选一，不要同时安装）：`claude plugin marketplace add Vobank/vobank-wake`，然后 `claude plugin install wake@vobank-wake`。
然后在 Claude Code 中运行：`/wake:setup`——它会带你完成每一步，并在每次更改前询问。不使用 Claude Code 时：
使用 `launcher/vobank-wake`（Windows：`launcher\vobank-wake.cmd`）加上下面的命令（Python 3.9+）。

## 命令
| 命令 | 作用 |
|---|---|
| `doctor` | 对电脑做只读检查：有线网卡及其 MAC、唤醒设置、快速启动、Remote Desktop 和 NLA、防火墙、Tailscale、登录项；每个问题给出一行修复方法；BIOS 步骤。`--json` 供脚本使用。防火墙检查需要管理员提示（否则会说明并打印命令）；它会标出每条允许 Tailscale 之外的 3389 端口进入的规则。 |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | 准备电脑（管理员提示）：在有线网卡上启用唤醒、关闭快速启动、启用带 NLA 的 Remote Desktop、一条仅限 Tailscale 的防火墙规则（绑定到 Tailscale 适配器，因此必须先安装 Tailscale）、关闭每一条已启用的系统自带 Remote Desktop 规则（TCP 和 UDP，任何配置文件）（仅限 Tailscale 的规则取代它们；`undo` 会把它们重新打开）、登录项。无法读取的设置保持不动。会先把每个旧值保存到只有管理员能写入的注册表中（`HKLM\SOFTWARE\Vobank\vobank-wake`，值 `undo`）；如果无法读取防火墙，则不做任何更改直接停止；`--dry-run` 显示确切的命令。相对路径的 `--project` 以你运行命令时所在的文件夹为准。只要还有其他防火墙规则可能允许 Tailscale 之外的 3389 端口进入，它就拒绝启用 Remote Desktop（会打印每条规则以及禁用或限制它的命令；其他步骤仍会执行）；当提权账户不是启动该命令的账户时，它会跳过登录项（会打印哪个账户将获得该登录项；请在没有管理员权限的情况下运行一次 `setup --project <folder> --logon-only`：它只写入该登录项，并把它的撤销记录保存在 `HKCU\Software\Vobank\vobank-wake`；`undo --logon-only` 会把它还原）。 |
| `undo [--dry-run]` | 还原 `setup` 记录在 `HKLM\SOFTWARE\Vobank\vobank-wake` 中的内容。已记录但不再与这台电脑匹配的步骤（例如被重命名的适配器）会带警告跳过，其余部分被还原，退出码为 1。 |
| `wake --mac <MAC> [--broadcast <addr>]` | 从家庭网络中的任何一台机器发送魔术包。 |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | 在常开设备上：用新的密钥写入配置，并打印配对链接和二维码。 |
| `relay serve` | 运行中继（绑定到 Tailscale 地址；只有在你确实想用家庭网络时才用 `--lan`）。 |
| `relay status` | 再次显示配置和配对链接。 |
| `relay rotate` | 手机丢了：只替换密钥，打印新的配对链接和二维码。 |

## 需要你自己完成的一次性步骤
1. **BIOS/UEFI：** 打开 *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*；关闭 *ErP* / *EuP* / *Deep Sleep*。
2. **网线：** 通过 Wi-Fi 唤醒很少有效；请使用有线网卡。
3. 在电脑以及你的手机/笔记本上安装 **Tailscale**，使用同一个账号（建议使用安全密钥或 2FA）。
4. **路由器或中继：** 如果你路由器的应用支持 Wake-on-LAN（FRITZ!Box、Keenetic、ASUS、TP-Link Deco/Tether、MikroTik、
   OpenWrt），添加 `doctor` 打印的 MAC。运营商的光猫/有线调制解调器通常没有：请在常开的
   设备上运行中继（Android：Termux + `pkg install python`；树莓派：已预装 python3）。
5. **Remote Desktop 应用：** *Windows App*（Android、iOS、macOS）或 Windows 上的 `mstsc`，地址 = 电脑的 Tailscale 名称。
   Remote Desktop 要求电脑运行 Windows 专业版/企业版。

## 在常开设备上运行中继
先在该设备上安装 Tailscale，用同一个账号登录，然后运行一次 `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>`，并在手机上扫描二维码/打开链接。`relay serve` 只监听
设备的 Tailscale 地址（或回环地址）；没有 `--lan` 时，任何其他 `--bind` 地址都会被拒绝。如果缺少 `tailscale`
命令（Android），则通过询问系统访问 Tailscale 的 `100.100.100.100` 时会使用哪个源地址来找到地址；
只有当到 `100.100.100.100:53`（Tailscale 自己的解析器，只在你的 tailnet 内应答）的 TCP 连接在 1 秒内成功时，才接受该源地址，因此移动运营商的 100.64/10 地址绝不会被误认为 Tailscale。否则请传入 `--bind <your Tailscale IPv4>`。IPv6 地址会被拒绝（仅支持 IPv4）。每个连接必须在 10 秒内送达其请求，一个客户端地址最多可保持 12 个连接（总共 32 个）。

**Android 手机（Termux）。** 从 Google Play 安装 *Tailscale* 应用并登录（保持其 VPN 开启），从 F-Droid 安装
*Termux*（和 *Termux:Boot*），然后：
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` 可防止 Android 让 Termux 进入睡眠（同时请关闭 Termux 和
Tailscale 的电池优化）。要在重启后自动启动，请创建 `~/.termux/boot/vobank-wake`：
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
中继在开机后会等待 Tailscale（`--wait-tailscale 120` 每 5 秒重试一次地址查找，最长 120 秒）；如果它仍然退出，循环会在 30 秒后再次启动它。然后运行 `chmod +x ~/.termux/boot/vobank-wake`；打开一次 Termux:Boot，让 Android 允许它。

**树莓派 / 任何 Linux（systemd 用户服务）。** 在 `relay init` 之后，创建 `~/.config/systemd/user/vobank-wake.service`：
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
然后运行 `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake`，并为了让它无需登录也能运行，
运行 `sudo loginctl enable-linger $USER`。日志：`journalctl --user -u vobank-wake`。如果 Tailscale 在中继之后才起来
（中继最多等待它 120 秒，然后退出），`Restart=on-failure` 会再次启动它。

**手机丢了？** 先把它从你的 tailnet 中移除（Tailscale 管理控制台，Machines，该手机，Remove：https://login.tailscale.com/admin/machines）。然后在中继设备上运行 `python -m vobank_wake relay rotate`（它只替换密钥，保留端口、电脑和其余设置）：旧的配对立即失效（运行中的中继会在下一次请求时重新读取其配置，无需重启）；用新的二维码配对新手机。如果手机的 Remote Desktop 应用里保存过 Windows 密码，也请更改该密码。

如果请求因 *the relay has just started* 而失败，页面会等待几秒后自动重试。

## 安全
- 不会向互联网开放任何东西：中继监听它的 Tailscale 地址；Remote Desktop 只允许来自 Tailscale。
- 中继只能做两件事：发送魔术包，以及说明电脑是否在线。请求带有签名（密钥
  从不传输），重放会被拒绝，唤醒有速率限制（每 10 分钟 6 次）并会记录日志。
- Setup 从不触碰密码、账户或 BitLocker，也从不关闭防火墙；防火墙检查会标出可能允许 Remote Desktop 进入的规则（入站、已启用、能到达 TCP/UDP 3389 的 Allow 规则，读取自当前生效的策略存储），而不是每一个开放的端口；`undo` 会还原它记录的每个值（它不得不跳过的步骤会在其输出中指明）。它的记录保存在注册表 HKLM 下（仅管理员可写），并且每个值在使用前都会与允许列表核对。
- 限制：提权后的命令会从你可写的文件夹运行 Python 和插件，因此能修改这些文件的非管理员进程可能改变以提权方式运行的内容；HKLM 记录保护的是撤销数据，而不是代码。若要更强的配置，请为所有用户安装 Python，并把插件安装到只有管理员可写的文件夹。
- 你的 Windows 密码只会输入到 Remote Desktop 应用中；这个工具从不查看或保存它。

## 测试
`python -m unittest discover -s tests -q`

许可证：MIT。
