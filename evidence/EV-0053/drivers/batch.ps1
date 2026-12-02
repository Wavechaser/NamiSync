param(
    [Parameter(Mandatory)] [string]$Label,
    [Parameter(Mandatory)] [int]$SourceFiles,
    [Parameter(Mandatory)] [int]$TargetFiles,
    [Parameter(Mandatory)] [int]$Repeats,
    [switch]$Attribute
)
# Interleaved base/candidate samples on one fixture, one fresh process each.
# Odd repeats run base first, even repeats candidate first.
$ErrorActionPreference = 'Stop'
$drivers = $PSScriptRoot
$work = Split-Path $drivers -Parent
$worktree = Split-Path (Split-Path $work -Parent) -Parent
$python = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
$repos = @{ base = Join-Path $work 'base-eaccee1e'; candidate = $worktree }
$env:LOCALAPPDATA = Join-Path $work 'appdata\local'
$env:APPDATA = Join-Path $work 'appdata\roaming'
$env:PYTHONDONTWRITEBYTECODE = $null
$suffix = if ($Attribute) { '-attribute' } else { '' }
$out = Join-Path $work "results\$Label$suffix.jsonl"
$log = Join-Path $work "results\$Label$suffix.contention.log"
$fixture = Join-Path $work "fixtures\$Label"

function Get-OtherPython {
    @(Get-CimInstance Win32_Process -Filter "Name LIKE 'python%' OR Name LIKE 'pytest%'" |
        ForEach-Object { "$($_.ProcessId):$($_.Name)" })
}

for ($r = 1; $r -le $Repeats; $r++) {
    $order = if ($r % 2) { 'base', 'candidate' } else { 'candidate', 'base' }
    foreach ($side in $order) {
        $env:PYTHONPATH = $repos[$side]
        $before = Get-OtherPython
        $started = Get-Date -Format o
        $argsList = @((Join-Path $drivers 'sample.py'), '--repo', $repos[$side], '--fixture', $fixture,
            '--side', $side, '--label', $Label, '--out', $out,
            '--source-files', $SourceFiles, '--target-files', $TargetFiles)
        if ($Attribute) { $argsList += '--attribute' }
        & $python @argsList
        if ($LASTEXITCODE -ne 0) { throw "sample failed: $Label $side r$r" }
        $after = Get-OtherPython
        Add-Content -Path $log -Value ("{0} r{1} {2} START others=[{3}] END others=[{4}]" -f $started, $r, $side, ($before -join ','), ($after -join ','))
    }
}
