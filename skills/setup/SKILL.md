---
name: setup
description: Set up "turn my PC on from anywhere" with vobank-wake - Wake-on-LAN through the router or an always-on relay, Remote Desktop only through Tailscale, Visual Studio opening with the project at sign-in. Use when the user asks to turn the PC on remotely, wake it from the phone, work on it while away, or runs /wake:setup. Also for "is my wake setup OK?" (doctor).
---

# Wake: turn the PC on from anywhere and keep working

The tool: `"${CLAUDE_PLUGIN_ROOT}/launcher/vobank-wake"` (Windows: `"${CLAUDE_PLUGIN_ROOT}\launcher\vobank-wake.cmd"`).
The launcher changes into the plugin folder, so give every path as an **absolute** path.
Talk to the user in their language. Explain each step in one or two plain sentences before doing it.

How it works (tell the user in short): a powered-off PC can only be woken by a signal from inside the home network,
so the router (if it has a Wake-on-LAN button) or a small always-on device at home (old Android phone, Raspberry Pi,
NAS) sends it. Remote Desktop runs only inside Tailscale, a private network between the user's own devices; it is
never opened to the internet. The Windows password is typed into the Remote Desktop app; this tool never sees it.

**First ask: is there an always-on device at home (Raspberry Pi, NAS, old phone) or a router with Wake-on-LAN?**
If not, use **check-in mode** instead of steps 4-5 (no BIOS, no router, no admin rights): the user puts the PC to
Sleep (not Shut down); run `vobank-wake doctor --checkin` (needs Sleep S3/modern standby, wake timers on AC and a "Sleep after" timeout, 30 min recommended), then
`vobank-wake checkin enable [--every 10]`, show the printed link/QR, and have the user open it on the phone and add it
to the home screen as "Turn on PC". Say plainly: wake-up takes up to N minutes, Sleep uses ~2-5 W, full Shut down
cannot be woken this way, the topic/link is a secret (ntfy.sh sees it; `--server` for a self-hosted ntfy). Prove it
with `vobank-wake checkin test`, then sleep the PC and press the button. `checkin release` ends a hold; `checkin disable [--forget]` removes it.
Steps 1-3 and 6 (doctor, Tailscale, setup, Remote Desktop) still apply.

## Steps (stop and ask at each change to the system)
1. **Doctor (read-only, always first):** `vobank-wake doctor`. Show the results in short; note the wired network
   card's MAC address (needed later). If the only network is Wi-Fi, say plainly that waking over Wi-Fi rarely works and
   a cable is needed.
2. **Tailscale (before setup):** install it on the PC and the phone/laptop (https://tailscale.com/download), sign in
   with the same account (suggest a security key or 2FA), then run doctor again: it shows the PC's Tailscale name.
   Setup refuses the Remote Desktop and firewall steps while the PC has no Tailscale adapter. If setup was already run
   before Tailscale, run it again after.
3. **Prepare the PC:** first `vobank-wake setup --project "<absolute project path>" --dry-run`, show it to the
   user, then give the user the elevated command that the dry run prints (it has `cd /d` and `--for-user`); never
   hand-write it and never try to elevate yourself. The user approves the full list, including the firewall and Remote
   Desktop steps, at the [y/N] prompt of that elevated run; do not add `--yes` unless they reviewed the list. `vobank-wake undo` puts everything back.
4. **BIOS (the user does it):** after a restart open the BIOS/UEFI setup; turn on "Wake on LAN" / "Power On By
   PCI-E" / "Resume by PME", turn off "ErP" / "EuP" / "Deep Sleep". Names differ by board maker; doctor prints them.
5. **Who wakes the PC:** ask for the router model. If its app or web page has Wake-on-LAN (FRITZ!Box, Keenetic, ASUS,
   TP-Link Deco/Tether, MikroTik, OpenWrt), the user adds the PC's MAC there — done. Otherwise (provider cable boxes
   usually have none) set up the relay on an always-on device: `vobank-wake relay init --mac <MAC> --pc-host <Tailscale
   name>` then `vobank-wake relay serve` (Termux on Android: `pkg install python`; Raspberry Pi: python3 is there), and
   scan the pairing QR with the phone.
6. **Remote Desktop app:** "Windows App" (Android/iOS/macOS) or mstsc (Windows) with the PC's Tailscale name.
7. **Test together:** shut the PC down, press "Turn on PC", wait for "up", connect, sign in; Visual Studio opens.

Never: open a port on the router, disable the firewall, store or ask for the Windows password, change accounts or
BitLocker, or run setup/undo without the user's yes.
