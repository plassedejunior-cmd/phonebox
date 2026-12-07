# personal build: runs layout_sync.py every minute on this Windows PC (Task Scheduler), hidden, at the user's logon.
# Run in PowerShell from the repository root:  powershell -ExecutionPolicy Bypass -File personal\layout-sync\install-windows.ps1
# Remove: Unregister-ScheduledTask -TaskName PhoneBoxLayoutSync -Confirm:$false
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'layout_sync.py'
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { throw 'pythonw.exe not found: install Python 3 (python.org) with "Add to PATH"' }
if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { throw 'git not found' }
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-I `"$script`" sync"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)).Repetition
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName PhoneBoxLayoutSync -Action $action -Trigger $trigger -Settings $settings `
    -Description 'personal build: keeps the PhoneBox layout the same on every computer' -Force | Out-Null
Start-ScheduledTask -TaskName PhoneBoxLayoutSync
Write-Host 'Pronto: o layout sincroniza a cada minuto. Registro: %USERPROFILE%\.phonebox-layout-sync\sync.log'
