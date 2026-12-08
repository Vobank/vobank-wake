# Wake-on-LAN from a router (no relay)

If your router can send a Wake-on-LAN packet itself, you do not need the relay: open the router's app or web page
from Tailscale (see below) or from home and wake the PC there. Enter the MAC address of the PC's **wired** network
card; `python -m vobank_wake doctor` prints it.

These are only pointers to where the feature usually lives. Menu names and availability differ by model and firmware
version, so **check your model's manual** or the vendor's support pages for the exact steps.

| Router | Where to look |
|---|---|
| FRITZ!Box | The list of devices in the home network; wake-up for a device is offered there (the feature is called *Wake on LAN*). |
| Keenetic | The registered devices list (web page or the *My Keenetic* app) offers a wake-up action for a device. |
| ASUS | Many ASUSWRT models have a *Wake on LAN* page among the network tools. |
| TP-Link | Only some models and apps (Tether, Omada) have it; if yours does not, use the relay. |
| MikroTik | RouterOS has a WOL tool (`/tool wol`, also in WinBox under Tools). |
| OpenWrt | Install the `etherwake` or `wol` package (or `luci-app-wol` for the web page). |

Provider-supplied cable boxes (Vodafone/UPC Connect Box and similar) usually have no Wake-on-LAN: use the relay
(see the [guide](guide.md#running-the-relay-on-an-always-on-device)).

A router can only be reached from outside through your own VPN. Do not forward any port to it to make the button
work: put the router's page behind Tailscale (a subnet router) or use the relay, which is reachable only over
Tailscale.
