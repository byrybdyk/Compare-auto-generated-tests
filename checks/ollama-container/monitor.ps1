param([string]$Name='initial')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$output = Join-Path $root ".local/ollama-container-$Name-monitor.jsonl"
$stop = Join-Path $root ".local/ollama-container-$Name-monitor.stop"
if (Test-Path $output) { throw 'Fresh monitor output required' }
$utf8 = New-Object System.Text.UTF8Encoding($false)
while (!(Test-Path $stop)) {
    $sample = @{at=[DateTimeOffset]::UtcNow.ToString('o')}
    $sample.gpu = nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,utilization.memory --format=csv,noheader,nounits
    $sample.stats = docker stats --no-stream --format '{{json .}}' compare-auto-generated-tests-ollama-1
    $sample.free_ram_kib = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
    [IO.File]::AppendAllText($output, (($sample | ConvertTo-Json -Compress) + "`n"), $utf8)
    Start-Sleep -Milliseconds 300
}
