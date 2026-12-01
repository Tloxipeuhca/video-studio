# pull_feedback.ps1 - Fetches the lessons for the next video, to read before editing it
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1            # reads YouTube Analytics first
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1 -Cached    # last reading, faster
#
# Written on the server (tools/stats/feedback.py), copied to videos\RETOURS.md (not versioned).
param([switch]$Cached, [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$options = if ($Cached) { " --cached" } else { "" }
Write-Host "Writing the lessons on $Target..." -ForegroundColor Cyan
Invoke-Remote $Target ".venv/bin/python tools/stats/feedback.py$options"
$folder = Join-Path $Root "videos"
if (-not (Test-Path $folder)) { New-Item -ItemType Directory -Path $folder | Out-Null }
$out = Join-Path $folder "RETOURS.md"
scp "${Target}:$RemoteDir/stats/RETOURS.md" $out
if ($LASTEXITCODE -ne 0) { throw "Could not copy stats/RETOURS.md from the server" }
Write-Host "Lessons: $out" -ForegroundColor Green
