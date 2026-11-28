# Repeatable local acceptance. Real model runs are a separate explicit UI script.
param([switch]$Recovery, [switch]$ProtectedExport)
$ErrorActionPreference = 'Stop'
$logName = if ($Recovery) { 'recovery-logs' } elseif ($ProtectedExport) { 'protected-export-logs' } else { 'logs' }
$directory = Join-Path (Get-Location) "checks/acceptance/$logName"
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding($false)
$results = @()
function Check($name, [scriptblock]$action) {
    $ErrorActionPreference = 'Continue'
    $started = [DateTimeOffset]::UtcNow
    $LASTEXITCODE = 0
    try {
        $output = & $action 2>&1
        $exitCode = $LASTEXITCODE
        $powershellErrors = @($output | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] -and $_.FullyQualifiedErrorId -notmatch '^NativeCommandError' })
        if ($powershellErrors.Count) { $exitCode = -1 }
    } catch {
        $output = @($_)
        $exitCode = -1
    }
    [IO.File]::WriteAllText((Join-Path $directory "$name.txt"), (($output | ForEach-Object { $_.ToString() }) -join "`n"), $utf8)
    $script:results += @{name=$name; exit_code=$exitCode; started_at=$started.ToString('o'); seconds=([DateTimeOffset]::UtcNow-$started).TotalSeconds}
    [IO.File]::WriteAllText((Join-Path $directory 'summary.json'), ($script:results | ConvertTo-Json -Depth 5), $utf8)
    if ($exitCode) { throw "Acceptance failed: $name ($exitCode), see checks/acceptance/$logName/$name.txt" }
    Write-Output "PASS $name"
}
if ($ProtectedExport) {
    Check 'copy-tests' { docker compose cp tests web:/tmp/tests }
    Check 'protected-reporting' { docker compose exec -T -e CHECK_PROTECTED_CREDENTIAL=1 web python /tmp/tests/integration_reporting.py }
    Check 'protected-cancellation' { docker compose exec -T -e CHECK_PROTECTED_CREDENTIAL=1 web python /tmp/tests/integration_cancellation.py }
    Check 'save-report-data' { docker compose cp web:/tmp/reporting-results.json checks/acceptance/mock/protected-reporting.json }
    Check 'save-report-zip' { docker compose cp web:/tmp/reporting.zip checks/acceptance/mock/protected-reporting.zip }
    Check 'save-cancel-data' { docker compose cp web:/tmp/cancellation-results.json checks/acceptance/mock/protected-cancellation.json }
    return
}
if ($Recovery) {
    Check 'pair-regression' { powershell -NoProfile -File pilots/youtube-dl-1/check.ps1 }
    Check 'recovery' { powershell -NoProfile -File checks/recovery/check.ps1 }
    Copy-Item checks/recovery/results.json checks/acceptance/mock/recovery.json
    Check 'cancel-recovery' { powershell -NoProfile -File checks/cancellation/restart-check.ps1 }
    Copy-Item checks/cancellation/restart-results.json checks/acceptance/mock/cancel-recovery.json
    Copy-Item checks/cancellation/restart-partial.zip checks/acceptance/mock/cancel-recovery.zip
    Check 'ollama-warm-cancel' { node ui/ollama-cancel-test.mjs }
    Copy-Item checks/cancellation/ollama-ui.json checks/acceptance/ollama-warm-cancel.json
    Check 'ollama-unload' { Invoke-RestMethod http://127.0.0.1:11434/api/chat -Method Post -ContentType application/json -Body '{"model":"qwen2.5-coder:3b","messages":[],"keep_alive":0}' | Out-Null }
    Check 'ollama-cold-cancel' { node ui/ollama-cancel-test.mjs }
    Copy-Item checks/cancellation/ollama-ui.json checks/acceptance/ollama-cold-cancel.json
    Check 'ollama-crash-recovery' { powershell -NoProfile -File checks/cancellation/ollama-recovery-check.ps1 }
    Copy-Item checks/cancellation/ollama-recovery.json checks/acceptance/ollama-crash-recovery.json
    return
}
Check 'copy-tests' { docker compose cp tests web:/tmp/tests }
Check 'unit' { docker compose exec -T -e PYTHONPATH=/src web python -m unittest discover -s /tmp/tests -p test_*.py }
Check 'copy-gateway-tests' { docker compose cp checks/codex web:/tmp/codex-checks }
Check 'gateway' { docker compose exec -T -e PYTHONPATH=/tmp/codex-checks web python -m unittest discover -s /tmp/codex-checks -p test_wsl_admission_gateway.py }
Check 'api' { docker compose exec -T -e PYTHONPATH=/src web python /tmp/tests/integration_api.py }
Check 'runner' { Get-Content tests/integration_runner.py -Raw -ErrorAction Stop | docker compose exec -T runner python - }
Check 'runner-control' { Get-Content tests/integration_runner_control.py -Raw -ErrorAction Stop | docker compose exec -T -e CHECK_ACTIVE_RUNNER=1 runner python - }
Check 'quota-api' { docker compose exec -T web python /tmp/tests/integration_quota.py }
Check 'cancellation-api' { docker compose exec -T web python /tmp/tests/integration_cancellation.py }
Check 'live-api' { docker compose exec -T web python /tmp/tests/integration_live.py }
Check 'reporting-api' { docker compose exec -T web python /tmp/tests/integration_reporting.py }
Check 'mock-browser' { node ui/browser-test.mjs }
Check 'history-browser' { node ui/history-test.mjs }
Check 'codex-simulated-browser' { node ui/codex-test.mjs }
Check 'quota-browser' { node ui/quota-test.mjs }
Check 'cancel-browser' { node ui/cancellation-test.mjs }
Check 'live-browser' { node ui/live-test.mjs }
Check 'report-browser' { node ui/report-test.mjs }
