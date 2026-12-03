# Offline behavior tests. No installer or vendor executable is launched.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3.0

$installerPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'win_install.ps1'
. $installerPath

function Assert-That($condition, $message) {
    if (-not $condition) { throw $message }
}

# Exercise real native exit handling with the built-in command interpreter.
$global:LASTEXITCODE = 0
$version = Invoke-InstallerCommand $env:ComSpec @('/d', '/c', 'echo 1.2.3')
Assert-That ("$version".Trim() -eq '1.2.3') 'The native command did not return its stdout.'
$nativeFailure = $null
try {
    Invoke-InstallerCommand $env:ComSpec @('/d', '/c', 'exit 19') | Out-Null
} catch {
    $nativeFailure = $_
}
Assert-That ($nativeFailure -and $nativeFailure.Exception.Message -match '\b19\b') 'Native exit 19 was not reported.'
Assert-That ($global:LASTEXITCODE -eq 0) 'The native wrapper changed the caller exit code.'

# Shortcut command discovery and replace every network and native boundary.
function Get-Command {
    param($Name, $CommandType, $ErrorAction)
    switch ($Name) {
        'git' { return @{ Source = 'fake-git.exe' } }
        'curl.exe' {
            if ($script:scenario.Curl) { return @{ Source = 'fake-curl.exe' } }
        }
        default { throw "Unexpected command lookup $Name" }
    }
}

function Invoke-RestMethod {
    param($Uri)
    if ($script:scenario.MetadataFails) { throw 'mock metadata failure' }
    switch -Regex ($Uri) {
        '/latest$' { return '1.2.3' }
        '/manifest\.json$' {
            $info = @{ size = 1024; checksum = $script:expectedHash }
            return @{ platforms = @{ 'win32-x64' = $info; 'win32-arm64' = $info } }
        }
        '/manifests/windows_(amd64|arm64)\.json$' {
            return @{ url = 'https://fixture.invalid/agy.exe'; version = '1.2.3'; sha512 = $script:expectedHash }
        }
        default { throw "Unexpected metadata request $Uri" }
    }
}

function Invoke-WebRequest {
    param([switch]$UseBasicParsing, $Method, $Uri, $OutFile, $ErrorAction)
    if ($Method -eq 'Head') { return @{ Headers = @{ 'Content-Length' = '1024' } } }
    if ($Uri -in @('https://claude.ai/install.ps1', 'https://antigravity.google/cli/install.ps1')) {
        $script:calls.Add('official-download')
        Assert-That ($Uri -eq $script:officialUrl) 'The fallback chose the wrong provider.'
        [IO.File]::WriteAllText($OutFile, '# Fake official installer')
        return
    }
    if ($Uri -notmatch '^https://(fixture\.invalid/agy|downloads\.claude\.ai/claude-code-releases/1\.2\.3/win32-x64/claude)\.exe$') {
        throw "Unexpected download $Uri"
    }
    $script:calls.Add('web-download')
    Assert-That (-not [IO.File]::Exists($OutFile)) 'Download reused an existing or partial file.'
    if ($script:scenario.DownloadFails) {
        [IO.File]::WriteAllText($OutFile, 'partial web download')
        throw 'mock download failure'
    }
    $bytes = if ($script:scenario.BadHash) { 'corrupt payload' } else { 'valid mock binary' }
    [IO.File]::WriteAllText($OutFile, $bytes)
}

function Invoke-InstallerCommand {
    param($File, [string[]]$Arguments, [switch]$ShowOutput)
    if ($File -eq 'fake-curl.exe') {
        $script:calls.Add('curl')
        $outFile = $Arguments[[array]::IndexOf($Arguments, '-o') + 1]
        Assert-That (-not [IO.File]::Exists($outFile)) 'curl reused an existing file.'
        Assert-That ($ShowOutput -and ('--progress-bar' -in $Arguments)) 'curl progress is hidden.'
        [IO.File]::WriteAllText($outFile, 'partial curl download')
        throw 'mock curl exit 22'
    }

    if ((Split-Path -Leaf $File) -eq 'powershell.exe') {
        $script:calls.Add('official-run')
        Assert-That ($Arguments[-2] -eq '-File' -and [IO.File]::Exists($Arguments[-1])) 'Official installer file is missing.'
        if ($script:scenario.OfficialFails) { throw 'mock official exit 30' }
        if (-not $script:scenario.NoBinary) { [IO.File]::WriteAllText($script:bin, 'valid mock binary') }
        return
    }

    Assert-That ([IO.File]::Exists($File)) "Unexpected missing native fixture $File"
    Assert-That ($Arguments.Count -eq 1) 'Unexpected CLI arguments.'
    if ($Arguments[0] -eq 'install') {
        $script:calls.Add('setup')
        if ($script:scenario.SetupFails) { throw 'mock setup exit 21' }
        if ($script:scenario.Provider -eq 'claude' -and -not $script:scenario.NoBinary) {
            [IO.File]::WriteAllText($script:bin, 'valid mock binary')
        }
        return
    }

    Assert-That ($File -eq $script:bin -and $Arguments[0] -eq '--version') 'Version check targeted the wrong binary.'
    $script:calls.Add('version')
    switch ([IO.File]::ReadAllText($File)) {
        'broken original' { throw 'mock existing executable failed' }
        default {
            if ($script:scenario.BadVersion) { return 'no version information' }
            return '1.2.3'
        }
    }
}

function Test-Scenario($name, $provider, $expectedCalls, $options = @{}, $expectedError = '') {
    $script:scenario = @{
        Provider = $provider
        Curl = $false
        MetadataFails = $false
        DownloadFails = $false
        BadHash = $false
        MissingHash = $false
        SetupFails = $false
        OfficialFails = $false
        NoBinary = $false
        BadVersion = $false
        Existing = ''
        FinalContents = ''
    }
    foreach ($key in $options.Keys) { $script:scenario[$key] = $options[$key] }
    $script:calls = [Collections.Generic.List[string]]::new()

    $root = Join-Path ([IO.Path]::GetTempPath()) "neo-ai-test-$([guid]::NewGuid())"
    $env:USERPROFILE = Join-Path $root 'profile'
    $env:LOCALAPPDATA = Join-Path $root 'local'
    $env:PROCESSOR_ARCHITECTURE = 'AMD64'
    $env:PROCESSOR_ARCHITEW6432 = ''
    $script:bin = if ($provider -eq 'claude') { Join-Path $env:USERPROFILE '.local\bin\claude.exe' } else { Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe' }
    $script:officialUrl = if ($provider -eq 'claude') { 'https://claude.ai/install.ps1' } else { 'https://antigravity.google/cli/install.ps1' }
    $legacy = if ($provider -eq 'claude') {
        Join-Path $env:USERPROFILE '.claude\downloads\claude-1.2.3-win32-x64.exe'
    } else {
        Join-Path $env:LOCALAPPDATA 'antigravity\staging\agy.exe'
    }

    try {
        [IO.Directory]::CreateDirectory((Split-Path -Parent $legacy)) | Out-Null
        [IO.File]::WriteAllText($legacy, 'old download')
        [IO.Directory]::CreateDirectory((Split-Path -Parent $script:bin)) | Out-Null
        if ($script:scenario.Existing) { [IO.File]::WriteAllText($script:bin, $script:scenario.Existing) }
        $fixture = Join-Path $root 'fixture.txt'
        [IO.File]::WriteAllText($fixture, 'valid mock binary')
        $algorithm = if ($provider -eq 'claude') { 'SHA256' } else { 'SHA512' }
        $script:expectedHash = if (-not $script:scenario.MissingHash) {
            (Get-FileHash -LiteralPath $fixture -Algorithm $algorithm).Hash.ToLowerInvariant()
        }

        $messages = & {
            try {
                Invoke-WindowsAiInstall $provider
            } catch {
                $_.Exception.Message
            }
        } 6>&1
        $done = @($messages | Where-Object { "$_" -like '*끝났어요.*' })
        if ($expectedError) {
            Assert-That ($done.Count -eq 0) "$name displayed success after failure."
            $reported = $messages -join ' '
            Assert-That ($reported -match $expectedError) "$name did not report the expected error. Received: $reported"
        } else {
            Assert-That ($done.Count -eq 1) "$name did not display exactly one success message."
        }
        Assert-That (($script:calls -join ',') -eq $expectedCalls) "$name used unexpected steps ($($script:calls -join ','))."
        Assert-That ([IO.File]::ReadAllText($legacy) -eq 'old download') "$name changed the old download."
        $leftovers = @(Get-ChildItem -LiteralPath $root -Recurse -Force | Where-Object Name -Match '^(neo-ai-install-|.+\.neo-backup-)')
        Assert-That ($leftovers.Count -eq 0) "$name left temporary install files."
        if ($script:scenario.FinalContents) {
            Assert-That ([IO.File]::ReadAllText($script:bin) -eq $script:scenario.FinalContents) "$name changed the existing binary."
        }
        if ($provider -eq 'gemini' -and $script:scenario.SetupFails -and -not $script:scenario.Existing -and -not $script:scenario.DownloadFails) {
            Assert-That (-not [IO.File]::Exists($script:bin)) "$name left a binary after failed setup."
        }
        Write-Host "PASS $name"
    } finally {
        if ($root.StartsWith([IO.Path]::GetTempPath(), [StringComparison]::OrdinalIgnoreCase) -and
            (Split-Path -Leaf $root) -like 'neo-ai-test-*' -and [IO.Directory]::Exists($root)) {
            Remove-Item -LiteralPath $root -Recurse -Force
        }
    }
}

$environmentNames = @('USERPROFILE', 'LOCALAPPDATA', 'PROCESSOR_ARCHITECTURE', 'PROCESSOR_ARCHITEW6432')
$savedEnvironment = @{}
foreach ($var in $environmentNames) { $savedEnvironment[$var] = [Environment]::GetEnvironmentVariable($var) }

try {
    foreach ($provider in @('claude', 'gemini')) {
        Test-Scenario "$provider normal install" $provider 'web-download,setup,version'
        Test-Scenario "$provider curl failure then web success" $provider 'curl,web-download,setup,version' @{ Curl = $true }
        Test-Scenario "$provider stale file and checksum mismatch" $provider 'web-download' @{ BadHash = $true } '체크섬이 일치하지'
        Test-Scenario "$provider missing checksum" $provider 'web-download' @{ MissingHash = $true } '올바른 체크섬이 없'
        Test-Scenario "$provider setup failed" $provider 'web-download,setup' @{ SetupFails = $true } 'mock setup exit 21'
        Test-Scenario "$provider invalid version output" $provider 'web-download,setup,version' @{ BadVersion = $true } '버전 번호를 확인하지'
        Test-Scenario "$provider official nonzero exit" $provider 'web-download,official-download,official-run' @{ DownloadFails = $true; OfficialFails = $true } 'mock official exit 30'
        Test-Scenario "$provider official zero exit without a binary" $provider 'web-download,official-download,official-run' @{ DownloadFails = $true; NoBinary = $true } '실행 파일을 찾을 수 없'
        $fallbackCalls = if ($provider -eq 'claude') { 'official-download,official-run,version' } else { 'official-download,official-run,version,setup,version' }
        Test-Scenario "$provider metadata failure then verified official install" $provider $fallbackCalls @{ MetadataFails = $true }
        Test-Scenario "$provider both downloads fail then verified official install" $provider "curl,web-download,$fallbackCalls" @{ Curl = $true; DownloadFails = $true }
    }

    Test-Scenario 'claude existing healthy binary' 'claude' 'version' @{ Existing = 'valid mock binary'; FinalContents = 'valid mock binary' }
    Test-Scenario 'claude setup exit zero without a binary' 'claude' 'web-download,setup' @{ NoBinary = $true } '실행 파일을 찾을 수 없'
    Test-Scenario 'gemini existing healthy binary' 'gemini' 'version,setup,version' @{ Existing = 'valid mock binary'; FinalContents = 'valid mock binary' }
    Test-Scenario 'gemini existing binary but setup fails' 'gemini' 'version,setup' @{ Existing = 'valid mock binary'; SetupFails = $true; FinalContents = 'valid mock binary' } 'mock setup exit 21'
    Test-Scenario 'gemini repairs a broken binary' 'gemini' 'version,web-download,setup,version' @{ Existing = 'broken original'; FinalContents = 'valid mock binary' }
    Test-Scenario 'gemini restores an existing file after setup failure' 'gemini' 'version,web-download,setup' @{ Existing = 'broken original'; SetupFails = $true; FinalContents = 'broken original' } 'mock setup exit 21'
    Test-Scenario 'gemini official installer masks setup failure' 'gemini' 'web-download,official-download,official-run,version,setup' @{ DownloadFails = $true; SetupFails = $true } 'mock setup exit 21'
} finally {
    foreach ($var in $environmentNames) { [Environment]::SetEnvironmentVariable($var, $savedEnvironment[$var]) }
}
