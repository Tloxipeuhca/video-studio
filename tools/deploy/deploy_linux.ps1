# deploy_linux.ps1 - Deploys video-studio to the server (VS_SERVER:VS_SERVER_DIR from .env) and sets up its .venv
#
#   powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1
#   powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1 -InstallTimer    # + systemd timers (publishing 5 min, statistics 6 h, new videos 15 min, subtitles nightly)
#   powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1 -InstallWeb      # + web page container (docs\web.md)
#
# Sent: tools/, assets/, docs/, tests/, requirements*.txt, pytest.ini, README.md, .env.example, .env
#       and the files of the web container (Dockerfile, compose.yaml, .dockerignore, VERSION)
#       .env is the machine configuration: the same file serves the PC and the server.
# Never sent: secrets/, private/, .venv, videos (see push_video.ps1).
param([string]$Target = "", [switch]$InstallTimer, [switch]$InstallWeb, [switch]$SkipTests)
. "$PSScriptRoot\common.ps1"
if (-not $Target) { $Target = $DefaultTarget }

Write-Host "=== System prerequisites on $Target ===" -ForegroundColor Cyan
$pre = ssh $Target "for c in python3 ffmpeg ffprobe gopass; do command -v `$c >/dev/null || echo MISSING:`$c; done; python3 -c 'import venv, ensurepip' 2>/dev/null || echo MISSING:python3-venv; ls /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf >/dev/null 2>&1 || echo MISSING:fonts-dejavu-core"
if ($pre -match "MISSING") { $pre | Write-Host -ForegroundColor Yellow; throw "System prerequisites missing on $Target" }
Write-Host "OK"

# shown at the bottom of the web page. Version: VERSION (major.minor) + number of commits, so every
# commit increments it. Build: the deployed commit and the time ("+modified": uncommitted changes).
$version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$commit = "unknown"
if (Get-Command git -ErrorAction SilentlyContinue) {
    $version += ".$(git -C $Root rev-list --count HEAD)"
    $commit = "$(git -C $Root rev-parse --short HEAD)"
    if (git -C $Root status --porcelain) { $commit += "+modified" }
}
$build = @{ version = $version; commit = $commit; built = (Get-Date -Format "yyyy-MM-ddTHH:mm:sszzz") } | ConvertTo-Json -Compress
[IO.File]::WriteAllText((Join-Path $Root "tools\build.json"), $build)   # UTF-8 without BOM
Write-Host "Version $version, build $commit"

Write-Host "`n=== Uploading the code ===" -ForegroundColor Cyan
$paths = @("tools", "config", "assets", "docs", "tests", "requirements.txt", "requirements-dev.txt", "pytest.ini", "README.md", ".env", ".env.example", "Dockerfile", "compose.yaml", ".dockerignore", "VERSION") |
    Where-Object { Test-Path (Join-Path $Root $_) }
Send-Tar -Target $Target -Paths $paths -Exclude @("__pycache__", "*.pyc", "tools/bench/results")
Invoke-Remote $Target "chmod 600 .env && grep -E '^VS_(SECRETS|GOPASS)' .env"

Write-Host "`n=== .venv ===" -ForegroundColor Cyan
Invoke-Remote $Target "{ [ -x .venv/bin/python ] || python3 -m venv .venv; } && .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r requirements.txt -r requirements-dev.txt && .venv/bin/python -m pip list --format=freeze | grep -iE 'pillow|google-api|requests|pytest'"

if (-not $SkipTests) {
    Write-Host "`n=== Unit tests (no network) ===" -ForegroundColor Cyan
    Invoke-Remote $Target ".venv/bin/python -m pytest -q tests"
}

if ($InstallTimer) {
    Write-Host "`n=== systemd timers (user) ===" -ForegroundColor Cyan
    Invoke-Remote $Target "mkdir -p ~/.config/systemd/user && for u in publish stats stats-recent captions; do sed 's|@VS_SERVER_DIR@|$RemoteDir|g' tools/deploy/systemd/video-studio-`$u.service > ~/.config/systemd/user/video-studio-`$u.service && cp tools/deploy/systemd/video-studio-`$u.timer ~/.config/systemd/user/; done && systemctl --user daemon-reload && systemctl --user enable --now video-studio-publish.timer video-studio-stats.timer video-studio-stats-recent.timer video-studio-captions.timer && systemctl --user list-timers 'video-studio-*' --no-pager"
    Write-Host "To run them without an open session: ssh $Target 'sudo loginctl enable-linger `$USER'" -ForegroundColor Yellow
}

if ($InstallWeb) {
    Write-Host "`n=== Web page (container + secret broker) ===" -ForegroundColor Cyan
    # the image is built first: the page stays up meanwhile
    Invoke-Remote $Target "mkdir -p videos stats run && chmod 700 run && .venv/bin/python tools/web/server.py --init && docker compose build web"
    # former installation as a systemd service: it holds the port
    Invoke-Remote $Target "{ systemctl --user disable --now video-studio-web.service 2>/dev/null; rm -f ~/.config/systemd/user/video-studio-web.service; true; }"
    Invoke-Remote $Target "mkdir -p ~/.config/systemd/user && sed 's|@VS_SERVER_DIR@|$RemoteDir|g' tools/deploy/systemd/video-studio-secrets.service > ~/.config/systemd/user/video-studio-secrets.service && systemctl --user daemon-reload && systemctl --user enable video-studio-secrets.service && systemctl --user restart video-studio-secrets.service && sleep 2 && systemctl --user is-active video-studio-secrets.service"
    Invoke-Remote $Target "docker compose up -d --force-recreate web && sleep 6 && docker compose ps web && docker compose logs --tail 5 web"
    Write-Host "Reverse proxy configuration: ssh $Target 'cd $RemoteDir && .venv/bin/python tools/web/server.py --traefik'" -ForegroundColor Yellow
} else {
    # a web page already installed picks up the new code and settings
    Invoke-Remote $Target 'if docker container inspect video-studio-web >/dev/null 2>&1; then systemctl --user restart video-studio-secrets.service && docker compose up -d --build --force-recreate web; fi'
}

Write-Host "`nDeployment done. Check: ssh $Target 'cd $RemoteDir && .venv/bin/python tools/publish/selftest.py'" -ForegroundColor Green
