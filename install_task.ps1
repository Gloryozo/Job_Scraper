$ErrorActionPreference = "Stop"

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    throw "Python was not found on PATH. Install Python 3.10+ and try again."
}

$projectRoot = $PSScriptRoot
$action = New-ScheduledTaskAction `
    -Execute $python.Source `
    -Argument "-m job_agent --config `"$projectRoot\config.json`"" `
    -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At "8:00AM"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable

Register-ScheduledTask `
    -TaskName "DailyJobScraper" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Fetches and saves new job matches each day." `
    -Force | Out-Null

Write-Output "DailyJobScraper is scheduled for 8:00 AM local time."
