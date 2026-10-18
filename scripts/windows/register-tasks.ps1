$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$User = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$PowerShell = Join-Path $PSHOME 'powershell.exe'
if (!(Test-Path $PowerShell)) { $PowerShell = Join-Path $PSHOME 'pwsh.exe' }
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
$Start = New-ScheduledTaskAction -Execute $PowerShell -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Root/scripts/windows/start.ps1`"" -WorkingDirectory $Root
$Backup = New-ScheduledTaskAction -Execute $PowerShell -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Root/scripts/windows/backup.ps1`"" -WorkingDirectory $Root
Register-ScheduledTask -TaskName 'MakroOrtodonti-Start' -Action $Start -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $User) -Principal $Principal -Settings $Settings -Force
Register-ScheduledTask -TaskName 'MakroOrtodonti-Backup' -Action $Backup -Trigger (New-ScheduledTaskTrigger -Daily -At '02:00') -Principal $Principal -Settings $Settings -Force
Write-Host 'Görevler kaydedildi. Gece yedeği için kullanıcı oturumu açık olmalı; kaçırılan görev açılışta çalışır.'
