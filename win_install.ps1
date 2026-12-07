# NEO: 윈도우에서 Claude Code / Antigravity(Gemini) CLI 설치
param(
    [ValidateSet('claude', 'gemini')]
    [string]$Who = 'claude'
)

function Invoke-InstallerCommand {
    param([string]$File, [string[]]$Arguments, [switch]$ShowOutput)

    $PSNativeCommandUseErrorActionPreference = $false
    $previousExitCode = Get-Variable -Name LASTEXITCODE -Scope Global -ValueOnly -ErrorAction SilentlyContinue
    $global:LASTEXITCODE = $null
    try {
        if ($ShowOutput) {
            & $File @Arguments
        } else {
            # Windows PowerShell can surface redirected native stderr as error records.
            $ErrorActionPreference = 'Continue'
            $output = & $File @Arguments 2>&1
        }
        $code = $global:LASTEXITCODE
    } finally {
        $global:LASTEXITCODE = $previousExitCode
    }
    if ($code -ne 0) {
        if ($null -eq $code) { throw "명령을 실행할 수 없어요. ($File)" }
        throw "명령이 실패했어요. (종료 코드 $code, $File)"
    }
    if (-not $ShowOutput) { $output | Where-Object { $_ -is [string] } }
}

function Get-File($url, $out, $mb) {
    Write-Host ("내려받는 중 · 약 {0}MB (아래 막대가 100%가 되면 다운로드가 끝나요)" -f $mb)
    $curl = Get-Command curl.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($curl) {
        try {
            Invoke-InstallerCommand $curl.Source @('-L', '--fail', '--retry', '3', '--retry-delay', '2', '--progress-bar', '-o', $out, $url) -ShowOutput
            return
        } catch {
            Write-Host "curl 다운로드가 실패해서 다른 방법으로 다시 받을게요..." -ForegroundColor Yellow
            if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force }
        }
    }
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $out -ErrorAction Stop
}

function Get-Release($provider, $arch) {
    if ($provider -eq 'claude') {
        $base = 'https://downloads.claude.ai/claude-code-releases'
        $platform = if ($arch -eq 'ARM64') { 'win32-arm64' } else { 'win32-x64' }
        $version = ([string](Invoke-RestMethod -Uri "$base/latest")).Trim()
        if ($version -notmatch '^\d+\.\d+\.\d+(?:-[\w.-]+)?$') { throw "버전 정보를 받지 못했어요." }
        $info = (Invoke-RestMethod -Uri "$base/$version/manifest.json").platforms.$platform
        $mb = if ($info.size -gt 0) { [int]($info.size / 1MB) } else { 250 }
        return @{
            Url = "$base/$version/$platform/claude.exe"
            Version = $version
            Checksum = $info.checksum
            Algorithm = 'SHA256'
            ChecksumLength = 64
            SizeMB = $mb
        }
    }

    $platform = if ($arch -eq 'ARM64') { 'windows_arm64' } else { 'windows_amd64' }
    $info = Invoke-RestMethod -Uri "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/$platform.json"
    if ($info.url -notmatch '^https://') { throw "다운로드 주소를 받지 못했어요." }
    $mb = 250
    try {
        $size = [int64](Invoke-WebRequest -UseBasicParsing -Method Head -Uri $info.url).Headers['Content-Length']
        if ($size -gt 0) { $mb = [int]($size / 1MB) }
    } catch {
        # The size estimate is optional.
    }
    return @{
        Url = $info.url
        Version = $info.version
        Checksum = $info.sha512
        Algorithm = 'SHA512'
        ChecksumLength = 128
        SizeMB = $mb
    }
}

function Assert-CliWorks($bin) {
    if (-not (Test-Path -LiteralPath $bin -PathType Leaf)) { throw "설치된 실행 파일을 찾을 수 없어요. ($bin)" }
    $version = (Invoke-InstallerCommand $bin @('--version')) -join ' '
    if ($version -notmatch '(?<![\d.])\d+\.\d+\.\d+(?![\d.])') {
        throw "설치된 CLI에서 버전 번호를 확인하지 못했어요. ($bin)"
    }
}

function Install-WithOfficialScript($provider, $stage) {
    $url = if ($provider -eq 'claude') { 'https://claude.ai/install.ps1' } else { 'https://antigravity.google/cli/install.ps1' }
    $scriptFile = Join-Path $stage 'official.ps1'
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    Write-Host "공식 설치 스크립트로 설치할게요 (몇 분 걸릴 수 있어요)..."
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $scriptFile -ErrorAction Stop
    if ((Get-Item -LiteralPath $scriptFile).Length -eq 0) { throw "공식 설치 스크립트가 비어 있어요." }
    Invoke-InstallerCommand $powershell @('-NoLogo', '-NoProfile', '-File', $scriptFile) | Out-Null
}

function Install-AgyBinary($payload, $bin) {
    [IO.Directory]::CreateDirectory((Split-Path -Parent $bin)) | Out-Null
    Unblock-File -LiteralPath $payload -ErrorAction SilentlyContinue
    $backup = "$bin.neo-backup-$([guid]::NewGuid())"
    $replaced = Test-Path -LiteralPath $bin -PathType Leaf
    if ($replaced) {
        [IO.File]::Replace($payload, $bin, $backup)
    } else {
        [IO.File]::Move($payload, $bin)
    }

    try {
        Invoke-InstallerCommand $bin @('install') | Out-Null
        Assert-CliWorks $bin
    } catch {
        $installError = $_
        try {
            if ($replaced) {
                [IO.File]::Replace($backup, $bin, [NullString]::Value)
            } else {
                Remove-Item -LiteralPath $bin -Force
            }
        } catch {
            $details = if ($replaced) { " 백업 파일은 $backup 에 있어요." }
            throw "$($installError.Exception.Message) 설치 파일을 복구하지 못했어요. ($($_.Exception.Message))$details"
        }
        throw $installError
    }
    if ($replaced) { Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue }
}

function Invoke-WindowsAiInstall($provider) {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

    $isClaude = $provider -eq 'claude'
    $name = if ($isClaude) { 'Claude Code' } else { 'Antigravity(Gemini)' }
    $bin = if ($isClaude) { Join-Path $env:USERPROFILE '.local\bin\claude.exe' } else { Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe' }
    $stage = $null
    $mutex = [Threading.Mutex]::new($false, "Local\NEO.WinAiInstall.$provider")
    $locked = $false
    try {
        try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
        if (-not $locked) { throw "$name 설치가 이미 진행 중이에요." }

        $alreadyInstalled = $false
        if (Test-Path -LiteralPath $bin -PathType Leaf) {
            try {
                Assert-CliWorks $bin
                $alreadyInstalled = $true
            } catch {
                Write-Host "기존 $name 실행 파일을 확인할 수 없어 복구를 시도할게요." -ForegroundColor Yellow
            }
        }

        if ($alreadyInstalled) {
            if (-not $isClaude) {
                # An older NEO installer could leave a working EXE after setup failed.
                Invoke-InstallerCommand $bin @('install') | Out-Null
                Assert-CliWorks $bin
            }
            Write-Host "$name 설치를 확인했어요."
        } else {
            $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
            if ($arch -notin @('AMD64', 'ARM64')) { throw "지원하지 않는 Windows 아키텍처예요. ($arch)" }

            if ($isClaude -and -not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) {
                Write-Host "Claude Code에서 사용할 Git을 먼저 설치할게요..."
                try {
                    Invoke-InstallerCommand 'winget.exe' @('install', '-e', '--id', 'Git.Git', '--silent', '--disable-interactivity', '--accept-source-agreements', '--accept-package-agreements') | Out-Null
                    $env:Path += ";$env:ProgramFiles\Git\cmd"
                } catch {
                    Write-Host "Git 설치를 확인하지 못했어요. Claude Code 설치는 계속할게요. ($($_.Exception.Message))" -ForegroundColor Yellow
                }
            }

            # Use the same volume as the installed binary and isolate each download.
            $stageRoot = if ($isClaude) { $env:USERPROFILE } else { $env:LOCALAPPDATA }
            $stage = Join-Path $stageRoot "neo-ai-install-$([guid]::NewGuid())"
            [IO.Directory]::CreateDirectory($stage) | Out-Null
            $payload = Join-Path $stage (Split-Path -Leaf $bin)
            $downloaded = $false

            try {
                $release = Get-Release $provider $arch
                Write-Host "$name $($release.Version) 설치를 시작할게요."
                Get-File $release.Url $payload $release.SizeMB
                $downloaded = $true
            } catch {
                Write-Host "빠른 경로에서 파일을 받지 못했어요. ($($_.Exception.Message))" -ForegroundColor Yellow
                Install-WithOfficialScript $provider $stage
                if (-not $isClaude) {
                    # The upstream installer may return zero even when native setup fails.
                    Assert-CliWorks $bin
                    Invoke-InstallerCommand $bin @('install') | Out-Null
                }
                Assert-CliWorks $bin
            }

            if ($downloaded) {
                Write-Host "파일 확인 중..."
                $expectedChecksum = [string]$release.Checksum
                if ($expectedChecksum -notmatch ('^[a-f0-9]{' + $release.ChecksumLength + '}$')) {
                    throw "배포 정보에 올바른 체크섬이 없어요."
                }
                if ((Get-FileHash -LiteralPath $payload -Algorithm $release.Algorithm).Hash -ne $expectedChecksum) {
                    throw "받은 파일의 체크섬이 일치하지 않아요."
                }
                Write-Host "설치 설정 중... (윈도우 보안 검사 때문에 1~2분 걸릴 수 있어요)"
                if ($isClaude) {
                    Invoke-InstallerCommand $payload @('install') | Out-Null
                    Assert-CliWorks $bin
                } else {
                    Install-AgyBinary $payload $bin
                }
            }
        }

        Write-Host "끝났어요. 이 창을 닫고 NEO에서 [내 계정으로 로그인]을 눌러 주세요." -ForegroundColor Green
    } finally {
        if ($stage) {
            foreach ($file in @('claude.exe', 'agy.exe', 'official.ps1')) {
                Remove-Item -LiteralPath (Join-Path $stage $file) -Force -ErrorAction SilentlyContinue
            }
            try { [IO.Directory]::Delete($stage) } catch {
                Write-Warning "임시 폴더를 정리하지 못했어요. ($stage)"
            }
        }
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        Invoke-WindowsAiInstall $Who
    } catch {
        Write-Host "설치를 완료하지 못했어요. $($_.Exception.Message)" -ForegroundColor Red
        exit 1
    }
}
