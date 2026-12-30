<#
    Collect DPI acceptance evidence after the user changed the real display
    scaling of Windows.

    The system scale has to be changed through the Windows settings and applied
    by signing out and back in, because a running session keeps the old value.
    After that, run this script: it records the real system DPI, the DPI the
    application window actually receives and re-runs the scaling and window
    size checks.

    Usage (after changing the scale and signing in again):
      powershell -ExecutionPolicy Bypass -File tools\acceptance\dpi_user_assisted_evidence.ps1
#>
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$outDir = Join-Path $repo "docs"
New-Item -ItemType Directory -Force $outDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmm"

$applied = (Get-ItemProperty "HKCU:\Control Panel\Desktop\WindowMetrics" -ErrorAction SilentlyContinue).AppliedDPI
$video = Get-CimInstance Win32_VideoController | Select-Object Name, CurrentHorizontalResolution, CurrentVerticalResolution
$state = [ordered]@{
    captured_at = (Get-Date).ToString("s")
    applied_dpi = $applied
    scale_percent = if ($applied) { [int]($applied / 96 * 100) } else { $null }
    display = $video
    note = "Real system display scaling. The isolated harness scaling simulation is kept separate."
}
$state | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outDir "G8.3_DPI_EVIDENCE-$stamp.json") -Encoding UTF8
Write-Host ("AppliedDPI={0} scale={1}%" -f $applied, $state.scale_percent)

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { Write-Host "python not found; evidence above only"; exit 0 }

Push-Location $repo
$env:PYTHONPATH = Join-Path $repo "src"
Write-Host "running the scaling and window size checks"
python tools\acceptance\l4_live_acceptance.py --output (Join-Path $outDir "G8.4_L4_LIVE_ACCEPTANCE_REPORT.json")
python tools\acceptance\gui_interaction_matrix.py --output (Join-Path $outDir "G8.3_GUI_SIZE_MATRIX.json")
Pop-Location
Write-Host "DPI evidence written to docs\"
