param([string]$OutputDirectory = '.scratch/protocol-v2')
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
$ready = Invoke-RestMethod "$base/api/providers/ollama"
if (!$ready.ready -or $ready.prompt_version -ne 'universal-2' -or
    $ready.protocol_version -ne 'generation-2' -or $ready.parameters.temperature -ne 0.2) {
    throw 'Frozen Ollama protocol is unavailable'
}
$body = '{"provider":"Ollama","defect":"youtube-dl-1","methods":["A","C"],"requirements":["Full","Short"],"master_seed":71537,"generation_profile":"pilot","repeats":1,"budget":120}'
$session = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType 'application/json' -Body $body
Write-Output "Pilot session $($session.session_id)"
$route = "$base/api/sessions/$($session.session_id)"
$deadline = [DateTime]::UtcNow.AddMinutes(18)
do {
    $snapshot = Invoke-RestMethod $route
    if ($snapshot.summary.terminal -eq 4 -or @($snapshot.runs | Where-Object status -eq 'PAUSED').Count) { break }
    Start-Sleep -Seconds 1
} while ([DateTime]::UtcNow -lt $deadline)
$report = Invoke-RestMethod "$route/report"
New-Item -ItemType Directory -Force $OutputDirectory | Out-Null
$directory = (Resolve-Path $OutputDirectory).Path
$report | ConvertTo-Json -Depth 100 | Set-Content -Encoding UTF8 (Join-Path $directory "$($session.session_id).json")
Invoke-WebRequest -UseBasicParsing "$route/export" -OutFile (Join-Path $directory "$($session.session_id).zip")
if ($report.runs.Count -ne 4 -or $report.scientific_groups.Count) { throw 'Pilot cohort is mislabeled' }
foreach ($run in $report.runs) {
    $request = @($run.events | Where-Object {$_.event.type -eq 'request'})
    if ($request.Count -ne 1 -or $request[0].event.body.options.temperature -ne 0.2 -or
        $request[0].event.body.options.seed -ne $run.settings.seeds.llm -or $request[0].event.body.truncate -ne $false -or
        $request[0].event.body.shift -ne $false) { throw "Unexpected model request for $($run.id)" }
    $inputData = $request[0].event.body.messages[1].content | ConvertFrom-Json
    $names = @($inputData.PSObject.Properties.Name | Sort-Object)
    if (($names -join ',') -ne 'buggy_code,interface,requirements') { throw 'Unexpected input keys' }
    $context = $run.events | Where-Object stage -eq 'context'
    if ($inputData.requirements -cne $context.requirements -or $inputData.buggy_code -cne $context.buggy_code) {
        throw 'Model request differs from the saved input'
    }
    [pscustomobject]@{method=$run.method; requirements=$run.requirements; status=$run.status; reason=$run.reason;
        D=$run.metrics.D; F=$run.metrics.F; checks=$run.execution_counters.completed_checks;
        phases=@($run.phases | ForEach-Object {"$($_.revision)/$($_.phase):$($_.result.status)"})} | ConvertTo-Json -Compress
}
if ($snapshot.summary.terminal -ne 4) { throw 'Pilot has unfinished runs' }
