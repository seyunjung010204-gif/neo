# NEO: 윈도우에서 Claude Code / Antigravity(Gemini) CLI 설치
# 공식 설치 스크립트와 같은 주소·같은 검증(체크섬)을 쓰되, 큰 파일(수백 MB)을 curl.exe 로 진행률을 보여 주며 빠르게 받는다.
# (공식 스크립트는 PowerShell 내장 다운로드라 느리고, 받는 동안 화면에 아무것도 안 나와 멈춘 것처럼 보인다)
param([string]$Who = "claude")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

function Done($name) {
    Write-Host ""
    Write-Host "끝났어요. 이 창을 닫고 NEO에서 [내 계정으로 로그인]을 눌러 주세요." -ForegroundColor Green
}

function Get-File($url, $out, $mb) {
    Write-Host ("내려받는 중 · 약 {0}MB (아래 막대가 100%가 되면 끝나요)" -f $mb)
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        & $curl.Source -L --fail --retry 3 --retry-delay 2 -C - --progress-bar -o $out $url
        if ($LASTEXITCODE -eq 0) { return }
        Write-Host "curl 다운로드가 실패해서 다른 방법으로 다시 받을게요..." -ForegroundColor Yellow
        Remove-Item $out -Force -ErrorAction SilentlyContinue
    }
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $out
}

function Official($url) {
    Write-Host "공식 설치 스크립트로 설치할게요 (몇 분 걸릴 수 있어요)..."
    Invoke-Expression (Invoke-RestMethod $url)
}

if ($Who -eq "claude") {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Host "Claude 에 필요한 Git 을 먼저 설치할게요..."
        winget install -e --id Git.Git --silent --disable-interactivity --accept-source-agreements --accept-package-agreements
        $env:Path += ";C:\Program Files\Git\cmd"
    }
    try {
        $base = "https://downloads.claude.ai/claude-code-releases"
        $plat = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "win32-arm64" } else { "win32-x64" }
        $ver = ("" + (Invoke-RestMethod "$base/latest")).Trim()
        if ($ver -notmatch '^\d+\.\d+\.\d+') { throw "버전 정보를 받지 못했어요" }
        $info = (Invoke-RestMethod "$base/$ver/manifest.json").platforms.$plat
        $dir = "$env:USERPROFILE\.claude\downloads"
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $f = "$dir\claude-$ver-$plat.exe"
        Write-Host "Claude Code $ver 설치를 시작할게요."
        Get-File "$base/$ver/$plat/claude.exe" $f ([int]($info.size / 1MB))
        Write-Host "파일 확인 중..."
        if ((Get-FileHash $f -Algorithm SHA256).Hash.ToLower() -ne $info.checksum) { Remove-Item $f -Force; throw "받은 파일이 손상됐어요" }
        Write-Host "설치 설정 중... (윈도우 보안 검사 때문에 1~2분 멈춘 듯 보일 수 있어요)"
        & $f install
        Start-Sleep -Seconds 1
        Remove-Item $f -Force -ErrorAction SilentlyContinue
    } catch {
        Write-Host ("빠른 설치가 안 돼서({0}) 공식 방법으로 다시 할게요." -f $_) -ForegroundColor Yellow
        Official "https://claude.ai/install.ps1"
    }
    Done "Claude"
}
elseif ($Who -eq "gemini") {
    $bin = Join-Path $env:LOCALAPPDATA "agy\bin\agy.exe"
    if (Test-Path $bin) { Write-Host "Antigravity(Gemini) 는 이미 설치돼 있어요."; Done "Gemini"; return }
    try {
        $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
        $plat = if ($arch -eq "ARM64") { "windows_arm64" } else { "windows_amd64" }
        $m = Invoke-RestMethod "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/$plat.json"
        $stage = Join-Path $env:LOCALAPPDATA "antigravity\staging"
        New-Item -ItemType Directory -Force -Path $stage | Out-Null
        $f = Join-Path $stage "agy.exe"
        $mb = 250
        try { $mb = [int]([int64](Invoke-WebRequest -UseBasicParsing -Method Head -Uri $m.url).Headers["Content-Length"] / 1MB) } catch {}
        Write-Host "Google Antigravity CLI(Gemini) $($m.version) 설치를 시작할게요."
        Get-File $m.url $f $mb
        Write-Host "파일 확인 중..."
        if ((Get-FileHash $f -Algorithm SHA512).Hash.ToLower() -ne ("" + $m.sha512).ToLower()) { Remove-Item $f -Force; throw "받은 파일이 손상됐어요" }
        New-Item -ItemType Directory -Force -Path (Split-Path $bin) | Out-Null
        Copy-Item $f $bin -Force
        Unblock-File $bin -ErrorAction SilentlyContinue
        Remove-Item $f -Force -ErrorAction SilentlyContinue
        Write-Host "설치 설정 중... (윈도우 보안 검사 때문에 1~2분 멈춘 듯 보일 수 있어요)"
        try { & $bin install } catch {}
    } catch {
        Write-Host ("빠른 설치가 안 돼서({0}) 공식 방법으로 다시 할게요." -f $_) -ForegroundColor Yellow
        Official "https://antigravity.google/cli/install.ps1"
    }
    Done "Gemini"
}
