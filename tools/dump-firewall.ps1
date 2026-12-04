# Read-only: dumps the fields vobank-wake's firewall audit reads (enabled inbound Allow rules from the ActiveStore,
# i.e. including Group Policy rules) to a JSON file, so the file can be used as a test fixture.
# Run it once from an elevated PowerShell:   powershell -File tools\dump-firewall.ps1 firewall-dump.json
# It changes nothing on the PC (only Get-NetFirewall* queries and the one output file).
param([Parameter(Mandatory = $true, Position = 0)][string]$Path)
$ErrorActionPreference = 'Stop'
$rules = @{}; Get-NetFirewallRule -PolicyStore ActiveStore -Direction Inbound -Action Allow -Enabled True | ForEach-Object { $rules[[string]$_.InstanceID] = $_ }
$port = @{}; Get-NetFirewallPortFilter -PolicyStore ActiveStore -All | ForEach-Object { $port[[string]$_.InstanceID] = $_ }
$addr = @{}; Get-NetFirewallAddressFilter -PolicyStore ActiveStore -All | ForEach-Object { $addr[[string]$_.InstanceID] = $_ }
$app = @{}; Get-NetFirewallApplicationFilter -PolicyStore ActiveStore -All | ForEach-Object { $app[[string]$_.InstanceID] = $_ }
$svc = @{}; Get-NetFirewallServiceFilter -PolicyStore ActiveStore -All | ForEach-Object { $svc[[string]$_.InstanceID] = $_ }
$ifc = @{}; Get-NetFirewallInterfaceFilter -PolicyStore ActiveStore -All | ForEach-Object { $ifc[[string]$_.InstanceID] = $_ }
$out = @($rules.Keys | ForEach-Object {
    $r = $rules[$_]
    [pscustomobject]@{
        Name = [string]$r.Name; Display = [string]$r.DisplayName; Profile = [string]$r.Profile; Owner = [string]$r.Owner
        Package = [string]$app[$_].Package
        Protocol = [string]$port[$_].Protocol; LocalPort = (@($port[$_].LocalPort) -join ',')
        Remote = (@($addr[$_].RemoteAddress) -join ','); LocalAddress = (@($addr[$_].LocalAddress) -join ',')
        Program = [string]$app[$_].Program
        Service = [string]$svc[$_].Service; Interface = (@($ifc[$_].InterfaceAlias) -join ',')
        HasPort = ($null -ne $port[$_]); HasApp = ($null -ne $app[$_]); HasSvc = ($null -ne $svc[$_])
    }
})
$json = ConvertTo-Json -InputObject $out -Compress
[IO.File]::WriteAllText($Path, $json, (New-Object Text.UTF8Encoding($false)))
Write-Host ("wrote {0} rules to {1}" -f $out.Count, $Path)
