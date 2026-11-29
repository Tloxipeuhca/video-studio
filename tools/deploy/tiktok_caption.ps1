# tiktok_caption.ps1 - Copies the TikTok caption (text and hashtags) of a video to the clipboard
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\tiktok_caption.ps1 videos\2026-11-28_xxx
#
# Drafts sent in "inbox" mode arrive without a caption: paste it in TikTok with Ctrl+V.
param([Parameter(Mandatory = $true)][string]$Folder)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path

$py = Join-Path $Root ".venv\Scripts\python.exe"; if (-not (Test-Path $py)) { $py = "python" }
[Console]::OutputEncoding = [Text.Encoding]::UTF8   # emoji coming from Python
$lines = & $py (Join-Path $Root "tools\publish\caption.py") $Folder
if ($LASTEXITCODE -ne 0) { throw "Could not build the caption" }

$text = $lines -join "`r`n"
Set-Clipboard -Value $text
Write-Host $text
Write-Host "`nCopied to the clipboard: paste it in TikTok (Ctrl+V)." -ForegroundColor Green
