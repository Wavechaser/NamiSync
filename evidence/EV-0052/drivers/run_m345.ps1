param([string]$Only = 'all')
$ErrorActionPreference = 'Continue'
$py = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
Set-Location $PSScriptRoot
$running = (Resolve-Path '..\fixtures\rows-10k\source').Path
# name, src, tasks, state, ceiling, extra
$runs = @(
  # M5: eager adoption burst against the unchanged 64 ceiling (M1 holds the N+16 controls).
  @('m5-planned-n128-c64', 'n256', 128, 'planned', 64, @('--m5')),
  @('m5-planned-n256-c64', 'n256', 256, 'planned', 64, @('--m5')),
  # M4: live sessions held by gated same-volume scans.
  @('m4-live-l48-c64', 'head', 48, 'live', 0, @()),
  @('m4-live-l64-c64', 'n256', 64, 'live', 64, @()),
  @('m4-live-l80-c64', 'n256', 80, 'live', 64, @()),
  @('m4-live-l80-c96', 'n256', 80, 'live', 96, @()),
  @('m4-live-l256-c272', 'n256', 256, 'live', 272, @()),
  # M3: rail cost with one running execution (10k files, verify on).
  @('m3-n1', 'head', 0, 'planned', 0, @('--running-source', $running, '--m3')),
  @('m3-n48', 'head', 47, 'planned', 0, @('--running-source', $running, '--m3')),
  @('m3-n128', 'n256', 127, 'planned', 144, @('--running-source', $running, '--m3')),
  @('m3-n256', 'n256', 255, 'planned', 272, @('--running-source', $running, '--m3'))
)
foreach ($r in $runs) {
  if ($Only -ne 'all' -and $r[0] -notlike "$Only*") { continue }
  $others = Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -notmatch 'a9-capacity|_headed_host_child.py --data-dir C:\\Users' } | ForEach-Object { $_.CommandLine.Substring(0, [Math]::Min(100, $_.CommandLine.Length)) }
  "{0} START {1} others={2}" -f (Get-Date -Format o), $r[0], ($others -join ' | ')
  $extra = $r[5]
  & $py capacity.py --name $r[0] --src $r[1] --tasks $r[2] --state $r[3] --ceiling $r[4] --window 30 @extra 2>&1 | Select-Object -Last 1
}
"{0} DONE" -f (Get-Date -Format o)
