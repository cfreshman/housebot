# Apply the prepared same-host scheduled task. The previous command remains in
# the Windows task XML backup and is restored if the expected listener fails.
param([Parameter(Mandatory=$true)][string]$Task,
 [Parameter(Mandatory=$true)][string]$Backup,
 [Parameter(Mandatory=$true)][string]$Installation,
 [Parameter(Mandatory=$true)][string]$Python,
 [Parameter(Mandatory=$true)][int]$ExpectedChild)
$ErrorActionPreference='Stop'
if($Task -notmatch '^Housebot\.(RemoteMic\.[A-Za-z0-9_-]+|PocketTts\.Owner)$'){throw 'Use a receiver task'}
$voice=$Task.EndsWith('.Owner')
$target=if($voice){'pocket_owner_broker.py'}else{'ingest-durable.py'}
$count=if($voice){2}else{1}
$term=if($voice){'pocket_owner_broker.py'}else{$Task.Split('.')[-1]+'-receiver.json'}
[xml]$old=[IO.File]::ReadAllText((Join-Path $Backup ($Task+'.xml')))
$ready=Get-ScheduledTask -TaskName $Task
if($ready.State -ne 'Running' -or !$ready.Actions[0].Arguments.Replace('/','\').Contains($Installation.Replace('/','\'),[StringComparison]::OrdinalIgnoreCase)){throw 'Scheduled task is not on the selected stage'}
function Get-HousebotReceiverChain {
 $all=Get-CimInstance -ClassName Win32_Process -Filter "name='python.exe' or name='pythonw.exe'"
 $matches0=@($all|Where-Object {$_.CommandLine -like "*$target*" -and $_.CommandLine -like "*$term*"})
 $matches0
}
function Confirm-HousebotListeners([int]$id0){
 $report=& $Python -B -c "import sys,psutil; c=psutil.Process(int(sys.argv[1])).net_connections();print(sum(x.status=='LISTEN' for x in c),sum(x.status=='ESTABLISHED' for x in c))" $id0
 if($LASTEXITCODE -ne 0){return $false}
 return ([int]($report.Split(' ')[0]) -eq $count)
}
function Wait-HousebotReceiver([bool]$staged){
 for($attempt=0;$attempt -lt 18;$attempt++){
  Start-Sleep -Seconds 1
  $nodes=@(Get-HousebotReceiverChain)
  $service=$nodes|Where-Object {$_.ParentProcessId -in $nodes.ProcessId}
  if($nodes.Count -eq 2 -and $service -and ($service.CommandLine.Replace('/','\').Contains($Installation.Replace('/','\'),[StringComparison]::OrdinalIgnoreCase) -eq $staged) -and (Confirm-HousebotListeners $service.ProcessId)){return $service.ProcessId}
 }
 throw 'No matching listener receipt'
}
$initial=@(Get-HousebotReceiverChain)
$bound=$initial|Where-Object {$_.ProcessId -eq $ExpectedChild -and $_.ParentProcessId -in $initial.ProcessId}
if(!$bound -or $initial.Count -ne 2 -or !(Confirm-HousebotListeners $ExpectedChild)){throw 'Prior listener changed'}
if($voice){
 & $Python -B -c "import psutil,sqlite3,pathlib,sys; p=psutil.Process(int(sys.argv[1])); a=p.cmdline(); d=pathlib.Path(a[a.index('--journal')+1]);assert d.is_file();assert not sqlite3.connect(d.as_uri()+'?mode=ro',uri=True).execute('select 1 from requests where state=? limit 1',('running',)).fetchone()" $ExpectedChild
 if($LASTEXITCODE -ne 0){throw 'Speech owner busy'}
}
Stop-ScheduledTask -TaskName $Task
Start-Sleep -Milliseconds 900
$left=Get-CimInstance Win32_Process -Filter "ProcessId=$ExpectedChild"
if($left -and $left.CreationDate -eq $bound.CreationDate -and $left.CommandLine -eq $bound.CommandLine){Stop-Process -Id $ExpectedChild}
Start-Sleep -Seconds 1
if(@(Get-HousebotReceiverChain).Count){throw 'Existing receiver still present'}
try{
 Start-ScheduledTask -TaskName $Task
 $next=Wait-HousebotReceiver $true
 Write-Output ("PASS $Task prior=$ExpectedChild active=$next verifiedListeners=$count")
}catch{
 if(@(Get-HousebotReceiverChain).Count){throw 'An existing receiver needs review before rollback'}
 $op=$old.Task.Actions.Exec
 $settings=@{Execute=$op.Command;Argument=$op.Arguments}
 if($op.WorkingDirectory){$settings.WorkingDirectory=$op.WorkingDirectory}
 Set-ScheduledTask -TaskName $Task -Action (New-ScheduledTaskAction @settings)|Out-Null
 Start-ScheduledTask -TaskName $Task
 $returned=Wait-HousebotReceiver $false
 throw "Returned to previous receiver $returned"
}
