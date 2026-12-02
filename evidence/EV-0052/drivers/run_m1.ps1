$ErrorActionPreference = 'Continue'
$py = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
Set-Location $PSScriptRoot
$runs = if ($env:A9_REPEATS) { @(
  @('m1-planned-n1-r2', 'head', 1, 'planned', 0),
  @('m1-planned-n48-r2', 'head', 48, 'planned', 0), @('m1-planned-n256-r2', 'n256', 256, 'planned', 272),
  @('m1-executed-n256-r2', 'n256', 256, 'executed', 272),
  @('m1-planned-n48-r3', 'head', 48, 'planned', 0), @('m1-planned-n256-r3', 'n256', 256, 'planned', 272),
  @('m1-executed-n256-r3', 'n256', 256, 'executed', 272)
) } else { @(
  @('m1-n0', 'head', 0, 'planned', 0),
  @('m1-planned-n1', 'head', 1, 'planned', 0),
  @('m1-planned-n48', 'head', 48, 'planned', 0),
  @('m1-planned-n128', 'n256', 128, 'planned', 144),
  @('m1-planned-n256', 'n256', 256, 'planned', 272),
  @('m1-executed-n1', 'head', 1, 'executed', 0),
  @('m1-executed-n48', 'head', 48, 'executed', 0),
  @('m1-executed-n128', 'n256', 128, 'executed', 144),
  @('m1-executed-n256', 'n256', 256, 'executed', 272)
) }
foreach ($r in $runs) {
  $others = Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -notmatch 'a9-capacity|_headed_host_child.py --data-dir C:\\Users' } | ForEach-Object { $_.CommandLine.Substring(0, [Math]::Min(100, $_.CommandLine.Length)) }
  "{0} START {1} others={2}" -f (Get-Date -Format o), $r[0], ($others -join ' | ')
  & $py capacity.py --name $r[0] --src $r[1] --tasks $r[2] --state $r[3] --ceiling $r[4] --window 30 2>&1 | Select-Object -Last 1
}
"{0} DONE" -f (Get-Date -Format o)
