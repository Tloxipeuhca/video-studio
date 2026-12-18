# push_video.ps1 - Sends an edited video from the PC to the Linux server, which will publish it
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\push_video.ps1 videos\2026-11-28_xxx
#   powershell -ExecutionPolicy Bypass -File tools\deploy\push_video.ps1 videos\2026-11-28_xxx -Schedule "2026-11-28T18:00"
#
# Sent: publish.json and output\ (final video, thumbnails), SUIVI.md, quiz.md, montage\ (the editing scripts),
# without output\archive. published.json: only if the server has none.
# -WithSource also sends source\ and output\archive (heavy, not needed to publish): the server keeps the videos,
# so send them before emptying the PC folder.
# A publish.json modified on the web page is not overwritten: the script stops and shows how to fetch
#   it. -Force overwrites it anyway.
# -Schedule writes "schedule" into publish.json (server local time if no time zone) before sending:
#           the server timer publishes at that time. Without "schedule", publishing is manual only.
#   -Account youtube=ChannelA,tiktok=Other: account of each platform (written into publish.json). When a platform has
#            several accounts in .env and publish.json does not name one, the script asks which one.
param([Parameter(Mandatory = $true)][string]$Folder, [string]$Schedule = "", [string]$Target = "", [switch]$Force, [switch]$WithSource,
      [ValidatePattern('^[A-Za-z0-9_=,-]{0,200}$')][string]$Account = "")
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

$full = (Resolve-Path $Folder).Path
if (-not $full.StartsWith("$Root\videos\")) { throw "The folder must be inside $Root\videos" }
$rel = $full.Substring($Root.Length + 1).Replace("\", "/")
$meta = Join-Path $full "publish.json"
if (-not (Test-Path $meta)) { throw "publish.json missing in $full" }

$json = Get-Content $meta -Raw -Encoding UTF8 | ConvertFrom-Json
$video = Join-Path $full $json.video
if (-not (Test-Path $video)) { throw "Video not found: $video" }

# "edited_on_server" is set by the web page: a local file without the same value is older
$mark = ssh $Target "grep -o 'edited_on_server.*' '$RemoteDir/$rel/publish.json' 2>/dev/null || true"
if ($LASTEXITCODE -ne 0) { throw "Could not reach $Target" }
if (-not $Force -and "$mark" -match '(\d{4}-\d\d-\d\dT[0-9:+.\-]+)') {
    $edited = $Matches[1]
    # read as text: ConvertFrom-Json would turn the date into a DateTime
    if (-not (Get-Content $meta -Raw -Encoding UTF8).Contains($edited)) {
        throw ("publish.json was modified on the web page ($edited). Fetch it first:`n" +
               "  scp `"${Target}:$RemoteDir/$rel/publish.json`" `"$meta`"`n" +
               "or run again with -Force to replace the server version.")
    }
}

if ($Schedule) {
    [void][datetime]::Parse($Schedule)   # format check before writing
    $py = Join-Path $Root ".venv\Scripts\python.exe"; if (-not (Test-Path $py)) { $py = "python" }
    # Written through Python: keeps UTF-8 without BOM and the file layout
    & $py -c "import json,sys; p=sys.argv[1]; d=json.load(open(p,encoding='utf-8')); d['schedule']=sys.argv[2]; open(p,'w',encoding='utf-8').write(json.dumps(d,ensure_ascii=False,indent=2)+'\n')" $meta $Schedule
    if ($LASTEXITCODE -ne 0) { throw "Could not write schedule" }
    Write-Host "schedule = $Schedule" -ForegroundColor Cyan
}

# Accounts: nothing is guessed when a platform has several. The answer goes into publish.json.
$py = Join-Path $Root ".venv\Scripts\python.exe"; if (-not (Test-Path $py)) { $py = "python" }
$given = @{}
foreach ($item in ($Account -split ",")) { if ($item -match "^(youtube|tiktok|instagram)=(.+)$") { $given[$Matches[1]] = $Matches[2] } }
$already = (Get-Content $meta -Raw -Encoding UTF8 | ConvertFrom-Json).accounts
$logged = if (Test-Path (Join-Path $full "published.json")) { Get-Content (Join-Path $full "published.json") -Raw -Encoding UTF8 | ConvertFrom-Json } else { $null }
foreach ($platform in @("youtube", "tiktok") + $(if ($json.instagram) { @("instagram") } else { @() })) {
    $names = @("default") + @(($Config["VS_$($platform.ToUpper())_ACCOUNTS"] -split ",") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $named = $already -and $already.PSObject.Properties.Name -contains $platform
    $done = $logged -and $logged.PSObject.Properties.Name -contains $platform
    $choice = $null
    if ($given.ContainsKey($platform)) { $choice = $given[$platform] }
    elseif ($names.Count -gt 1 -and -not $named -and -not $done) {
        Write-Host "`nSeveral $platform accounts: which one(s) for this video?" -ForegroundColor Yellow
        for ($i = 0; $i -lt $names.Count; $i++) { Write-Host ("  {0}. {1}" -f ($i + 1), $names[$i]) }
        $answer = Read-Host "Number(s), comma separated"
        $picked = @($answer -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        if (-not $picked.Count -or ($picked | Where-Object { $_ -notmatch '^\d+$' -or [int]$_ -lt 1 -or [int]$_ -gt $names.Count })) {
            throw "No valid $platform account chosen: nothing was sent."
        }
        $choice = ($picked | ForEach-Object { $names[[int]$_ - 1] }) -join ","
    }
    if ($choice) {
        & $py -c "import json,sys; p=sys.argv[1]; d=json.load(open(p,encoding='utf-8')); a=d.setdefault('accounts',{}); v=sys.argv[3].split(','); a[sys.argv[2]]=v[0] if len(v)==1 else v; open(p,'w',encoding='utf-8').write(json.dumps(d,ensure_ascii=False,indent=2)+'
')" $meta $platform $choice
        if ($LASTEXITCODE -ne 0) { throw "Could not write the $platform account" }
        Write-Host "$platform account(s) = $choice" -ForegroundColor Cyan
    }
}

Write-Host "=== Sending $rel to $Target ===" -ForegroundColor Cyan
$paths = @("$rel/publish.json", "$rel/output")
if (Test-Path (Join-Path $full "quiz.md")) { $paths += "$rel/quiz.md" }     # read by the web page
if (Test-Path (Join-Path $full "SUIVI.md")) { $paths += "$rel/SUIVI.md" }   # notes of the video, read before the next ones
if (Test-Path (Join-Path $full "montage")) { $paths += "$rel/montage" }     # the editing scripts
if ($WithSource -and (Test-Path (Join-Path $full "source"))) { $paths += "$rel/source" }
# published.json: sent only if the server has none yet (after that, the server is the reference)
if (Test-Path (Join-Path $full "published.json")) {
    $remote = ssh $Target "test -f '$RemoteDir/$rel/published.json' && echo PRESENT || echo ABSENT"
    if ($remote -match "ABSENT") { $paths += "$rel/published.json"; Write-Host "published.json missing on the server: sent." -ForegroundColor Yellow }
}
Send-Tar -Target $Target -Paths $paths -Exclude $(if ($WithSource) { @() } else { @("$rel/output/archive") })
Invoke-Remote $Target ".venv/bin/python tools/publish/run.py '$rel' --dry-run"
Write-Host "`nOn the server. Publishing: automatic at the 'schedule' time, or manual:" -ForegroundColor Green
Write-Host "  ssh $Target `"cd $RemoteDir && .venv/bin/python tools/publish/run.py '$rel'`""
Write-Host "TikTok draft: copy its caption to the clipboard with"
Write-Host "  powershell -ExecutionPolicy Bypass -File tools\deploy\tiktok_caption.ps1 $Folder"
