# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub: open the repository's **Security** tab and choose
**Report a vulnerability** (private security advisory) at https://github.com/Vobank/vobank-wake/security/advisories/new.
Do not open a public issue for an exploitable bug. Include the version (`vobank-wake --version`), what you did and,
if possible, a minimal reproduction. Expect an acknowledgement within a few days. Only the latest release is
supported; fixes ship as a new release with a note in CHANGELOG.md.

## What vobank-wake changes and how it is protected

The full description is the [Security section of the guide](docs/guide.md#security): Remote Desktop is reachable only
through Tailscale (never opened to the internet), every system change made by `setup` is recorded and reverted
exactly by `undo`, relay requests are signed, and check-in mode reads only a private ntfy.sh topic that you choose.
