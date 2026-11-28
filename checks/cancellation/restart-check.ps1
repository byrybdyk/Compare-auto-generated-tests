$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
$created = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType application/json -Body '{"provider":"Mock","defect":"youtube-dl-1","scenario":"slow_checks","budget":30,"repeats":2}'
$deadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    $record = Invoke-RestMethod "$base/api/runs/$($created.id)"
    if ($record.events[-1].stage -eq 'buggy') { break }
    Start-Sleep -Milliseconds 30
} while ([DateTime]::UtcNow -lt $deadline)
if ($record.events[-1].stage -ne 'buggy') { throw 'Did not reach active execution' }
Get-Content checks/cancellation/mark_requested.py -Raw | docker compose exec -T -e PYTHONPATH=/src web python - $created.session_id
if ($LASTEXITCODE) { throw 'Cancellation commit failed' }
docker compose kill -s SIGKILL web
if ($LASTEXITCODE) { throw 'Crash injection failed' }
docker compose start web
if ($LASTEXITCODE) { throw 'Web restart failed' }
$deadline = [DateTime]::UtcNow.AddSeconds(40)
do {
    try {
        $session = Invoke-RestMethod "$base/api/sessions/$($created.session_id)" -TimeoutSec 2
        if ($session.summary.terminal -eq $session.summary.planned) { break }
    } catch { }
    Start-Sleep -Milliseconds 100
} while ([DateTime]::UtcNow -lt $deadline)
if ($session.summary.terminal -ne 2) { throw 'Pending cancellation did not recover' }
if ($session.runs[0].status -ne 'CANCELLED_DURING_EXECUTION' -or $session.runs[1].status -ne 'CANCELLED_BEFORE_START') { throw 'Cancellation statuses changed' }
if (($session.runs | Measure-Object attempts -Sum).Sum -ne 1) { throw 'Cancelled work resumed' }
$left = docker ps -aq --filter "label=benchmark.run_id=$($created.id)"
if ($left) { throw 'Evaluation container leaked after restart' }
$records = @($session.runs | ForEach-Object { Invoke-RestMethod "$base/api/runs/$($_.id)" })
if (@($records[0].events | Where-Object stage -eq generation_session).Count -ne 1) { throw 'Cancelled generation repeated' }
$utf8 = New-Object System.Text.UTF8Encoding($false)
$result = @{session=$session; records=$records} | ConvertTo-Json -Depth 70
[IO.File]::WriteAllText((Join-Path (Get-Location) 'checks/cancellation/restart-results.json'), $result, $utf8)
Invoke-WebRequest "$base/api/sessions/$($created.session_id)/export" -OutFile checks/cancellation/restart-partial.zip -UseBasicParsing
Write-Output 'Committed cancellation survives crash, stops owned execution and never resumes.'
