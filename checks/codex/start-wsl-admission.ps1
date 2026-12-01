param([string] $Distribution = 'Ubuntu', [switch] $EnableCodex, [switch] $RestartGateway, [switch] $PrepareLogin)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$stage = Join-Path $repo '.scratch/strict-wsl'
if (-not (Test-Path (Join-Path $stage 'codex'))) {
    & (Join-Path $PSScriptRoot 'stage-wsl-admission.ps1')
}
Copy-Item (Join-Path $PSScriptRoot 'check.mjs') $stage
$linuxPath = wsl.exe -d $Distribution -- wslpath -u ($repo.Replace('\', '/'))
if ($LASTEXITCODE -ne 0 -or -not $linuxPath) { throw 'Cannot resolve the repository path in WSL' }
$linuxRepo = $linuxPath.Trim()
$runtime = "$linuxRepo/.scratch/strict-wsl"
if ($RestartGateway) {
    wsl.exe -d $Distribution -- python3 "$linuxRepo/checks/codex/restart_gateway.py"
    if ($LASTEXITCODE -ne 0) { throw 'Protected gateway reload failed.' }
}

if (-not (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 18444 -State Listen -ErrorAction SilentlyContinue)) {
    if (-not $EnableCodex) {
        wsl.exe -d $Distribution -- sh "$linuxRepo/checks/codex/run-strict-wsl-auth.sh" status $runtime
        if ($LASTEXITCODE -ne 0) {
            throw 'WSL ChatGPT login required. Run run-strict-wsl-auth.sh login before starting the harness.'
        }
    }
    $quoted = @($Distribution, "$linuxRepo/checks/codex/run-wsl-gateway.sh", $runtime) |
        ForEach-Object { "'" + $_.Replace("'", "''") + "'" }
    $launch = "wsl.exe -d $($quoted[0]) -- sh $($quoted[1]) $($quoted[2])"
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
        $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON = @{certificate = $cert + "`n"; token = $token;
            url = 'https://host.docker.internal:18444'} | ConvertTo-Json -Compress
        try {
            docker compose -f compose.yaml -f compose.codex.yaml up -d --build --wait
        }
        finally {
            Remove-Item Env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON -ErrorAction SilentlyContinue
        }
    } else {
        docker compose up -d --wait
    }
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose services did not start.' }
    if ($EnableCodex -and -not $PrepareLogin) {
        $status = $null
        $statusDeadline = [DateTime]::UtcNow.AddSeconds(25)
        do {
            try { $status = Invoke-RestMethod 'http://127.0.0.1:8000/api/providers/codex' -TimeoutSec 20; break }
            catch { Start-Sleep -Milliseconds 100 }
        } while ([DateTime]::UtcNow -lt $statusDeadline)
        if ($null -eq $status) { throw 'Worker HTTP readiness did not recover after Compose recreation.' }
        if ($status.ready) {
            Write-Output 'Docker Worker verified GPT-6.2 Sol readiness.'
        } elseif ($status.reason -eq 'AUTH_REQUIRED') {
            Write-Output 'Gateway reachable. Open http://127.0.0.1:8000, select Codex and sign in.'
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
