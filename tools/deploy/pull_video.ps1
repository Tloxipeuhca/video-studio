# pull_video.ps1 - Copies a video folder from the server to the PC, to read it (notes, editing scripts, texts)
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_video.ps1 2026-11-29_gta6-shark
#   powershell -ExecutionPolicy Bypass -File tools\deploy\pull_video.ps1 2026-11-29_gta6-shark -Full
#
# The server holds the videos (docs/server.md); the PC copy is for reading or editing again, and can be deleted.
# Without -Full: everything but output\ and source\ (publish.json, published.json, SUIVI.md, quiz.md, montage\),
# plus the *.timeline.json of output\. -Full: the whole folder (final videos, sources: can be several GB).
# An existing folder is never overwritten: the script stops (delete or rename the local folder first).
param([Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9_.-]{1,120}$')][string]$Folder, [switch]$Full, [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$videos = Join-Path $Root "videos"
if (Test-Path (Join-Path $videos $Folder)) { throw "videos\$Folder already exists on this PC: nothing was copied." }
$found = ssh $Target "test -d '$RemoteDir/videos/$Folder' && echo yes || echo no"
if ($LASTEXITCODE -ne 0) { throw "Could not reach $Target" }
if ("$found" -ne "yes") { throw "No folder $Folder on the server." }
if (-not (Test-Path $videos)) { New-Item -ItemType Directory -Path $videos | Out-Null }

$excl = if ($Full) { "" } else { "--exclude='$Folder/source' --exclude='$Folder/output/*' --exclude='$Folder/output' " }
$line = "ssh $Target `"cd $RemoteDir/videos && tar -cf - $excl'$Folder'`" | tar -xf - -C `"$videos`""
$tmp = Join-Path $env:TEMP "vs_pull_tar.cmd"
Set-Content -Path $tmp -Value "@echo off`r`n$line`r`nexit /b %ERRORLEVEL%" -Encoding Ascii
cmd /c $tmp
if ($LASTEXITCODE -ne 0) { throw "Copy from $Target failed" }
if (-not $Full) {   # the timeline of the edit (the statistics name its segments) is small: keep it
    ssh $Target "cd $RemoteDir/videos/$Folder && ls output/*.timeline.json 2>/dev/null" | ForEach-Object {
        $name = "$_".Trim(); if (-not $name) { return }
        New-Item -ItemType Directory -Force -Path (Join-Path $videos "$Folder\output") | Out-Null
        scp "${Target}:$RemoteDir/videos/$Folder/$name" (Join-Path $videos "$Folder\$($name.Replace('/', '\'))")
    }
}
Write-Host "Copied to videos\$Folder" -ForegroundColor Green
