param()
$ErrorActionPreference = 'Stop'

foreach ($variant in 'buggy', 'fixed') {
    $tag = "compare-v01-pilot:$variant"
    docker build --target "regression-$variant" -t $tag $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { throw "Build failed for $variant" }
    $runArgs = @('--rm', '--network', 'none', '--read-only', '--cap-drop', 'ALL',
        '--security-opt', 'no-new-privileges', '--pids-limit', '32', '--memory', '256m')
    @"
import inspect
import json
from youtube_dl.utils import match_str

assert list(inspect.signature(match_str).parameters) == ["filter_str", "dct"]
args = json.loads(json.dumps(["score >= 4", {"score": 5}]))
assert match_str(*args) is True
"@ | docker run -i @runArgs $tag python -
    if ($LASTEXITCODE -ne 0) { throw "Public interface check failed for $variant" }
    if ($variant -eq 'buggy') {
        $extractor = "type=bind,source=$PSScriptRoot/extract_context.py,target=/extract.py,readonly"
        $context = docker run @runArgs --mount $extractor $tag python /extract.py youtube_dl/utils.py
        if ($LASTEXITCODE -ne 0) { throw 'Unable to extract the Buggy context' }
        $expected = [IO.File]::ReadAllText("$PSScriptRoot/buggy-context.txt")
        if ((($context -join "`n") + "`n") -cne $expected) { throw 'Buggy context drift' }
        $expectedHash = '744b99b6fe06269f45279791fa5c3bf37e41ad3d334b36c6d361a131d53093f7'
        if ((Get-FileHash "$PSScriptRoot/buggy-context.txt").Hash -ine $expectedHash) {
            throw 'Buggy context checksum mismatch'
        }
    }
    # unittest writes both PASS and FAIL output to stderr.
    $output = & cmd.exe /d /c "docker run $($runArgs -join ' ') $tag 2>&1"
    $status = $LASTEXITCODE
    $output | Write-Output
    if (($output -join "`n") -notmatch 'Ran 1 test') { throw "Regression test did not run for $variant" }
    if ($variant -eq 'buggy') {
        if ($status -ne 1 -or ($output -join "`n") -notmatch 'FAIL: test_match_str' -or
            ($output -join "`n") -notmatch 'FAILED \(failures=1\)') { throw 'Expected one assertion failure on Buggy' }
    } elseif ($status -ne 0 -or $output -notcontains 'OK') {
        throw 'Expected Fixed to pass the same regression test'
    }
}
