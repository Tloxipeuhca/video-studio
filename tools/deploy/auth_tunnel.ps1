# auth_tunnel.ps1 - (Re)authorizes YouTube or TikTok for the Linux server, which has no display
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\auth_tunnel.ps1 youtube
#   powershell -ExecutionPolicy Bypass -File tools\deploy\auth_tunnel.ps1 tiktok
#   powershell -ExecutionPolicy Bypass -File tools\deploy\auth_tunnel.ps1 youtube -Account ChannelA
#
# -Account: account (channel) to authorize, declared in .env (VS_YOUTUBE_ACCOUNTS, VS_TIKTOK_ACCOUNTS).
# Without it, the default account. The server refuses to attach a name to another channel than the
# one it already holds, unless -ReplaceAccount is added.
#
# Opens an SSH tunnel: the authorization redirect ports (127.0.0.1:4781x / 4782x) of the PC are
# forwarded to the server. A port already used on the PC is left out. The server prints the authorization address: open it in Chrome, with
# the profile of the project's Google account. The new token is written straight into gopass on the server.
param([Parameter(Mandatory = $true)][ValidateSet("youtube", "tiktok")][string]$Platform,
      [ValidatePattern('^[A-Za-z0-9_-]{0,40}$')][string]$Account = "",
      [switch]$ReplaceAccount, [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$ports = if ($Platform -eq "youtube") { 47811..47815 } else { 47821..47825 }
# The server cannot see the ports of the PC: an application listening here would get Google's or
# TikTok's answer instead of the tunnel.
$busy = @(Get-NetTCPConnection -State Listen -LocalPort $ports -ErrorAction SilentlyContinue |
          Where-Object { $_.LocalAddress -in "0.0.0.0", "127.0.0.1", "::", "::1" })
foreach ($c in $busy | Sort-Object LocalPort -Unique) {
    $name = (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Write-Host "Port $($c.LocalPort) is used on this PC by $name (process $($c.OwningProcess)): skipped." -ForegroundColor Yellow
}
$free = @($ports | Where-Object { $_ -notin $busy.LocalPort })
if (-not $free) { throw "Ports $($ports[0])-$($ports[-1]) are all used on this PC: close one of these applications." }
$fwd = $free | ForEach-Object { "-L"; "127.0.0.1:${_}:127.0.0.1:${_}" }
Write-Host "Tunnel for ports $($free -join ', ') -> $Target. Open the printed address in Chrome (project profile)." -ForegroundColor Cyan
$extra = ""
if ($busy) { $extra += " --ports $($free -join ' ')" }
if ($Account) { $extra += " --account $Account" }
if ($ReplaceAccount) { $extra += if ($Platform -eq "youtube") { " --replace-channel" } else { " --replace-account" } }
ssh -t -o ExitOnForwardFailure=yes @fwd $Target "cd $RemoteDir && .venv/bin/python tools/publish/$Platform.py --auth-only$extra"
