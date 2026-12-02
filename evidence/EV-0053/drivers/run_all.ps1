# Serial M2-A9e remeasure: each fixture is written just before its batch.
$ErrorActionPreference = 'Stop'
$drivers = $PSScriptRoot
$python = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = $null
$batch = Join-Path $drivers 'batch.ps1'
$fixture = Join-Path $drivers 'fixture.py'

function Invoke-Checked([string]$what, [scriptblock]$block) {
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$what failed ($LASTEXITCODE)" }
}

foreach ($case in @(
        @{ Label = 'random-10k'; N = 10000; T = 3000; R = 5; Shape = 'random' },
        @{ Label = 'random-30k'; N = 30000; T = 9000; R = 5; Shape = 'random' },
        @{ Label = 'random-100k'; N = 100000; T = 30000; R = 3; Shape = 'random'; Attribute = $true },
        @{ Label = 'mirror-20k'; N = 20000; T = 20000; R = 5; Shape = 'mirror'; Dirs = 4000; Attribute = $true })) {
    $makeArgs = @($fixture, 'make', '--label', $case.Label, '--shape', $case.Shape, '--n', $case.N)
    if ($case.Dirs) { $makeArgs += @('--dirs', $case.Dirs) }
    Invoke-Checked "make $($case.Label)" { & $python @makeArgs }
    Invoke-Checked "batch $($case.Label)" { & pwsh -NoProfile -File $batch -Label $case.Label -SourceFiles $case.N -TargetFiles $case.T -Repeats $case.R }
    if ($case.Attribute) {
        Invoke-Checked "attribute $($case.Label)" { & pwsh -NoProfile -File $batch -Label $case.Label -SourceFiles $case.N -TargetFiles $case.T -Repeats 1 -Attribute }
    }
    Invoke-Checked "check $($case.Label)" { & $python $fixture check --label $case.Label }
}
Write-Output 'RUN_ALL_DONE'
