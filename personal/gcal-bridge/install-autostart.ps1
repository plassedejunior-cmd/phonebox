# Starts the calendar bridge at every Windows sign-in, without a console window (pythonw), for this user only.
# Run after "python gcal_bridge.py login" works. Undo: .\install-autostart.ps1 -Remove
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$name = 'PhoneBox calendar bridge'

if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" | Where-Object { $_.CommandLine -like '*gcal_bridge.py*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    "Removed."
    return
}

$python = (Get-Command python -ErrorAction Stop).Source
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found next to $python" }
$script = Join-Path $PSScriptRoot 'gcal_bridge.py'

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-I `"$script`" serve"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# restart a few times if it stops (no network yet right after sign-in, for example); no time limit
$opts = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $opts -Force | Out-Null
Start-ScheduledTask -TaskName $name
"Installed and started. Address for PhoneBox:"
& $python -I $script url
