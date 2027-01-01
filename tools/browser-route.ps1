# Transfer the existing Windows browser publisher task to its assembled launcher.
param([Parameter(Mandatory=$true)][string]$Installation,
 [Parameter(Mandatory=$true)][string]$ExistingHome,
 [Parameter(Mandatory=$true)][string]$Backup,
 [ValidateSet('Check','Activate','Restore','Refresh')][string]$Mode='Check')
$ErrorActionPreference='Stop'
$name='Housebot-BrowserSensorPublisher'
$task=Get-ScheduledTask -TaskName $name
$status=Join-Path $ExistingHome 'state/housebot-sensor-publisher.json'
$registry=Join-Path $env:LOCALAPPDATA 'OrbitLocal/housebot-pairing.json'
$hash=(Get-FileHash (Join-Path $Backup 'housebot-pairing.json')).Hash
if((Get-FileHash $registry).Hash -ne $hash){throw 'Registry changed before transfer'}
[xml]$prior=[IO.File]::ReadAllText((Join-Path $Backup 'browser-publisher.xml'))
$old=$prior.Task.Actions.Exec
$dir=(Resolve-Path -LiteralPath (Join-Path $Installation 'housebot/research/ipad-sensor-stage')).Path
$next=Join-Path $dir 'run-sensor-publisher-windowless.pyw'
if(!(Test-Path $next) -or $task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ne $old.Command){throw 'Expected launcher missing'}
$before=$task.Actions[0]
$previousArgs=$before.Arguments
$previousFolder=$before.WorkingDirectory
$expected=if($Mode -in 'Restore','Refresh'){'"'+$next+'"'}else{$old.Arguments}
if($before.Arguments -ne $expected){throw 'Active sensor action changed'}
$requested=if($Mode -eq 'Restore'){$old.Arguments}else{'"'+$next+'"'}
$target=if($Mode -eq 'Restore'){$old.WorkingDirectory}else{$dir}
function Get-HousebotSensorOwner {
 $nodes=@(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object {
  $_.CommandLine -match 'ipad-sensor-stage[\\/]sensor-publisher-entry\.mjs' -and $_.CommandLine.Contains('--approved-housebot-sensor-publisher')
 })
 if($nodes.Count -gt 1){throw 'Multiple browser publishers require reconciliation'}
 if($nodes.Count -eq 1){return $nodes[0]}
}
$owner=Get-HousebotSensorOwner
if(!$owner -or !$owner.CommandLine.Replace('\','/').Contains($previousFolder.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase)){throw 'Incumbent publisher ownership mismatch'}
function Set-HousebotSensorAction([string]$folder,[string]$parameters){
 $action=New-ScheduledTaskAction -Execute $old.Command -WorkingDirectory $folder -Argument $parameters
 Set-ScheduledTask -TaskName $name -Action $action | Out-Null
 $changed=(Get-ScheduledTask -TaskName $name).Actions[0]
 if($changed.Arguments -ne $parameters -or $changed.WorkingDirectory -ne $folder){throw 'Task action mismatch'}
}
function Stop-HousebotSensorTask([int]$oldId){
 $expectedProcess=Get-HousebotSensorOwner
 if($expectedProcess -and $expectedProcess.ProcessId -ne $oldId){throw 'Sensor owner changed'}
 $ingest=@(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'browser_sensor_ingest\.py' })
 if((Get-ScheduledTask -TaskName $name).State -eq 'Running'){Stop-ScheduledTask -TaskName $name}
 Start-Sleep -Milliseconds 900
 $left=Get-HousebotSensorOwner
 if($left){
  if(!$expectedProcess -or $left.ProcessId -ne $oldId -or $left.CreationDate -ne $expectedProcess.CreationDate){throw 'Another publisher became active'}
  # Task Scheduler can stop only the pythonw launcher. The node worker owns the
  # ingest pipe. Closing this exact child permits ingest to receive EOF and drain.
  Stop-Process -Id $left.ProcessId -ErrorAction Stop
 }
 for($i=0;$i -lt 30;$i++){
  $stillLive=@($ingest | Where-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue })
  if(!$stillLive.Count -and !(Get-HousebotSensorOwner) -and (Get-ScheduledTask -TaskName $name).State -ne 'Running'){return}
  Start-Sleep -Milliseconds 500
 }
 throw 'Prior publisher or input still running'
}
function Start-HousebotSensorTask([string]$folder){
 if((Get-ScheduledTask -TaskName $name).State -ne 'Running'){
  if((Get-HousebotSensorOwner) -or @(Get-CimInstance Win32_Process -Filter "Name='python.exe'"|Where-Object {$_.CommandLine -match 'browser_sensor_ingest\.py'}).Count){throw 'Cannot start with another publisher or ingest active'}
  Start-ScheduledTask -TaskName $name
 }
 for($i=0;$i -lt 35;$i++){
   Start-Sleep -Seconds 1
   try{$s=Get-Content $status -Raw|ConvertFrom-Json}catch{continue}
   if($s.phase -ne 'connected'){continue}
   $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($s.pid)"
   if($p -and $p.CommandLine.Replace('\','/').Contains($folder.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase)){return $p.ProcessId}
 }
 throw 'No connected sensor publisher under target'
}
if($Mode -eq 'Check'){Write-Output 'PASS configured sensor task and incumbent publisher';return}
# Commit the updated action first so permission failures leave the owner online.
Set-HousebotSensorAction $target $requested
try{
 if((Get-Process -Id $owner.ProcessId -ErrorAction SilentlyContinue)){Stop-HousebotSensorTask $owner.ProcessId}
 $id=Start-HousebotSensorTask $target
 if((Get-FileHash $registry).Hash -ne $hash){throw 'Registry changed during switch'}
 $receipt=[ordered]@{route='sensors';mode=$Mode;at=(Get-Date -Format o);previous=$owner.ProcessId;active=$id;registryUnchanged=$true}
 $receipt|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $Backup ("sensor-"+(Get-Date -Format yyyyMMddHHmmss)+'.json'))
 $receipt|ConvertTo-Json -Compress
}catch{
 $failure=$_.Exception.Message
 Set-HousebotSensorAction $previousFolder $previousArgs
 $current=Get-HousebotSensorOwner
 if($current -and $current.ProcessId -ne $owner.ProcessId){Stop-HousebotSensorTask $current.ProcessId}
 $back=Start-HousebotSensorTask $previousFolder
 throw "Previous sensor action restored with process $back. $failure"
}
