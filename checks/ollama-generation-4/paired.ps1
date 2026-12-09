param(
    [Parameter(Mandatory = $true)][string]$Model,
    [Parameter(Mandatory = $true)][string]$Digest,
    [Parameter(Mandatory = $true)][string]$Key,
    [ValidateSet('intervals', 'reservations')][string]$Fixture = 'intervals',
    [ValidateSet('A', 'C')][string]$Method = 'A',
    [ValidateSet('Full', 'Short')][string]$Requirements = 'Full',
    [int]$Context = 4096,
    [int]$Predict = 3072
)

$ErrorActionPreference = 'Stop'
$env:PYTHONPATH = $PWD.Path
$root = '.scratch/ollama-g4/stage3'
foreach ($variant in 'universal', 'compact') {
    $cell = "$Key-$Fixture-$Method-$Requirements-$variant"
    $flags = @()
    if ($variant -eq 'compact') { $flags += '--compact' }
    py -3 -B checks/ollama-generation-4/generate.py $Fixture $Method $Requirements $Model $Digest `
        "$root/$cell" --fresh-warm --context $Context --predict $Predict @flags
    if ($LASTEXITCODE -ne 0) { throw "Generation failed for $cell" }
    $summary = Get-Content "$root/$cell/summary.json" -Raw | ConvertFrom-Json
    if ($summary.status -eq 'artifact_accepted') {
        docker exec ollama-g4-issue53 ollama stop $Model
        if ($LASTEXITCODE -ne 0) { throw "Model did not unload: $Model" }
        docker run --rm --network issue53-execution --tmpfs /data:rw `
            --mount "type=bind,source=$($PWD.Path),target=/work,readonly" `
            --mount "type=bind,source=$($PWD.Path)/.scratch/ollama-g4,target=/results" `
            -e PYTHONPATH=/work gen4-final-51-web python -B `
            /work/checks/ollama-generation-4/execute.py "/work/$root/$cell" "/results/stage3/$cell-execution"
        if ($LASTEXITCODE -ne 0) { throw "Isolated execution failed for $cell" }
    }
}
