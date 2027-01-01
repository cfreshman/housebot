param([Parameter(Mandatory=$true)][string]$Installation,[Parameter(Mandatory=$true)][string]$ExistingHome,[Parameter(Mandatory=$true)][string]$ExistingPlatform,[Parameter(Mandatory=$true)][string]$Backup,[ValidateSet('Inspect','Drain','Resume')][string]$Mode,[int]$ExpectedPid=0)
$ErrorActionPreference='Stop'
$stage=(Resolve-Path -LiteralPath $Installation).Path
$homeRoot=(Resolve-Path -LiteralPath $ExistingHome).Path
$platform=(Resolve-Path -LiteralPath $ExistingPlatform).Path
$dir=Join-Path $stage 'housebot/research/housebot-app-stage'
$entry=Join-Path $dir 'publisher-entry.mjs'
$paired=Join-Path $dir 'housebot-pairing.mjs'
$state=Join-Path $homeRoot 'state'
$health=Join-Path $state 'housebot-app-publisher.json'
$registry=Join-Path $env:LOCALAPPDATA 'OrbitLocal/housebot-pairing.json'
$node=(Get-Command node.exe -CommandType Application|Select-Object -First 1).Source
$encoder=(Get-Command ffmpeg.exe -CommandType Application|Select-Object -First 1).Source
$flags=@('--approved-housebot-publisher','--approved-housebot-intercom-owner')
$expected=$entry.Replace('\','/')
$record=Get-Content -LiteralPath (Join-Path $stage 'assembly.json') -Raw|ConvertFrom-Json -AsHashtable
foreach($name in @('housebot-pairing','publisher-entry')){if((Get-FileHash -LiteralPath (Join-Path $dir "$name.mjs")).Hash -ne $record.files["H/research/housebot-app-stage/$name.mjs"]){throw 'Unexpected owner module'}}
$registryDigest=(Get-FileHash -LiteralPath $registry).Hash
$ownerRoute=Join-Path $Backup 'owner-launch.json'
$owned=@(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object {$_.CommandLine -and $_.CommandLine.Replace('\','/').Contains('publisher-entry.mjs',[StringComparison]::OrdinalIgnoreCase) -and $_.CommandLine.Contains('--approved-housebot-publisher')})
if($Mode -eq 'Resume'){
 $saved=Get-Content -LiteralPath $ownerRoute -Raw|ConvertFrom-Json
 if($owned.Count -ne 0 -or $saved.node -ne $node -or $saved.encoder -ne $encoder -or $saved.registryHash -ne $registryDigest){throw 'Owner resume preconditions changed'}
 $env:TH_HOUSEBOT_STATE=$state
 $env:HOUSEBOT_LOCAL_RTSP=if($saved.media){'1'}else{'0'}
 $env:HOUSEBOT_FFMPEG=$encoder
 $env:TH_LINKED_SPEAKER_ROOT=(Join-Path $platform 'work/dot-linked-speakers')
 $env:HOUSEBOT_MACHINE_CONFIG=(Resolve-Path -LiteralPath (Join-Path $platform 'config/local.json')).Path
 $env:HOUSEBOT_OWNER_ENTRY=$entry
 & $node --input-type=module -e "import {pathToFileURL} from 'node:url';try{await import(pathToFileURL(process.env.HOUSEBOT_OWNER_ENTRY));process.exitCode=1}catch(e){if(e.message!=='Explicit operator activation required')throw e}"
 if($LASTEXITCODE -ne 0){throw 'Owner inactive import check failed'}
 $stamp=Get-Date -Format 'yyyyMMdd-HHmmss-fff'
 $log=Join-Path $Backup "owner-$stamp"
 $p=Start-Process -FilePath $node -WorkingDirectory $dir -WindowStyle Hidden -ArgumentList (@(('"'+$entry+'"'))+$flags) -RedirectStandardError "$log.err" -RedirectStandardOutput "$log.out" -PassThru
 $ready=$false
 for($i=0;$i -lt 20;$i++){Start-Sleep -Seconds 1;$p.Refresh();if($p.HasExited){break};try{$s=Get-Content -LiteralPath $health -Raw|ConvertFrom-Json;if($s.phase -eq 'connected' -and $s.pid -eq $p.Id -and $s.mediaEnabled -eq $saved.media){$ready=$true;break}}catch{}}
 if(!$ready -or (Get-FileHash -LiteralPath $registry).Hash -ne $registryDigest){if(!$p.HasExited){Stop-Process -InputObject $p;if(!$p.WaitForExit(10000)){throw 'Candidate owner did not close'}};throw 'Candidate owner was not ready or registry changed'}
 [ordered]@{active=$p.Id;previous=$saved.previous;phase='connected';media=$saved.media;registryUnchanged=$true}|ConvertTo-Json -Compress;return
}
$s=Get-Content -LiteralPath $health -Raw|ConvertFrom-Json
$pidValue=[int]$s.pid
if($s.phase -ne 'connected' -or $owned.Count -ne 1 -or $owned[0].ProcessId -ne $pidValue){throw 'Expected single connected owner'}
$o=$owned[0]
$seenFlags=@([regex]::Matches($o.CommandLine,'--[a-zA-Z0-9-]+')|ForEach-Object Value)
if($o.ExecutablePath -ne $node -or !$o.CommandLine.Replace('\','/').Contains($expected,[StringComparison]::OrdinalIgnoreCase) -or ($seenFlags -join ' ') -ne ($flags -join ' ') -or ($ExpectedPid -and $ExpectedPid -ne $pidValue)){throw 'Owner launch changed'}
$info=[ordered]@{pid=$pidValue;started=$o.CreationDate.ToUniversalTime().Ticks.ToString();programHash=(Get-FileHash -LiteralPath $entry).Hash;pairingHash=(Get-FileHash -LiteralPath $paired).Hash;registryHash=$registryDigest;media=$s.mediaEnabled;route='owner-publisher'}
if($Mode -eq 'Inspect'){$info|ConvertTo-Json -Compress;return}
$p=Get-Process -Id $pidValue
if([math]::Abs(($p.StartTime-$o.CreationDate).TotalSeconds) -gt 2){throw 'Owner changed before drain'}
[ordered]@{previous=$pidValue;node=$node;encoder=$encoder;registryHash=$registryDigest;media=$s.mediaEnabled}|ConvertTo-Json|Set-Content -LiteralPath $ownerRoute -Encoding utf8
Stop-Process -InputObject $p
if(!$p.WaitForExit(10000)){throw 'Owner still active'}
'{"drained":true}'
