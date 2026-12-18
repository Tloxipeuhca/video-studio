# pull_feedback.ps1 - Fetches the lessons for the next video, to read before editing it
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1            # reads YouTube Analytics first
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1 -Cached    # last reading, faster
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1 -Account youtube=ChannelA
#
# Written on the server (tools/stats/feedback.py), copied to videos\RETOURS.md (not versioned), with videos\SERIES.md.
# The videos\ folder of the PC only holds these copies and the videos being edited: the server keeps the videos.
# -Account: lessons of another account (one per platform, e.g. youtube=ChannelA,tiktok=ChannelA),
# copied to videos\RETOURS.<platform>-<account>.md. Each account has its own figures and medians.
param([switch]$Cached, [ValidatePattern('^[A-Za-z0-9_=,-]{0,200}$')][string]$Account = "", [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$options = if ($Cached) { " --cached" } else { "" }
$name = "RETOURS.md"
foreach ($item in ($Account -split ",")) {
    if ($item) { $options += " --account $item" }
}
if ($Account) {
    # the server names the file after the accounts that differ from its default ones: ask it
    $name = (Invoke-Remote $Target ".venv/bin/python tools/stats/feedback.py --name$options" | Select-Object -Last 1).Trim()
}
Write-Host "Writing the lessons on $Target..." -ForegroundColor Cyan
Invoke-Remote $Target ".venv/bin/python tools/stats/feedback.py$options"
$folder = Join-Path $Root "videos"
if (-not (Test-Path $folder)) { New-Item -ItemType Directory -Path $folder | Out-Null }
$out = Join-Path $folder $name
scp "${Target}:$RemoteDir/stats/$name" $out
if ($LASTEXITCODE -ne 0) { throw "Could not copy stats/$name from the server" }
Write-Host "Lessons: $out" -ForegroundColor Green
# the naming of the series episodes is kept on the server too (videos/SERIES.md): copied next to the lessons
scp "${Target}:$RemoteDir/videos/SERIES.md" (Join-Path $folder "SERIES.md") 2>$null
if ($LASTEXITCODE -eq 0) { Write-Host "Series naming: $(Join-Path $folder 'SERIES.md')" -ForegroundColor Green }
