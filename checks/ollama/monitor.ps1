param([string]$OutputPath = '.local/ollama-v0.40.18/telemetry.jsonl')
$ErrorActionPreference = 'Stop'
while (!(Test-Path '.local/ollama-v0.40.18/stop-monitor')) {
    $processes = @(Get-Process ollama,llama-server -ErrorAction SilentlyContinue | ForEach-Object {
        @{ pid = $_.Id; cpu_seconds = $_.CPU; working_set = $_.WorkingSet64; private_bytes = $_.PrivateMemorySize64 }
    })
    $memory = Get-CimInstance Win32_OperatingSystem
    $gpu = & nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,utilization.memory --format=csv,noheader,nounits
    @{ time = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); processes = $processes;
       free_ram_kib = $memory.FreePhysicalMemory; gpu = $gpu } |
        ConvertTo-Json -Compress -Depth 5 | Add-Content -Encoding utf8 $OutputPath
    Start-Sleep -Seconds 1
}
