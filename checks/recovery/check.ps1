$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
function Wait-Web {
    $deadline = [DateTime]::UtcNow.AddSeconds(35)
    do {
        try { [void](Invoke-RestMethod "$base/api/sessions" -TimeoutSec 2); return } catch { Start-Sleep -Milliseconds 100 }
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'Web did not recover'
}
function Wait-Stage($id, $stage) {
    $deadline = [DateTime]::UtcNow.AddSeconds(40)
    do {
        $record = Invoke-RestMethod "$base/api/runs/$id"
        if ($record.events[-1].stage -eq $stage) { return $record }
        Start-Sleep -Milliseconds 30
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Did not reach $stage for $id"
}
function Crash-Web([switch]$RestartRunner) {
    docker compose kill -s SIGKILL web
    if ($LASTEXITCODE) { throw 'Crash injection failed' }
    if ($RestartRunner) {
        docker compose restart runner
        if ($LASTEXITCODE) { throw 'Runner restart failed' }
    }
    docker compose start web
    if ($LASTEXITCODE) { throw 'Web restart failed' }
    Wait-Web
}
$records = @()
$quota = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType application/json -Body '{"scenario":"quota_recover","budget":15}'
[void](Wait-Stage $quota.id 'quota_wait')
Crash-Web
$quotaResult = Wait-Stage $quota.id 'completed'
if ($quotaResult.events[-1].reason -eq 'INFRASTRUCTURE_INTERRUPTED') { throw 'Quota wait was not restored' }
if (@($quotaResult.events | Where-Object stage -eq attempt_started).Count -ne 3) { throw 'Quota attempt history changed' }
$records += $quotaResult

foreach ($boundary in 'artifact','completed') {
    $identifier = (Get-Content checks/recovery/seed_checkpoint.py -Raw | docker compose exec -T web python - $boundary).Trim()
    if ($LASTEXITCODE) { throw 'Checkpoint injection failed' }
    Crash-Web
    $record = Wait-Stage $identifier 'completed'
    if (@($record.events | Where-Object stage -eq generation_session).Count -ne 1) { throw 'Saved artifact was regenerated' }
    if ($boundary -eq 'artifact' -and $record.events[-1].reason -ne 'INFRASTRUCTURE_INTERRUPTED') { throw 'Unreliable checkpoint resumed' }
    if ($boundary -eq 'completed' -and @($record.events | Where-Object stage -eq completed).Count -ne 1) { throw 'Completed outcome repeated' }
    $records += $record
}

$active = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType application/json -Body '{"scenario":"slow_execution","budget":30}'
[void](Wait-Stage $active.id 'buggy')
Start-Sleep -Milliseconds 400
Crash-Web -RestartRunner
$record = Wait-Stage $active.id 'completed'
if ($record.events[-1].reason -ne 'INFRASTRUCTURE_INTERRUPTED') { throw 'Interrupted execution received a new budget' }
if (@($record.events | Where-Object stage -eq generation_session).Count -ne 1) { throw 'Interrupted execution was regenerated' }
$left = docker ps -aq --filter "label=benchmark.run_id=$($active.id)"
if ($left) { throw 'Interrupted evaluation container leaked' }
$records += $record
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path (Get-Location) 'checks/recovery/results.json'), ($records | ConvertTo-Json -Depth 70), $utf8)
Write-Output 'Quota, saved-artifact, completed-outcome and active-execution crash recovery passed.'
