# M2-B2: run every prototype case sequentially and summarize feature switches and gutters.
$ErrorActionPreference = 'Stop'
$p = 'F:\GitHubRepositories\NamiSync\build\m2-b2'
$py = 'F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe'
$cases = @(
    @('run_baseline', 'baseline', $null),
    @('run_envopts', 'envopts', $null),
    @('run_envvar_enable', 'envvar', '--enable-features=OverlayScrollbar'),
    @('run_envvar_merge', 'envvar', '--disable-features=M2B2DummyFeature --enable-features=OverlayScrollbar'),
    @('run_envvar_conflict', 'envvar', '--enable-features=ElasticOverscroll,OverlayScrollbar'),
    @('run_envopts_env_disable', 'envopts+env', '--disable-features=OverlayScrollbar')
)
$summary = foreach ($c in $cases) {
    $dir = Join-Path $p $c[0]
    if ($c[2]) { & $py "$p\proto.py" $c[1] $dir $c[2] | Out-Null } else { & $py "$p\proto.py" $c[1] $dir | Out-Null }
    $r = Get-Content "$dir\result.json" -Raw | ConvertFrom-Json
    $browser = $r.processes | Where-Object { $_.ProcessId -eq $r.browser_pid }
    $renderer = $r.processes | Where-Object { $_.CommandLine -match '--type=renderer' } | Select-Object -First 1
    $m = $r.measure
    [pscustomobject]@{
        case = $c[0]; env = $c[2]; error = [bool]$r.error
        browser_features = (($browser.CommandLine -split ' ') | Where-Object { $_ -match 'features|allow-file' }) -join ' '
        renderer_features = (($renderer.CommandLine -split ' ') | Where-Object { $_ -match 'features' }) -join ' '
        docGutter = $m.docGutter; plain = $m.plain.vGutter; custom = $m.custom.vGutter
        gutterStable = $m.gutter.vGutter; gutterCustom = $m.gutterCustom.vGutter; thin = $m.thin.vGutter
        twoV = $m.two.vGutter; twoH = $m.two.hGutter; docWithCustomRule = $m.docGutterWithCustomRule
        fc_docGutter = $r.measure_emulated_forced_colors.docGutter; fc_plain = $r.measure_emulated_forced_colors.plain.vGutter
        fc_custom = $r.measure_emulated_forced_colors.custom.vGutter; fc_active = $r.measure_emulated_forced_colors.forcedColors
    }
}
$summary | ConvertTo-Json | Set-Content "$p\summary.json"
$summary | Format-List
$left = Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | Where-Object { $_.CommandLine -match 'webview-exe-name=python.exe' }
"leftover python-hosted msedgewebview2 processes: $(@($left).Count)"
