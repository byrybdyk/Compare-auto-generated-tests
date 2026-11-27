param([string] $Distribution = 'Ubuntu', [switch] $CommandBoundaryOnly, [switch] $DataBoundaryOnly,
      [switch] $ReadinessOnly)
$ErrorActionPreference = 'Stop'

$cert = (wsl.exe -d $Distribution -- sh -c 'cat ~/.local/state/compare-v01-admission-gateway/ca.pem') -join "`n"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read the WSL admission public certificate' }
$token = (wsl.exe -d $Distribution -- sh -c 'cat ~/.local/state/compare-v01-admission-gateway/token').Trim()
if ($LASTEXITCODE -ne 0 -or $token.Length -lt 32) { throw 'Cannot read the WSL admission probe token' }

$probe = [Convert]::ToBase64String([IO.File]::ReadAllBytes((Join-Path $PSScriptRoot 'probe_wsl_gateway.py')))
$source = "exec(__import__('base64').b64decode('$probe'))"
@{certificate = $cert + "`n"; token = $token; url = 'https://host.docker.internal:18444';
  command_boundary_only = [bool]$CommandBoundaryOnly; data_boundary_only = [bool]$DataBoundaryOnly;
  readiness_only = [bool]$ReadinessOnly} |
    ConvertTo-Json -Compress | docker compose exec -T web python -B -c $source
exit $LASTEXITCODE
