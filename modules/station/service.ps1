# Local Station lifecycle helper. Never accept a PID, port, path or command.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][ValidateSet('Verify','Restart','Start','StartIfAbsent')][string]$Action)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$dir=Join-Path $root 'work\station-experimental'
$scriptFile=Join-Path $dir 'preview-server.mjs'
$node=(Get-Command node.exe -CommandType Application | Select-Object -First 1).Source
if (!(Test-Path -LiteralPath $scriptFile -PathType Leaf)) { throw 'Missing Station server' }
foreach ($item in @($dir,$scriptFile)) {
  if ((Get-Item -LiteralPath $item).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected reparse point' }
}
function Get-StationPreviewProcess {
  $ports=@(Get-NetTCPConnection -State Listen | Where-Object LocalPort -eq 18773)
  if (!$ports.Count) { return $null }
  if ($ports.Count -ne 1 -or $ports[0].LocalAddress -ne '127.0.0.1') { throw 'Unexpected listener on Station port' }
  $ownerId=[int]$ports[0].OwningProcess
  $proc=Get-Process -Id $ownerId
  $null=$proc.Handle
  $info=Get-CimInstance Win32_Process -Filter "ProcessId=$ownerId"
  $commandPattern='^"?'+[regex]::Escape($node)+'"?\s+"?(?:'+[regex]::Escape($scriptFile)+'|preview-server\.mjs)"?\s*$'
  if ($proc.HasExited -or $info.ExecutablePath -ne $node -or $info.CommandLine -notmatch $commandPattern) { throw 'Unexpected Station process' }
  $reply=Invoke-RestMethod -Uri 'http://127.0.0.1:18773/api/reload-generation' -TimeoutSec 4 -MaximumRedirection 0
  if ($reply.generation -notmatch '^(0|[0-9a-f-]{36})$') { throw 'Unexpected Station response' }
  if ($proc.HasExited -or !(Get-NetTCPConnection -State Listen -LocalAddress '127.0.0.1' -LocalPort 18773 -OwningProcess $ownerId)) { throw 'Station listener changed' }
  return $proc
}
$running=Get-StationPreviewProcess
if ($Action -eq 'Verify') {
  if (!$running) {throw 'No Station preview listener'}
  Write-Output "Verified Station preview process $($running.Id)"
  return
}
if ($Action -eq 'Restart') {
  if (!$running) {throw 'No Station preview listener'}
  Stop-Process -InputObject $running -ErrorAction Stop
  if (!$running.WaitForExit(5000)) {throw 'Station did not stop'}
} elseif ($running) {
  if ($Action -eq 'StartIfAbsent') {return}
  throw 'Station is already running'
}
if (Get-StationPreviewProcess) {throw 'Station port is already in use'}
$env:TH_STATION_PREVIEW_PORT='18773'
Start-Process -FilePath $node -ArgumentList 'preview-server.mjs' -WorkingDirectory $dir -WindowStyle Hidden
