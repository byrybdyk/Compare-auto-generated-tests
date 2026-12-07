param([switch]$InitializeCudaCache)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $repo
try {
    $runningWeb = docker compose ps --status running -q web
    if ($LASTEXITCODE) { throw 'Cannot inspect Compose services' }
    if ($runningWeb) {
        # Leave the running Web container and its optional Codex secret intact.
        docker compose up -d --wait runner
    } else {
        docker compose up -d --build --wait web runner
    }
    if ($LASTEXITCODE) { throw 'Web and Runner startup failed' }

    function Read-OllamaList {
        $ErrorActionPreference = 'Continue'
        $output = docker compose exec -T ollama ollama list 2>&1
        return @{exit=$LASTEXITCODE; text=($output | Out-String)}
    }
    $resolved = docker compose config --format json
    if ($LASTEXITCODE) { throw 'Compose storage configuration could not be resolved' }
    $mounts = ($resolved | ConvertFrom-Json).services.ollama.volumes
    foreach ($mount in $mounts | Where-Object { $_.type -eq 'bind' -and $_.target -in '/models','/cuda-cache' }) {
        New-Item -ItemType Directory -Force -Path $mount.source | Out-Null
    }
    docker compose up -d ollama
    if ($LASTEXITCODE) { throw 'Ollama container did not start' }
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $listing = Read-OllamaList
        if (!$listing.exit) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($listing.exit) { throw 'Ollama API not ready; inspect docker compose logs ollama' }
    if ($listing.text -notmatch '(?m)^qwen2\.5-coder:3b\s') {
        docker compose exec -T ollama ollama pull qwen2.5-coder:3b
        if ($LASTEXITCODE) { throw 'Model provisioning failed; no fallback' }
    }
    docker compose up -d --wait ollama
    if ($LASTEXITCODE) { throw 'Ollama healthcheck failed; Web and Runner remain running' }
    $ready = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    do {
        try { $ready = Invoke-RestMethod http://127.0.0.1:8000/api/providers/ollama -TimeoutSec 20; break }
        catch { Start-Sleep -Milliseconds 100 }
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($null -eq $ready) { throw 'Worker HTTP readiness did not recover' }
    if (!$ready.ready) { throw "Pinned model admission failed: $($ready.reason)" }
    if ($InitializeCudaCache) {
        $history = Invoke-RestMethod http://127.0.0.1:8000/api/sessions -TimeoutSec 10
        if (@($history.sessions | Where-Object {
            if ($null -ne $_.terminal) { $_.terminal -lt $_.planned } else { $_.completed -lt $_.planned }
        }).Count) {
            throw 'Complete or explicitly cancel unfinished sessions before infrastructure CUDA setup.'
        }
        docker compose cp checks/ollama-container/warmup.py web:/tmp/ollama-cuda-setup.py
        if ($LASTEXITCODE) { throw 'Cannot stage CUDA setup' }
        docker compose exec -T -e PYTHONPATH=/src web python /tmp/ollama-cuda-setup.py
        if ($LASTEXITCODE) { throw 'CUDA setup failed; inspect logs. Experimental budget is unchanged.' }
    }
    Write-Output 'Pinned Docker Ollama ready; Windows Ollama is not required.'
} finally { Pop-Location }
