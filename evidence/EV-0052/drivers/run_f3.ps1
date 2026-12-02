param([string]$Only = 'all', [int]$QuietWaitSeconds = 900)
# A9 remeasure at the 128 bound on the frozen f3b05d38 copy (lazy review loading, ceiling 144).
$ErrorActionPreference = 'Continue'
$py = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
Set-Location $PSScriptRoot
$running = (Resolve-Path '..\fixtures\rows-10k\source').Path
# name, tasks, state, ceiling (0 = product 144), extra
$runs = @(
  @('f3-m5-planned-n1', 1, 'planned', 0, @('--m5', '--m5-rounds', '2')),
  @('f3-m5-planned-n128-r1', 128, 'planned', 0, @('--m5', '--m5-rounds', '1')),
  @('f3-m5-planned-n128-r2', 128, 'planned', 0, @('--m5', '--m5-rounds', '1')),
  @('f3-m5-planned-n126-planagain', 126, 'planned', 0, @('--m5', '--m5-rounds', '2')),
  @('f3-m4-live-l128-r1', 128, 'live', 0, @()),
  @('f3-m4-live-l128-r2', 128, 'live', 0, @()),
  @('f3-m1-planned-n128-r1', 128, 'planned', 0, @()),
  @('f3-m1-planned-n128-r2', 128, 'planned', 0, @()),
  @('f3-m1-executed-n128-r1', 128, 'executed', 0, @()),
  @('f3-m1-executed-n128-r2', 128, 'executed', 0, @()),
  # r3: r2's settled window overlapped an unrelated pytest run (2026-12-02 20:05:18).
  @('f3-m1-executed-n128-r3', 128, 'executed', 0, @()),
  @('f3-m3-n128', 127, 'planned', 0, @('--running-source', $running, '--m3')),
  @('f3-m5-planned-n128-c64', 128, 'planned', 64, @('--m5', '--m5-rounds', '0'))
)
function Get-Others {
  Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'pytest%'" |
    Where-Object { $_.CommandLine -notmatch 'a9-capacity' -and $_.ProcessId -ne $PID } |
    ForEach-Object { "{0}:{1}" -f $_.ProcessId, $_.CommandLine.Substring(0, [Math]::Min(90, $_.CommandLine.Length)) }
}
foreach ($r in $runs) {
  if ($Only -ne 'all' -and $r[0] -notlike "$Only*") { continue }
  $waited = 0
  while ((Get-Others) -and $waited -lt $QuietWaitSeconds) { Start-Sleep -Seconds 10; $waited += 10 }
  $others = Get-Others
  "{0} START {1} waited={2}s others={3}" -f (Get-Date -Format o), $r[0], $waited, ($others -join ' | ')
  $extra = $r[4]
  & $py capacity.py --name $r[0] --src f3b05d38 --tasks $r[1] --state $r[2] --ceiling $r[3] --window 30 @extra 2>&1 | Select-Object -Last 1
  $after = Get-Others
  "{0} END {1} others_at_end={2}" -f (Get-Date -Format o), $r[0], ($after -join ' | ')
}
"{0} DONE" -f (Get-Date -Format o)
