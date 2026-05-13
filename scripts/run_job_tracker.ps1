param(
    [int]$DaysBack = 1,
    [switch]$DryRun
)

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$pythonCommand = if (Test-Path $venvPython) { $venvPython } else { "python" }

$args = @("-m", "job_tracker_agent", "run", "--days-back", $DaysBack)
if ($DryRun) {
    $args += "--dry-run"
}

& $pythonCommand @args
exit $LASTEXITCODE

