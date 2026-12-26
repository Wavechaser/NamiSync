param([Parameter(Mandatory=$true)][string]$Tag)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
git diff --name-only d438066b -- namisync | Get-FileHash | Select-Object Hash,Path | Export-Csv -Path "build/open-fixed/$Tag.csv"
.\.venv\Scripts\python.exe build/open_measure.py . $Tag controls full resume full resume full resume
.\.venv\Scripts\python.exe build/open_parity.py . | Tee-Object -FilePath "build/open-fixed/$Tag-parity.json"
.\.venv\Scripts\python.exe build/open_report.py $Tag
