param([string] $Distribution = 'Ubuntu', [switch] $Browser,
      [string] $DefaultSubnet, [string] $GenerationSubnet)
$ErrorActionPreference = 'Stop'
if ([bool]$DefaultSubnet -ne [bool]$GenerationSubnet) { throw 'Specify both test subnets together' }
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$project = 'benchmark-provider-check-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
$scratch = Join-Path $repo ".scratch/$project"
$override = Join-Path $scratch 'compose.yaml'
$emptyOverride = Join-Path $scratch 'empty-models.yaml'
$originalConfig = [Environment]::GetEnvironmentVariable('BENCHMARK_CODEX_GATEWAY_CONFIG_JSON')
$originalUrl = [Environment]::GetEnvironmentVariable('BENCHMARK_URL')
$originalLiveReady = [Environment]::GetEnvironmentVariable('BENCHMARK_VERIFY_LIVE_READY')
New-Item -ItemType Directory -Path "$scratch/cuda-cache", "$scratch/empty-models" -Force | Out-Null
Push-Location $repo
try {
    $linuxRepo = (wsl.exe -d $Distribution -- wslpath -u ($repo.Replace('\', '/'))).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'WSL cannot resolve the test path' }
    # Generate a test-only trust root independently of live gateway state.
    $linuxScratch = "$linuxRepo/.scratch/$project"
    wsl.exe -d $Distribution -- openssl genrsa -out "$linuxScratch/key.pem" 2048
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create the test TLS key' }
    wsl.exe -d $Distribution -- openssl req -x509 -new -key "$linuxScratch/key.pem" -days 1 -subj /CN=gateway -addext subjectAltName=DNS:gateway -out "$linuxScratch/ca.pem"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create the test TLS certificate' }

    $ports = if ($Browser) { 'ports: !override ["127.0.0.1::8000"]' } else { 'ports: !reset []' }
    $networks = if ($DefaultSubnet) {
        foreach ($subnet in $DefaultSubnet, $GenerationSubnet) {
            if ($subnet -notmatch '^[0-9.]+/[0-9]+$') { throw 'Expected an IPv4 CIDR subnet' }
        }
        @"
networks:
  default:
    ipam:
      config: [{subnet: $DefaultSubnet}]
  generation:
    ipam:
      config: [{subnet: $GenerationSubnet}]
"@
    }
    @"
services:
  web:
    $ports
  ollama:
    volumes:
      - type: bind
        source: `${BENCHMARK_OLLAMA_MODELS_DIR:-./.local/ollama/models}
        target: /models
        read_only: true
        bind:
          create_host_path: false
      - ./.scratch/$project/cuda-cache:/cuda-cache
  gateway:
    image: ${project}-web
    command: [python, /fixture/gateway.py]
    read_only: true
    networks:
      default:
        aliases: [wrong-gateway-name]
    volumes:
      - ./tests/provider_gateway_fixture.py:/fixture/gateway.py:ro
      - ./.scratch/${project}:/fixture/tls:ro
$networks
"@ | Set-Content -Encoding ascii -LiteralPath $override
    @"
services:
  ollama:
    volumes:
      - ./.scratch/$project/empty-models:/models
"@ | Set-Content -Encoding ascii -LiteralPath $emptyOverride

    $plain = @('compose','-p',$project,'-f','compose.yaml','-f',$override)
    $protected = $plain + @('-f','compose.codex.yaml')
    $providerTest = Get-Content -Raw tests/integration_provider_availability.py
    function Check-Readiness($compose, $expected) {
        $providerTest | docker @compose exec -T web python -B - @expected
        if ($LASTEXITCODE -ne 0) { throw "Readiness matrix failed: $expected" }
    }

    docker @plain up -d --build --wait web runner
    if ($LASTEXITCODE -ne 0) { throw 'Mock-only startup failed' }
    $providerTest | docker @plain exec -T web python -B -
    if ($LASTEXITCODE -ne 0) { throw 'Mock-only API regression failed' }
    if ($Browser) {
        $address = (docker @plain port web 8000).Trim()
        if ($LASTEXITCODE -ne 0 -or $address -notmatch '^127\.0\.0\.1:[0-9]+$') {
            throw 'Cannot discover the isolated browser test port'
        }
        $env:BENCHMARK_URL = "http://$address"
        $env:BENCHMARK_VERIFY_LIVE_READY = '0'
        node ui/codex-test.mjs
        if ($LASTEXITCODE -ne 0) { throw 'Provider UI regression failed' }
    }

    docker @plain up -d --wait --pull never ollama
    if ($LASTEXITCODE -ne 0) { throw 'Ollama requires a local image, pinned model and GPU' }
    Check-Readiness $plain @('ollama=ready', 'codex=SERVICE_UNAVAILABLE')
    docker @plain stop ollama
    if ($LASTEXITCODE -ne 0) { throw 'Test Ollama did not stop' }

    $gatewayConfig = @{
        certificate = [IO.File]::ReadAllText("$scratch/ca.pem")
        token = 'isolated-provider-fixture-token-2026'
        url = 'https://gateway:8443'
    }
    $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON = $gatewayConfig | ConvertTo-Json -Compress
    docker @protected up -d --wait --pull never web runner gateway
    if ($LASTEXITCODE -ne 0) { throw 'Codex-only fixture startup failed' }
    Check-Readiness $protected @('codex=ready', 'ollama=SERVICE_UNAVAILABLE')

    docker @protected start ollama
    if ($LASTEXITCODE -ne 0) { throw 'Test Ollama did not restart' }
    Check-Readiness $protected @('codex=ready', 'ollama=ready')

    New-Item -ItemType File -Path "$scratch/auth-required" | Out-Null
    Check-Readiness $protected @('codex=AUTH_REQUIRED', 'ollama=ready')
    Remove-Item -LiteralPath "$scratch/auth-required"

    $gatewayConfig.url = 'https://wrong-gateway-name:8443'
    $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON = $gatewayConfig | ConvertTo-Json -Compress
    docker @protected up -d --wait --force-recreate --no-deps --pull never web
    if ($LASTEXITCODE -ne 0) { throw 'Web recreation for TLS hostname test failed' }
    Check-Readiness $protected @('codex=SERVICE_UNAVAILABLE', 'ollama=ready')
    $gatewayConfig.url = 'https://gateway:8443'
    $env:BENCHMARK_CODEX_GATEWAY_CONFIG_JSON = $gatewayConfig | ConvertTo-Json -Compress
    docker @protected up -d --wait --force-recreate --no-deps --pull never web
    if ($LASTEXITCODE -ne 0) { throw 'Web recreation for Gateway shutdown test failed' }
    Check-Readiness $protected @('codex=ready', 'ollama=ready')

    docker @protected stop gateway
    if ($LASTEXITCODE -ne 0) { throw 'Test Gateway did not stop' }
    Check-Readiness $protected @('codex=SERVICE_UNAVAILABLE', 'ollama=ready')

    docker @protected start gateway
    if ($LASTEXITCODE -ne 0) { throw 'Test Gateway did not restart' }
    $missing = $protected + @('-f', $emptyOverride)
    docker @missing up -d --pull never ollama
    if ($LASTEXITCODE -ne 0) { throw 'Ollama startup with empty model directory failed' }
    try {
        Check-Readiness $missing @('codex=ready', 'ollama=MODEL_MISSING')
    } catch {
        docker @missing logs --no-color --tail 20 ollama
        throw
    }
} finally {
    try {
        if ($plain) { docker @plain down --volumes --rmi local }
    } finally {
        [Environment]::SetEnvironmentVariable('BENCHMARK_CODEX_GATEWAY_CONFIG_JSON', $originalConfig)
        [Environment]::SetEnvironmentVariable('BENCHMARK_URL', $originalUrl)
        [Environment]::SetEnvironmentVariable('BENCHMARK_VERIFY_LIVE_READY', $originalLiveReady)
        foreach ($name in 'key.pem', 'ca.pem', 'compose.yaml', 'empty-models.yaml', 'auth-required') {
            $path = Join-Path $scratch $name
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
        }
        Pop-Location
    }
}
