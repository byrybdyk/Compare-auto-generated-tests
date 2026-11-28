# Read-only host observation. No API, shell commands or credentials are exposed to Worker.
param([Parameter(Mandatory=$true)][int]$ServerProcessId, [string]$ServerLog)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$directory = Join-Path $root '.local/ollama-observer'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding($false)
$idleSince = $null
while ($true) {
    try {
        $processes = @(Get-CimInstance Win32_Process)
        $server = @($processes | Where-Object ProcessId -eq $ServerProcessId)
        $expected = Join-Path $root '.local/ollama-v0.40.18/bin/ollama.exe'
        $alive = $server.Count -eq 1 -and $server[0].ExecutablePath -eq $expected -and $server[0].CommandLine -match '\bserve\b'
        # Include ALL native runners, so a detached/reparented process cannot be missed.
        $runners = @($processes | Where-Object { $_.Name -eq 'llama-server.exe' -or ($_.Name -eq 'ollama.exe' -and $_.CommandLine -match '\brunner\b') } | ForEach-Object { [int]$_.ProcessId })
        $now = [DateTimeOffset]::UtcNow
        if ($alive -and $runners.Count -eq 0) {
            if ($null -eq $idleSince) { $idleSince = $now }
        } else { $idleSince = $null }
        $idle = 0
        if ($null -ne $idleSince) { $idle = ($now - $idleSince).TotalSeconds }
        $aborted = $null
        if ($ServerLog -and (Test-Path -LiteralPath $ServerLog)) {
            $abortLine = Get-Content -LiteralPath $ServerLog -Tail 300 | Where-Object { $_ -match 'msg="Load failed".*sha256-4a188102020e9c9530b687fd6400f775c45e90a0d7baafe65bd0a36963fbb7ba.*context canceled' } | Select-Object -Last 1
            if ($abortLine -match '^time=([^ ]+) ') { $aborted = ([DateTimeOffset]::Parse($Matches[1])).ToUniversalTime().ToString('o') }
        }
        $status = @{schema=1; version='0.40.18'; observed_at=$now.ToString('o'); server_alive=[bool]$alive; server_pid=$ServerProcessId; runner_pids=@($runners); idle_seconds=$idle; load_aborted_at=$aborted}
        $temporary = Join-Path $directory 'status.tmp'
        [IO.File]::WriteAllText($temporary, ($status | ConvertTo-Json -Compress), $utf8)
        Move-Item -LiteralPath $temporary -Destination (Join-Path $directory 'status.json') -Force
        if (!$alive) { break }
    } catch { $idleSince = $null }
    Start-Sleep -Milliseconds 200
}
