param([string] $Distribution = 'Ubuntu')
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

if (-not (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 18444 -State Listen -ErrorAction SilentlyContinue)) {
    wsl.exe -d $Distribution -- sh "$linuxRepo/checks/codex/run-strict-wsl-auth.sh" status $runtime
    if ($LASTEXITCODE -ne 0) {
        throw 'WSL ChatGPT login required. Run run-strict-wsl-auth.sh login before starting the harness.'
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
    docker compose up -d --wait
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose services did not start.' }
    & (Join-Path $PSScriptRoot 'probe-wsl-gateway.ps1') -Distribution $Distribution -ReadinessOnly
    if ($LASTEXITCODE -ne 0) { throw 'Worker could not verify WSL gateway readiness.' }
}
finally {
    Pop-Location
}
