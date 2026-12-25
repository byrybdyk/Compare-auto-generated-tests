param([string] $Distribution = 'Ubuntu', [switch] $EnableCodex, [switch] $RestartGateway,
      [switch] $PrepareLogin, [switch] $RenewCertificate, [switch] $ManualScientific,
      [ValidatePattern('^[a-z0-9][a-z0-9_-]*$')] [string] $ManualProject = 'benchmark-manual-44')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ($ManualScientific -and -not $EnableCodex) { throw 'ManualScientific requires EnableCodex.' }
$codexCompose = @('-f', 'compose.yaml', '-f', 'compose.codex.yaml')
$webUrl = 'http://127.0.0.1:8000'
if ($ManualScientific) {
    $codexCompose += @('-f', 'compose.manual-scientific.yaml', '-p', $ManualProject)
    $webUrl = 'http://127.0.0.1:18044'
}
if (-not $ManualScientific) {
    Push-Location $repo
    try {
        $runningWeb = docker compose ps --status running -q web
        if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Compose services.' }
        if ($runningWeb) {
            docker compose up -d --wait runner
        } else {
            docker compose up -d --build --wait web runner
        }
        if ($LASTEXITCODE -ne 0) { throw 'Web and Runner startup failed.' }
    } finally {
        Pop-Location
        }
}
$stage = Join-Path $repo '.scratch/strict-wsl'
if (-not (Test-Path (Join-Path $stage 'codex'))) {
    & (Join-Path $PSScriptRoot 'stage-wsl-admission.ps1')
}
Copy-Item (Join-Path $PSScriptRoot 'check.mjs') $stage
$linuxPath = wsl.exe -d $Distribution -- wslpath -u ($repo.Replace('\', '/'))
if ($LASTEXITCODE -ne 0 -or -not $linuxPath) { throw 'Cannot resolve the repository path in WSL' }
$linuxRepo = $linuxPath.Trim()
$runtime = "$linuxRepo/.scratch/strict-wsl"
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 18444 -State Listen -ErrorAction SilentlyContinue
$certificateNearExpiry = $false
if ($listener -and -not $RenewCertificate) {
    wsl.exe -d $Distribution -- sh -c 'openssl x509 -checkend 300 -noout -in ~/.local/state/compare-v01-admission-gateway/ca.pem >/dev/null 2>&1'
    $certificateNearExpiry = $LASTEXITCODE -ne 0
}
if ($RestartGateway -or $RenewCertificate -or $certificateNearExpiry) {
    wsl.exe -d $Distribution -- python3 "$linuxRepo/checks/codex/restart_gateway.py"
    if ($LASTEXITCODE -ne 0) { throw 'Protected gateway reload failed.' }
    $deadline = [DateTime]::UtcNow.AddSeconds(12)
    while ($listener -and [DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 200
        $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 18444 -State Listen -ErrorAction SilentlyContinue
    }
    if ($listener) { throw 'Port 18444 did not close after the protected gateway stopped.' }
}

if (-not $listener) {
    if (-not $EnableCodex) {
        wsl.exe -d $Distribution -- sh "$linuxRepo/checks/codex/run-strict-wsl-auth.sh" status $runtime
        if ($LASTEXITCODE -ne 0) {
            throw 'WSL ChatGPT login required. Run run-strict-wsl-auth.sh login before starting the harness.'
        }
    }
    $quoted = @($Distribution, "$linuxRepo/checks/codex/run-wsl-gateway.sh", $runtime) |
        ForEach-Object { "'" + $_.Replace("'", "''") + "'" }
    $launch = "wsl.exe -d $($quoted[0]) -- sh $($quoted[1]) $($quoted[2])"
    if ($RenewCertificate) { $launch += ' --renew' }
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($launch))
    $gateway = Start-Process powershell.exe -ArgumentList '-NoProfile','-EncodedCommand',$encoded `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $stage 'gateway.out.log') `
        -RedirectStandardError (Join-Path $stage 'gateway.err.log')
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        if ($gateway.HasExited) { throw 'WSL gateway stopped. Check .scratch/strict-wsl/gateway.err.log.' }
        $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 18444 -State Listen -ErrorAction SilentlyContinue
        if ($listener) { break }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $listener) { throw 'WSL gateway did not open its Windows loopback port.' }
}

Push-Location $repo
try {
    if ($EnableCodex) {
        $cert = (wsl.exe -d $Distribution -- sh -c 'cat ~/.local/state/compare-v01-admission-gateway/ca.pem') -join "`n"
        if ($LASTEXITCODE -ne 0) { throw 'Cannot load the gateway certificate.' }
        $token = (wsl.exe -d $Distribution -- sh -c 'cat ~/.local/state/compare-v01-admission-gateway/token').Trim()
        if ($LASTEXITCODE -ne 0 -or $token.Length -lt 32) { throw 'Cannot load the gateway token.' }
        $previousConfig = [Environment]::GetEnvironmentVariable('BENCHMARK_CODEX_GATEWAY_CONFIG_JSON')
        $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON = @{certificate = $cert + "`n"; token = $token;
            url = 'https://host.docker.internal:18444'} | ConvertTo-Json -Compress
        try {
            docker compose @codexCompose up -d --build --wait web runner
            if ($LASTEXITCODE -ne 0) { throw 'Web and Runner startup failed.' }
            # Compose can retain the old environment-backed secret with an unchanged service config.
            $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON |
                docker compose @codexCompose exec -T web python -c "import json, os, sys; sys.exit(json.load(sys.stdin) != json.load(open(os.environ['CODEX_GATEWAY_CONFIG'])))"
            if ($LASTEXITCODE -ne 0) {
                docker compose @codexCompose up -d --no-deps --force-recreate --wait web
            }
        }
        finally {
            [Environment]::SetEnvironmentVariable('BENCHMARK_CODEX_GATEWAY_CONFIG_JSON', $previousConfig)
        }
        if ($LASTEXITCODE -ne 0) { throw 'Docker Compose services did not start.' }
    }
    if ($EnableCodex -and -not $PrepareLogin) {
        $status = $null
        $statusDeadline = [DateTime]::UtcNow.AddSeconds(40)
        do {
            try {
                $status = Invoke-RestMethod "$webUrl/api/providers/codex" -TimeoutSec 15
                if ($status.ready -or $status.reason -notin 'READINESS_BUSY','SERVICE_UNAVAILABLE') { break }
            } catch { }
            Start-Sleep -Milliseconds 300
        } while ([DateTime]::UtcNow -lt $statusDeadline)
        if ($null -eq $status) { throw 'Worker HTTP readiness did not recover after Compose recreation.' }
        if ($status.ready) {
            Write-Output 'Docker Worker verified GPT-6.2 Sol readiness.'
        } elseif ($status.reason -eq 'AUTH_REQUIRED') {
            Write-Output "Gateway reachable. Open $webUrl, select Codex and sign in."
        } else {
            throw "Worker could not verify the WSL gateway ($($status.reason))."
        }
    } elseif (-not $EnableCodex) {
        & (Join-Path $PSScriptRoot 'probe-wsl-gateway.ps1') -Distribution $Distribution -ReadinessOnly
        if ($LASTEXITCODE -ne 0) { throw 'Worker could not verify WSL gateway readiness.' }
    }
}
finally {
    Pop-Location
}
