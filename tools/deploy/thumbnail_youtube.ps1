# thumbnail_youtube.ps1 - From the PC: applies the thumbnail of videos already on YouTube (50 units each)
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\thumbnail_youtube.ps1 videos\2026-12-18_edu-maths-5e-05-p1 [...]
#   ... -DryRun        show what would be sent
#   ... -Force         send even if the image is already applied or the quota left cannot pay for it
#
# The thumbnail file is the one in the folder ON THE SERVER (push_video.ps1 sends it). The same image is never
# sent twice (thumbnails.json next to published.json).
param([Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)][string[]]$Folder, [switch]$DryRun, [switch]$Force)
$Target = ""
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$rels = foreach ($f in $Folder) {
    $full = (Resolve-Path $f -ErrorAction SilentlyContinue)
    $rel = if ($full) { $full.Path.Substring($Root.Length + 1).Replace("\", "/") } else { $f.Replace("\", "/") }
    if ($rel -notmatch '^videos/[A-Za-z0-9_./-]+$') { throw "Folder name not supported: $rel" }
    "'$rel'"
}
Send-Tar -Target $Target -Paths @("tools/publish/thumbnail.py", "tools/publish/quota.py", "tools/publish/rules.py", "config/publication_rules.json")
$option = ""
if ($DryRun) { $option += " --dry-run" }
if ($Force) { $option += " --force" }
Invoke-Remote $Target ".venv/bin/python tools/publish/thumbnail.py $($rels -join ' ')$option"
