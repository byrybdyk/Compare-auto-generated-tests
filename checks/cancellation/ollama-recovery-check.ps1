$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
$readyDeadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    try { Invoke-RestMethod "$base/api/sessions" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Milliseconds 100 }
} while ([DateTime]::UtcNow -lt $readyDeadline)
Invoke-RestMethod http://127.0.0.1:11434/api/chat -Method Post -ContentType application/json -Body '{"model":"qwen2.5-coder:3b","messages":[],"keep_alive":0}' | Out-Null
$created = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType application/json -Body '{"provider":"Ollama","defect":"youtube-dl-1","methods":["C"]}'
$deadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    $record = Invoke-RestMethod "$base/api/runs/$($created.id)"
    if (@($record.events | Where-Object { $_.event.type -eq 'started' }).Count) { break }
    Start-Sleep -Milliseconds 30
} while ([DateTime]::UtcNow -lt $deadline)
if (!@($record.events | Where-Object { $_.event.type -eq 'started' }).Count) { throw 'Generation not started' }
docker compose kill -s SIGKILL web
if ($LASTEXITCODE) { throw 'Crash injection failed' }
docker compose start web
if ($LASTEXITCODE) { throw 'Restart failed' }
$deadline = [DateTime]::UtcNow.AddSeconds(40)
do {
    try {
        $record = Invoke-RestMethod "$base/api/runs/$($created.id)" -TimeoutSec 2
        if ($record.events[-1].stage -eq 'completed') { break }
    } catch { }
    Start-Sleep -Milliseconds 100
} while ([DateTime]::UtcNow -lt $deadline)
if ($record.events[-1].reason -ne 'INFRASTRUCTURE_INTERRUPTED') { throw 'Recovery did not complete' }
if (@($record.events | Where-Object stage -eq generation_session).Count -ne 1) { throw 'Interrupted generation repeated' }
if (@($record.events | Where-Object stage -eq cancellation_requested).Count) { throw 'Crash mislabeled as user cancel' }
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path (Get-Location) 'checks/cancellation/ollama-recovery.json'), ($record | ConvertTo-Json -Depth 70), $utf8)
Write-Output 'Cold Ollama crash recovery passed without cancellation intent.'
