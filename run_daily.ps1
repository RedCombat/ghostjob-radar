<#
.SYNOPSIS
    Runs the live ghostjob-radar pipeline daily, writes timestamped logs to data/logs/,
    and optionally opens dashboard/index.html.

.USAGE
    .\run_daily.ps1                  # Run live ingestion & log output (Task Scheduler friendly)
    .\run_daily.ps1 -OpenDashboard   # Run live ingestion and open the updated dashboard
    .\run_daily.ps1 -AllLocations    # Disable location filter toggles for this run
#>
[CmdletBinding()]
param(
    [switch]$OpenDashboard,
    [switch]$AllLocations
)

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -Path $RepoRoot

$LogDir = Join-Path $RepoRoot "data\logs"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

$DateStamp = Get-Date -Format "yyyy-MM-dd"
$Timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
$LogFile = Join-Path $LogDir "radar-$DateStamp.log"

$PythonArgs = @("-m", "pipeline.run")
if ($AllLocations) {
    $PythonArgs += "--all-locations"
}

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Add-Content -Path $LogFile -Value "[$Timestamp] Starting ghostjob-radar live run..."
& $PythonExe @PythonArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
$ExitCode = $LASTEXITCODE

$EndStamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
if ($ExitCode -eq 0) {
    Add-Content -Path $LogFile -Value "[$EndStamp] Completed successfully (exit code 0)."
    Write-Host "`nLog saved to: $LogFile" -ForegroundColor Green
    if ($OpenDashboard) {
        $DashboardPath = Join-Path $RepoRoot "dashboard\index.html"
        Start-Process $DashboardPath
    }
} else {
    Add-Content -Path $LogFile -Value "[$EndStamp] FAILED with exit code $ExitCode."
    Write-Host "`nRun failed (exit code $ExitCode). Check log: $LogFile" -ForegroundColor Red
}

exit $ExitCode
