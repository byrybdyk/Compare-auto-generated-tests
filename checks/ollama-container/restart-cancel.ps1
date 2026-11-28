# Controlled service fault: stop Go processing, cancel its client, replace service.
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
$paused = $false
try {
    Get-Content checks/ollama-container/unload.py -Raw | docker compose exec -T web python -
    if ($LASTEXITCODE) { throw 'Unload failed' }
    $created = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType application/json -Body '{"provider":"Ollama","defect":"youtube-dl-1","methods":["C"],"budget":30}'
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    do {
        $record = Invoke-RestMethod "$base/api/runs/$($created.id)"
        $event = @($record.events | Where-Object { $_.event.type -eq 'started' })
        $state = (docker compose exec -T ollama cat /state/status.json) | ConvertFrom-Json
        if ($event.Count -and $state.runner_pids.Count) { break }
        Start-Sleep -Milliseconds 30
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$event.Count -or !$state.runner_pids.Count -or !$event[-1].event.service_instance) { throw 'Expected active model and bound service instance' }
    docker compose exec -T ollama kill -STOP $state.server_pid
    if ($LASTEXITCODE) { throw 'Fault injection failed' }
    $paused = $true
    Invoke-RestMethod "$base/api/sessions/$($created.session_id)/cancel" -Method Post -Headers @{'X-Benchmark-Intent'='cancel-session'} | Out-Null
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $record = Invoke-RestMethod "$base/api/runs/$($created.id)"
        if (@($record.events | Where-Object stage -eq generation_stopped).Count) { break }
        Start-Sleep -Milliseconds 30
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!@($record.events | Where-Object stage -eq generation_stopped).Count) { throw 'Original client did not stop' }
    docker compose stop -t 2 ollama
    if ($LASTEXITCODE) { throw 'Service did not stop' }
    $paused = $false
    docker compose start ollama
    if ($LASTEXITCODE) { throw 'Service restart failed' }
    $deadline = [DateTime]::UtcNow.AddSeconds(35)
    do {
        $record = Invoke-RestMethod "$base/api/runs/$($created.id)"
        if ($record.events[-1].stage -eq 'completed') { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'checks/ollama-container/restart-during-cancel.json'), ($record | ConvertTo-Json -Depth 70), $utf8)
    if ($record.events[-1].status -ne 'CANCELLED_DURING_EXECUTION') { throw 'Pending cancellation did not finalize after service restart' }
    $probe = @($record.events | Where-Object stage -eq provider_cleanup_probe)[-1]
    if ($probe.verification -ne 'container_restarted_after_request_stopped') { throw 'Expected changed-namespace cleanup proof' }
    if (@($record.events | Where-Object stage -eq generation_session).Count -ne 1) { throw 'Cancelled generation resumed' }
    if (@($record.events | Where-Object stage -eq buggy).Count) { throw 'Cancelled run entered Runner' }
    Write-Output 'Cancellation survives paused backend and service restart; old compute gone, no reload or fresh generation.'
} finally {
    if ($paused) { docker compose exec -T ollama kill -CONT $state.server_pid }
}
