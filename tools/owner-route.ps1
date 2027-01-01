# Same-host cutover for the existing owner publisher. Does not modify the hub,
# sensor service, grants or profile. Activate the prior path to restore.
param(
 [Parameter(Mandatory=$true)][string]$Installation,
 [Parameter(Mandatory=$true)][string]$ExistingHome,
 [Parameter(Mandatory=$true)][string]$ExistingPlatform,
 [Parameter(Mandatory=$true)][string]$Encoder,
 [Parameter(Mandatory=$true)][string]$Backup,
 [ValidateSet('Check','Activate','Restore')][string]$Mode='Check'
)
$ErrorActionPreference='Stop'
$stage=(Resolve-Path -LiteralPath $Installation).Path
$homeRoot=(Resolve-Path -LiteralPath $ExistingHome).Path
$platform=(Resolve-Path -LiteralPath $ExistingPlatform).Path
$state=Join-Path $homeRoot 'state'
$health=Join-Path $state 'housebot-app-publisher.json'
$previous=Join-Path $homeRoot 'research/housebot-app-stage'
$next=Join-Path $stage 'housebot/research/housebot-app-stage'
$backupDir=(Resolve-Path -LiteralPath $Backup).Path
$registry=Join-Path $env:LOCALAPPDATA 'OrbitLocal/housebot-pairing.json'
$registryDigest=(Get-FileHash -LiteralPath (Join-Path $backupDir 'housebot-pairing.json')).Hash
if((Get-FileHash -LiteralPath $registry).Hash -ne $registryDigest){throw 'Pairing changed since backup. Reconcile without overwriting it.'}
$record=Get-Content -LiteralPath (Join-Path $stage 'assembly.json') -Raw|ConvertFrom-Json -AsHashtable
$report=Get-Content -LiteralPath (Join-Path $stage 'validation.json') -Raw|ConvertFrom-Json
if(!$record.existingPaths -or $record.unbound.Count -or $report.activeErrors.Count -or $report.activeMissing.Count){throw 'Existing-home assembly incomplete'}
$target=if($Mode -eq 'Restore'){$previous}else{$next}
$from=if($Mode -eq 'Restore'){$next}else{$previous}
$entry=Join-Path $target 'publisher-entry.mjs'
if((Get-FileHash -LiteralPath (Join-Path $next 'publisher-entry.mjs')).Hash -ne $record.files['H/research/housebot-app-stage/publisher-entry.mjs']){throw 'Unexpected installed entry'}
$oldStatus=Get-Content -LiteralPath $health -Raw |ConvertFrom-Json
$ownerPid=[int]$oldStatus.pid
$owner=Get-CimInstance Win32_Process -Filter "ProcessId=$ownerPid"
$expected=[IO.Path]::GetFullPath((Join-Path $from 'publisher-entry.mjs')).Replace('\','/')
if(!$owner -or $owner.Name -ne 'node.exe' -or !$owner.CommandLine.Replace('\','/').Contains($expected,[StringComparison]::OrdinalIgnoreCase) -or !$owner.CommandLine.Contains('--approved-housebot-publisher') -or !$owner.CommandLine.Contains('--approved-housebot-intercom-owner')){throw 'Expected owner process or launch options do not match'}
$env:TH_HOUSEBOT_STATE=$state
$env:HOUSEBOT_LOCAL_RTSP=if($oldStatus.mediaEnabled){'1'}else{'0'}
$env:HOUSEBOT_FFMPEG=(Resolve-Path -LiteralPath $Encoder).Path
$env:TH_LINKED_SPEAKER_ROOT=(Join-Path $platform 'work/dot-linked-speakers')
$env:HOUSEBOT_MACHINE_CONFIG=(Resolve-Path -LiteralPath (Join-Path $platform 'config/local.json')).Path
$env:HOUSEBOT_OWNER_ENTRY=$entry
& $owner.ExecutablePath --input-type=module -e "import {pathToFileURL} from 'node:url';try {await import(pathToFileURL(process.env.HOUSEBOT_OWNER_ENTRY));process.exitCode=1}catch(e){if(e.message!=='Explicit operator activation required')throw e}"
if($LASTEXITCODE -ne 0){throw 'Import or activation check failed'}
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss-fff'
function Start-HousebotOwnerRoute([string]$dir,[string]$tag){
 $scriptFile=Join-Path $dir 'publisher-entry.mjs'
 $log=Join-Path $backupDir "owner-$stamp-$tag"
 Start-Process -FilePath $owner.ExecutablePath -WorkingDirectory $dir -WindowStyle Hidden -ArgumentList @(('"'+$scriptFile+'"'),'--approved-housebot-publisher','--approved-housebot-intercom-owner') -RedirectStandardError "$log.err" -RedirectStandardOutput "$log.out" -PassThru
}
function Wait-HousebotOwnerReady($started){
 for($i=0;$i -lt 20;$i++){
  Start-Sleep -Seconds 1
  $started.Refresh()
  if($started.HasExited){return $false}
  try{$s=Get-Content -LiteralPath $health -Raw|ConvertFrom-Json
   if($s.phase -eq 'connected' -and $s.pid -eq $started.Id -and $s.mediaEnabled -eq $oldStatus.mediaEnabled){return $true}
  }catch{}
 }
 return $false
}
if($Mode -eq 'Check'){Write-Output "PASS inactive dependencies, existing authenticated publisher $ownerPid and matching registry";return}
$prior=Get-Process -Id $ownerPid
if([Math]::Abs(($prior.StartTime-$owner.CreationDate).TotalSeconds) -gt 2){throw 'Owner changed before handoff'}
$started=$null
Stop-Process -InputObject $prior -ErrorAction Stop
if(!$prior.WaitForExit(10000)){throw 'Prior owner still running'}
try{
 $started=Start-HousebotOwnerRoute $target 'next'
 if(!(Wait-HousebotOwnerReady $started)){throw 'No matching connection'}
 if((Get-FileHash -LiteralPath $registry).Hash -ne $registryDigest){throw 'Grant file changed during switch. Inspect before continuing.'}
 $receipt=[ordered]@{route='owner';mode=$Mode;at=(Get-Date -Format o);previous=$ownerPid;active=$started.Id;media=$oldStatus.mediaEnabled;registryUnchanged=$true}
 $receipt|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $backupDir "owner-$stamp.json")
 Write-Output ($receipt|ConvertTo-Json -Compress)
}catch{
 if($started -and !$started.HasExited){Stop-Process -InputObject $started;if(!$started.WaitForExit(10000)){throw 'New process did not exit'}}
 $returned=Start-HousebotOwnerRoute $from 'restore'
 if(!(Wait-HousebotOwnerReady $returned)){throw 'Owner could not resume on previous route'}
 throw "Previous owner restored $($returned.Id). $($_.Exception.Message)"
}
