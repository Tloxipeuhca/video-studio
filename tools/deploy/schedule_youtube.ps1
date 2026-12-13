# schedule_youtube.ps1 - From the PC: a video already on YouTube, still private, goes public at a given time
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\schedule_youtube.ps1 videos\2026-11-28_xxx -At "2026-11-28T18:00"
#   ... -DryRun        show what would change
#
# -At without a time zone is this PC's local time. YouTube makes the video public by itself at that time.
param([Parameter(Mandatory = $true)][string]$Folder, [Parameter(Mandatory = $true)][string]$At,
      [switch]$DryRun, [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$full = (Resolve-Path $Folder).Path
if (-not $full.StartsWith("$Root\videos\")) { throw "The folder must be inside $Root\videos" }
$rel = $full.Substring($Root.Length + 1).Replace("\", "/")
if ($rel -notmatch '^[A-Za-z0-9_./-]+$') { throw "Folder name with unsupported characters: $rel" }

$when = [DateTimeOffset]::Parse($At, [Globalization.CultureInfo]::InvariantCulture,
                                [Globalization.DateTimeStyles]::AssumeLocal).ToString("yyyy-MM-ddTHH:mm:sszzz")

Send-Tar -Target $Target -Paths @("tools/publish/schedule.py")     # sent each time: no deployment needed
$option = if ($DryRun) { " --dry-run" } else { "" }
Invoke-Remote $Target ".venv/bin/python tools/publish/schedule.py '$rel' --at '$when'$option"
