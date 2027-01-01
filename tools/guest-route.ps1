param([Parameter(Mandatory=$true)][string]$Installation,
      [Parameter(Mandatory=$true)][string]$ExistingHome,
      [Parameter(Mandatory=$true)][string]$Backup,
      [ValidateSet('Activate','Restore','Inspect','Drain','Resume')][string]$Mode,
      [int]$ExpectedPid=0,
      [ValidatePattern('^(|[A-Fa-f0-9]{64})$')][string]$ExpectedProgramHash='')
$ErrorActionPreference='Stop'
$relative='research/spectate/guest-full-stage'
$original=(Resolve-Path (Join-Path $ExistingHome $relative)).Path
$stage=(Resolve-Path (Join-Path $Installation ('housebot/'+$relative))).Path
$scriptName='guest-read-worker.livekit-integration.candidate.mjs'
$prior=if($Mode -eq 'Activate'){$original}else{$stage}
$target=if($Mode -eq 'Restore'){$original}else{$stage}
$marker=Join-Path $original 'guest-read-worker.pid'
$previous=[int](Get-Content $marker -Raw)
$scoped=$Mode -in 'Inspect','Drain','Resume'
if($ExpectedProgramHash -and !$scoped){throw 'Exact program hash is valid only for scoped lifecycle'}
$program=Join-Path $stage $scriptName
$ownerRoute=Join-Path $Backup 'guest-launch.json'
if($ExpectedPid -gt 0 -and $previous -ne $ExpectedPid){throw 'Guest owner changed since inspection'}
if($scoped -and $Mode -eq 'Resume'){
 $saved=Get-Content -LiteralPath $ownerRoute -Raw|ConvertFrom-Json
 $required=if($ExpectedProgramHash){$ExpectedProgramHash}else{$saved.programHash}
 if($saved.previous -ne $previous -or $required -ne (Get-FileHash -LiteralPath $program).Hash -or ($ExpectedProgramHash -and $saved.originalHash -ne (Get-FileHash -LiteralPath (Join-Path $original $scriptName)).Hash)){throw 'Guest worker preimage changed'}
 $existing=Get-CimInstance Win32_Process -Filter "Name='node.exe'"|Where-Object {$_.CommandLine -like "*$scriptName*" -and ($_.CommandLine.Replace('\','/').Contains($stage.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase) -or $_.CommandLine.Replace('\','/').Contains($original.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase))}
 if($existing){throw 'Guest publisher already exists'}
 $node=(Get-Command node.exe -CommandType Application|Select-Object -First 1).Source
 if($node -ne $saved.node){throw 'Installed Node executable changed'}
 $owner=[pscustomobject]@{ExecutablePath=$node}
 $flags=@($saved.flags)
}else{
$owner=Get-CimInstance Win32_Process -Filter "ProcessId=$previous"
if($owner.Name -ne 'node.exe' -or !$owner.CommandLine.Replace('\','/').Contains($prior.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase) -or !$owner.CommandLine.Contains($scriptName)){throw 'Previous guest publisher did not match'}
$flags=@([regex]::Matches($owner.CommandLine,'--[a-zA-Z0-9-]+')|ForEach-Object {$_.Value})
if($scoped){
 $owned=Get-CimInstance Win32_Process -Filter "Name='node.exe'"|Where-Object {$_.CommandLine -like "*$scriptName*" -and ($_.CommandLine.Replace('\','/').Contains($stage.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase) -or $_.CommandLine.Replace('\','/').Contains($original.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase))}
 if(@($owned).Count -ne 1 -or $owned.ProcessId -ne $previous -or $owner.ExecutablePath -ne (Get-Command node.exe -CommandType Application|Select-Object -First 1).Source){throw 'Guest worker identity changed'}
}
$media=@(Get-CimInstance Win32_Process -Filter "ParentProcessId=$previous"|Where-Object Name -ne 'conhost.exe')
if($Mode -ne 'Inspect' -and $media.Count){throw 'Guest media is currently active'}
}
if($flags.Count -ne 2 -or $flags[1] -ne '--approved-owner-livekit-camera' -or $flags[0] -notmatch '^--approved-[a-zA-Z]+-real-guest-test$'){throw 'Review current activation parameters'}
$reg='guest-native-source-routes.json'
if($scoped -and !(Test-Path -LiteralPath (Join-Path $stage $reg))){throw 'No registered source route configuration'}
if(!$scoped -and !(Test-Path (Join-Path $stage $reg))){$null=New-Item -ItemType HardLink -Path (Join-Path $stage $reg) -Target (Join-Path $original $reg)}
$required=if($ExpectedProgramHash){$ExpectedProgramHash}else{(Get-FileHash (Join-Path $original $scriptName)).Hash}
if((Get-FileHash (Join-Path $stage $scriptName)).Hash -ne $required){throw 'Guest program changed'}
if($Mode -eq 'Inspect'){
 [ordered]@{pid=$previous;started=$owner.CreationDate.ToUniversalTime().Ticks.ToString();programHash=(Get-FileHash -LiteralPath $program).Hash;route='guest-read-worker';mediaChildren=$media.Count}|ConvertTo-Json -Compress
 return
}
$start=(Get-Date -Format 'yyyyMMdd-HHmmss-fff')
function Start-HousebotGuestWorker([string]$folder,[string]$tag){
 $log=Join-Path $Backup "guest-$tag-$start"
 $file=Join-Path $folder $scriptName
 $p=Start-Process -FilePath $owner.ExecutablePath -ArgumentList (@(('"'+$file+'"'))+$flags) -WindowStyle Hidden -WorkingDirectory $folder -RedirectStandardError "$log.err" -RedirectStandardOutput "$log.out" -PassThru
 for($i=0;$i -lt 30;$i++){
  Start-Sleep -Seconds 1
  $p.Refresh()
  if($p.HasExited){break}
  if(Select-String -Path "$log.out" -SimpleMatch 'owner-poll-ready' -Quiet){
   [IO.File]::WriteAllText($marker,[string]$p.Id,[Text.UTF8Encoding]::new($false))
   return $p.Id
  }
 }
 if(!$p.HasExited){Stop-Process -InputObject $p;if(!$p.WaitForExit(8000)){throw 'Managed publisher did not close'}}
 return $null
}
if($Mode -eq 'Resume'){
 $next=Start-HousebotGuestWorker $stage 'resume'
 if(!$next){throw 'Guest publisher did not report owner-poll-ready'}
 [ordered]@{active=$next;previous=$previous;phase='owner-poll-ready'}|ConvertTo-Json -Compress
 return
}
$check=Get-Process -Id $previous
if([math]::Abs(($check.StartTime-$owner.CreationDate).TotalSeconds) -gt 2){throw 'Source process changed'}
if($Mode -eq 'Drain'){
 [ordered]@{previous=$previous;node=$owner.ExecutablePath;flags=$flags;programHash=(Get-FileHash -LiteralPath $program).Hash;originalHash=(Get-FileHash -LiteralPath (Join-Path $original $scriptName)).Hash}|ConvertTo-Json|Set-Content -LiteralPath $ownerRoute -Encoding utf8
}
Stop-Process -InputObject $check
if(!$check.WaitForExit(10000)){throw 'Previous publisher still active'}
if($Mode -eq 'Drain'){Write-Output '{"drained":true}';return}
$next=Start-HousebotGuestWorker $target 'next'
if(!$next){
 $returned=Start-HousebotGuestWorker $prior 'prior'
 if(!$returned){throw 'Recovery needs attention'}
 throw "Previous guest reader restored with PID $returned"
}
Write-Output "Guest lease poll ready. Prior $previous active $next"
