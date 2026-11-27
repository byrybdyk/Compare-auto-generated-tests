param()
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$stage = Join-Path $repo '.scratch/strict-wsl'
New-Item -ItemType Directory -Force $stage | Out-Null

docker build -q -t compare-v01-admission $PSScriptRoot
if ($LASTEXITCODE -ne 0) { throw 'Could not build the pinned Codex image' }
$container = docker create --network none compare-v01-admission
if ($LASTEXITCODE -ne 0) { throw 'Could not create the offline staging container' }
try {
    docker cp "${container}:/usr/local/bin/node" (Join-Path $stage 'node')
    if ($LASTEXITCODE -ne 0) { throw 'Could not stage Node' }
    $codex = '/usr/local/lib/node_modules/@openai/codex/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex'
    docker cp "${container}:$codex" (Join-Path $stage 'codex')
    if ($LASTEXITCODE -ne 0) { throw 'Could not stage Codex' }
    Copy-Item (Join-Path $PSScriptRoot 'check.mjs') $stage
}
finally {
    docker rm $container | Out-Null
}
Write-Output "Staged pinned binaries and admission checker at $stage"
