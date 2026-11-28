# Run from repository root. Official portable build, never bind to LAN.
$ErrorActionPreference = 'Stop'
$env:OLLAMA_MODELS = 'E:\Ollama\models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NO_CLOUD = '1'
if (!(Test-Path $env:OLLAMA_MODELS)) {
    New-Item -ItemType Directory -Path $env:OLLAMA_MODELS | Out-Null
}
$serverLog = Join-Path (Get-Location) '.local/ollama-v0.40.18/server.err.log'
$server = Start-Process -FilePath './.local/ollama-v0.40.18/bin/ollama.exe' -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardError $serverLog -RedirectStandardOutput './.local/ollama-v0.40.18/server.out.log'
try {
    & "$PSScriptRoot/observe.ps1" -ServerProcessId $server.Id -ServerLog $serverLog
} finally {
    if (!$server.HasExited) { Stop-Process -Id $server.Id }
}
