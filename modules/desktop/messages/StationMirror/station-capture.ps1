param([int]$Count=-1)
$ErrorActionPreference='Stop'
Add-Type -Path (Join-Path $PSScriptRoot 'station-capture.cs') -ReferencedAssemblies System.Drawing
$p=@(Get-Process | Where-Object {$_.MainWindowTitle -eq 'Station | Turtle Hares' -and $_.ProcessName -eq 'chrome'})
if($p.Count -ne 1){exit 2}
$c=Get-CimInstance Win32_Process -Filter ('ProcessId='+$p[0].Id)
if($c.CommandLine -notmatch '(?:^|\s)--app="?http://127\.0\.0\.1:18773/"?(?:\s|$)' -or $c.CommandLine -notmatch '--user-data-dir=(?:"[^"]*station[^"]*"|[^ ]*station[^ ]*)'){exit 3}
[StationCapture]::Run($p[0].MainWindowHandle,$p[0].Id,$Count)
