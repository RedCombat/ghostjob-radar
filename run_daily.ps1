<#
.SYNOPSIS
    Runs the live ghostjob-radar pipeline, writes timestamped logs to data/logs/,
    optionally copies updated dashboard data into redcombat.github.io/job-radar/
    and commits/pushes changes, and optionally opens dashboard/index.html.

.USAGE
    .\run_daily.ps1                  # Run live ingestion, sync to site repo & push (Task Scheduler friendly)
    .\run_daily.ps1 -NoSync          # Run live ingestion only (skip copying/pushing to site repo)
    .\run_daily.ps1 -OpenDashboard   # Run live ingestion and open the updated dashboard
    .\run_daily.ps1 -AllLocations    # Disable location filter toggles for this run
#>
[CmdletBinding()]
param(
    [switch]$OpenDashboard,
    [switch]$AllLocations,
    [switch]$NoSync,
    [string]$SiteRepoPath = ""
)

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -Path $RepoRoot

if (-not $SiteRepoPath) {
    $SiteRepoPath = Join-Path (Split-Path -Parent $RepoRoot) "redcombat.github.io"
}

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
$PrevErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $PythonExe @PythonArgs 2>&1 |
        ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) {
                $_.Exception.Message
            } else {
                $_
            }
        } |
        Tee-Object -FilePath $LogFile -Append
    $ExitCode = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $PrevErrorAction
}

if ($ExitCode -eq 0 -and -not $NoSync) {
    $SiteTarget = Join-Path $SiteRepoPath "ghostjob-radar"
    $RelFolder = "ghostjob-radar"
    if (-not (Test-Path $SiteTarget)) {
        $AltTarget = Join-Path $SiteRepoPath "job-radar"
        if (Test-Path $AltTarget) {
            $SiteTarget = $AltTarget
            $RelFolder = "job-radar"
        }
    }
    if (Test-Path $SiteTarget) {
        $SyncStamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        Add-Content -Path $LogFile -Value "[$SyncStamp] Syncing dashboard data to $SiteTarget..."
        $DataFiles = @("data.json", "data.js", "us_cities.json", "us_cities.js")
        foreach ($FileName in $DataFiles) {
            $Src = Join-Path $RepoRoot "dashboard\$FileName"
            if (Test-Path $Src) {
                Copy-Item -Path $Src -Destination (Join-Path $SiteTarget $FileName) -Force
            }
        }

        Push-Location -Path $SiteRepoPath
        try {
            & git add "$RelFolder/data.json" "$RelFolder/data.js" 2>&1 | Tee-Object -FilePath $LogFile -Append
            if (Test-Path (Join-Path $SiteTarget "us_cities.json")) {
                & git add "$RelFolder/us_cities.json" 2>&1 | Out-Null
            }
            if (Test-Path (Join-Path $SiteTarget "us_cities.js")) {
                & git add "$RelFolder/us_cities.js" 2>&1 | Out-Null
            }
            & git diff --cached --quiet
            if ($LASTEXITCODE -ne 0) {
                $CommitMsg = "chore($RelFolder): automated refresh $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
                & git commit -m $CommitMsg 2>&1 | Tee-Object -FilePath $LogFile -Append
                & git push 2>&1 | Tee-Object -FilePath $LogFile -Append
                if ($LASTEXITCODE -ne 0) {
                    Add-Content -Path $LogFile -Value "[$SyncStamp] WARNING: git push to site repo failed (exit $LASTEXITCODE)."
                } else {
                    Add-Content -Path $LogFile -Value "[$SyncStamp] Site repo updated and pushed."
                }
            } else {
                Add-Content -Path $LogFile -Value "[$SyncStamp] No data changes to push to site repo."
            }
        } finally {
            Pop-Location
        }
    } else {
        Add-Content -Path $LogFile -Value "[$Timestamp] NOTE: Site repo target not found at $SiteTarget; skipping sync."
    }
}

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
