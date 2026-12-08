# personal build: keeps exitlag_bridge.py running on this Windows PC (Task Scheduler), hidden, from the user's logon.
# Run in PowerShell from the repository root:  powershell -ExecutionPolicy Bypass -File personal\exitlag\install-windows.ps1
# Remove: Unregister-ScheduledTask -TaskName PhoneBoxExitLag -Confirm:$false
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'exitlag_bridge.py'
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { throw 'pythonw.exe not found: install Python 3 (python.org, 64-bit) with "Add to PATH"' }
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-I `"$script`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# no time limit (it runs all day); started again a minute after a crash; a second start leaves by itself
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName PhoneBoxExitLag -Action $action -Trigger $trigger -Settings $settings `
    -Description 'personal build: ExitLag data for the PhoneBox panel' -Force | Out-Null
Start-ScheduledTask -TaskName PhoneBoxExitLag
Write-Host 'Pronto: o coletor do ExitLag roda escondido e volta sozinho a cada logon.'
