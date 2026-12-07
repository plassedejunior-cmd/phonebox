# personal build: runs layout_sync.py every minute on this Windows PC (Task Scheduler), hidden, at the user's logon.
# Run in PowerShell from the repository root:  powershell -ExecutionPolicy Bypass -File personal\layout-sync\install-windows.ps1
# Remove: Unregister-ScheduledTask -TaskName PhoneBoxLayoutSync -Confirm:$false
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'layout_sync.py'
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { throw 'pythonw.exe not found: install Python 3 (python.org) with "Add to PATH"' }
if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { throw 'git not found' }
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-I `"$script`" sync"
$every = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)).Repetition
# a logon trigger repeats only after the next logon, so a second trigger starts the minutes now, without logging off
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Repetition = $every
$now = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$trigger = @($logon, $now)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName PhoneBoxLayoutSync -Action $action -Trigger $trigger -Settings $settings `
    -Description 'personal build: keeps the PhoneBox layout the same on every computer' -Force | Out-Null
Start-ScheduledTask -TaskName PhoneBoxLayoutSync
Write-Host 'Pronto: o layout sincroniza a cada minuto. Registro: %USERPROFILE%\.phonebox-layout-sync\sync.log'
