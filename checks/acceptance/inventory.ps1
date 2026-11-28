$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$directory = Join-Path (Get-Location) 'checks/acceptance'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$os = Get-CimInstance Win32_OperatingSystem
$gpu = nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu --format=csv,noheader
if ($LASTEXITCODE) { throw 'NVIDIA inventory failed' }
$data = @{
    observed_at = [DateTimeOffset]::UtcNow.ToString('o')
    source_commit = (git rev-parse HEAD)
    os = @{caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; ram_kib=$os.TotalVisibleMemorySize; free_ram_kib=$os.FreePhysicalMemory}
    cpu = @(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors)
    disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID,Size,FreeSpace)
    nvidia = $gpu
    model_environment_user = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS','User')
    models_path = 'E:\Ollama\models'
    system_model_blob_bytes = [long](Get-ChildItem -LiteralPath (Join-Path $env:USERPROFILE '.ollama/models/blobs') -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    ollama_version = (Invoke-RestMethod http://127.0.0.1:11434/api/version)
    loaded_models = (Invoke-RestMethod http://127.0.0.1:11434/api/ps)
    listener = @(Get-NetTCPConnection -LocalPort 11434 -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess)
    docker = (docker version --format '{{.Server.Version}}')
    compose = (docker compose version --short)
    wsl = (wsl.exe --version | Out-String)
}
[IO.File]::WriteAllText((Join-Path $directory 'inventory.json'), ($data | ConvertTo-Json -Depth 12), $utf8)
Write-Output 'Saved actual local inventory; this is not second-machine evidence.'
