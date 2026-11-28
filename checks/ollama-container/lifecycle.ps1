$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$manifest = 'E:/Ollama/models/manifests/registry.ollama.ai/library/qwen2.5-coder/3b'
$digest = 'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225'
$beforeHash = (Get-FileHash $manifest -Algorithm SHA256).Hash.ToLower()
$upstream = Get-Content $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
if (@($upstream.layers | Where-Object digest -eq "sha256:$digest").Count -ne 1) { throw 'Pinned upstream model manifest missing' }
$upstreamHash = (Get-FileHash "E:/Ollama/models/blobs/sha256-$digest" -Algorithm SHA256).Hash.ToLower()
if ($upstreamHash -ne $digest) { throw 'Pinned upstream manifest blob differs' }
$before = docker compose ps -q ollama
$stopStarted = [DateTimeOffset]::UtcNow
docker compose stop -t 30 ollama
if ($LASTEXITCODE) { throw 'Service stop failed' }
$stopSeconds = ([DateTimeOffset]::UtcNow-$stopStarted).TotalSeconds
$stopped = docker inspect $before | ConvertFrom-Json
if ($stopped.State.Running) { throw 'Service still running' }
node ui/ollama-unavailable-test.mjs
if ($LASTEXITCODE) { throw 'Unavailable diagnostics / independent Mock failed' }
Copy-Item checks/ollama/results/ui-unavailable.json checks/ollama-container/unavailable.json
docker compose start ollama
if ($LASTEXITCODE) { throw 'Service start failed' }
function Wait-Ollama {
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        try { $ready = Invoke-RestMethod http://127.0.0.1:8000/api/providers/ollama -TimeoutSec 3; if ($ready.ready) { return $ready } } catch { }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'Container provider not ready'
}
$started = Wait-Ollama
docker compose up -d --force-recreate ollama
if ($LASTEXITCODE) { throw 'Recreation failed' }
$recreated = Wait-Ollama
$after = docker compose ps -q ollama
if ($before -eq $after) { throw 'Container was not recreated' }
$afterHash = (Get-FileHash $manifest -Algorithm SHA256).Hash.ToLower()
if ($beforeHash -ne $afterHash -or $recreated.digest -ne $digest) { throw 'Model changed after recreation' }
$inspect = (docker inspect $after | ConvertFrom-Json)[0]
if ($inspect.HostConfig.Privileged -or !$inspect.HostConfig.ReadonlyRootfs -or $inspect.HostConfig.PortBindings.PSObject.Properties.Count) { throw 'Service isolation or port binding changed' }
$gpu = docker compose exec -T ollama nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
if ($LASTEXITCODE) { throw 'GPU unavailable after recreation' }
$proof = @{before=$before; after=$after; local_manifest_before=$beforeHash; local_manifest_after=$afterHash; upstream_manifest_sha256=$upstreamHash;
    stop_seconds=$stopSeconds; stopped_exit_code=$stopped.State.ExitCode; restart_ready=$started; recreate_ready=$recreated;
    gpu=$gpu; user=$inspect.Config.User; image=$inspect.Config.Image; privileged=$inspect.HostConfig.Privileged;
    read_only=$inspect.HostConfig.ReadonlyRootfs; ports=$inspect.NetworkSettings.Ports; port_bindings=$inspect.HostConfig.PortBindings;
    capabilities_dropped=$inspect.HostConfig.CapDrop; device_requests=$inspect.HostConfig.DeviceRequests; mounts=$inspect.Mounts}
[IO.File]::WriteAllText((Join-Path (Get-Location) 'checks/ollama-container/lifecycle.json'), ($proof | ConvertTo-Json -Depth 12), $utf8)
Write-Output 'Graceful stop/start/recreation, unchanged E: model, private API and GPU passed.'
