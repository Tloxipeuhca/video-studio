# publish_youtube.ps1 - One command from the PC: send the video, upload it to YouTube, add its subtitles
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\publish_youtube.ps1 videos\2026-11-28_xxx
#   ... -CaptionsOnly            only the subtitles of a video already on YouTube
#   ... -CaptionsOnly -Replace   send corrected subtitles again (refused when the quota left cannot pay it: -Force)
#   ... -Public                  required if publish.json asks for "public" (otherwise it stops)
#
# TikTok is not touched. A video already uploaded is not uploaded twice (published.json on the server).
param([Parameter(Mandatory = $true)][string]$Folder, [switch]$CaptionsOnly, [switch]$Replace, [switch]$Force, [switch]$Public,
      [string]$Target = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$full = (Resolve-Path $Folder).Path
if (-not $full.StartsWith("$Root\videos\")) { throw "The folder must be inside $Root\videos" }
$rel = $full.Substring($Root.Length + 1).Replace("\", "/")
if ($rel -notmatch '^[A-Za-z0-9_./-]+$') { throw "Folder name with unsupported characters: $rel" }
$json = Get-Content (Join-Path $full "publish.json") -Raw -Encoding UTF8 | ConvertFrom-Json

if (-not $CaptionsOnly) {
    $privacy = $json.youtube.privacy
    if (-not $privacy) { $privacy = "public" }     # youtube.py's default
    if ($privacy -ne "private" -and -not $Public) {
        throw "publish.json asks for '$privacy': set youtube.privacy to 'private', or add -Public."
    }
    & "$PSScriptRoot\push_video.ps1" -Folder $full -Target $Target
    Write-Host "`n=== Uploading to YouTube ($privacy) ===" -ForegroundColor Cyan
    Invoke-Remote $Target ".venv/bin/python tools/publish/run.py '$rel' --platforms youtube"
}

Write-Host "`n=== Subtitles ===" -ForegroundColor Cyan
$paths = @("tools/publish/captions.py", "tools/publish/quota.py", "tools/publish/rules.py", "config/publication_rules.json")   # sent each time: no deployment needed
if ($CaptionsOnly) { $paths += @(Get-ChildItem (Join-Path $full "output") -Filter *.srt | ForEach-Object { "$rel/output/$($_.Name)" }) }
Send-Tar -Target $Target -Paths $paths
$option = if ($Replace) { " --replace" } else { "" }
if ($Force) { $option += " --force" }
Invoke-Remote $Target ".venv/bin/python tools/publish/captions.py '$rel'$option"
Write-Host "`nDone. Check the video, then set its visibility in YouTube Studio." -ForegroundColor Green
