param([Parameter(Mandatory=$true)][string]$Installation,[Parameter(Mandatory=$true)][string]$ExistingHome,[Parameter(Mandatory=$true)][string]$ExistingPlatform,[Parameter(Mandatory=$true)][string]$Backup,[ValidateSet('Inspect','Idle','Drain','Resume')][string]$Mode,[int]$ExpectedPid=0)
$ErrorActionPreference='Stop'
$stage=(Resolve-Path -LiteralPath $Installation).Path
$platform=Join-Path $stage 'turtle-hares'
$entry=Join-Path $platform 'server.mjs'
$controller=Join-Path $platform 'controller.cjs'
$node=(Get-Command node.exe -CommandType Application|Select-Object -First 1).Source
$record=Get-Content -LiteralPath (Join-Path $stage 'assembly.json') -Raw|ConvertFrom-Json -AsHashtable
if((Get-FileHash -LiteralPath $entry).Hash -ne $record.files['T/server.mjs']){throw 'Unexpected receiver module'}
function Get-Receiver {
 $ls=@(Get-NetTCPConnection -State Listen -LocalPort 3210 -ErrorAction SilentlyContinue | Where-Object LocalAddress -eq '127.0.0.1')
 if($ls.Count -ne 1){throw 'Expected exact single receiver listener'}
 $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($ls[0].OwningProcess)"
 if(!$p -or $p.ExecutablePath -ne $node -or !$p.CommandLine.Replace('\','/').Contains($entry.Replace('\','/'),[StringComparison]::OrdinalIgnoreCase)){throw 'Receiver is not the selected assembled owner'}
 if($ExpectedPid -and $p.ProcessId -ne $ExpectedPid){throw 'Receiver changed since plan'}
 [ordered]@{pid=$p.ProcessId;started=$p.CreationDate.ToUniversalTime().Ticks.ToString();programHash=(Get-FileHash -LiteralPath $entry).Hash;route='receiver'}
}
if($Mode -eq 'Resume'){
 $saved=Get-Content -LiteralPath (Join-Path $Backup 'receiver-launch.json') -Raw|ConvertFrom-Json
 if($saved.node -ne $node -or $saved.entry -ne $entry){throw 'Receiver launch changed'}
 # Existing normal launcher owns the authoritative offline/start probe.
 Push-Location $platform
 try{& $node $entry --start|Out-Null;if($LASTEXITCODE -ne 0){throw 'Normal receiver start failed'}}finally{Pop-Location}
 $ExpectedPid=0;Get-Receiver|ConvertTo-Json -Compress;return
}
$current=Get-Receiver
if($Mode -eq 'Inspect'){$current|ConvertTo-Json -Compress;return}
if($Mode -eq 'Idle'){
 # Read only the existing owner app actual call authority and normal queue
 # status; do not print request bodies, caller identities or private work.
 $call=Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18784/intercom' -ContentType 'application/json' -Body '{"action":"list"}' -TimeoutSec 7
 if($call.ready -ne $true -or $null -eq $call.pending -or $null -eq $call.active -or @($call.pending).Count -ne 0 -or @($call.active).Count -ne 0){throw 'Owner call authority not idle'}
 $raw=& $node $controller work_status
 if($LASTEXITCODE -ne 0){throw 'Receiver queue status unavailable'}
 $work=$raw|ConvertFrom-Json
 if($null -eq $work.counts.running -or $null -eq $work.counts.queued -or $work.counts.running -ne 0 -or $work.counts.queued -ne 0){throw 'Receiver work active'}
 $hubPath=Join-Path $ExistingPlatform 'work/dot-linked-speakers/status.json'
 if(!(Test-Path -LiteralPath $hubPath)){throw 'Diagnostic lease authority unavailable'}
 $hub=Get-Content -LiteralPath $hubPath -Raw|ConvertFrom-Json
 $now=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
 if($null -eq $hub.at -or $now-[long]$hub.at -gt 5000 -or $now-[long]$hub.at -lt 0 -or $hub.scheduledReferenceLease.active -ne $false){throw 'Diagnostic lease not verified idle'}
 $voicePath=Join-Path $env:LOCALAPPDATA 'OrbitLocal/jarvis-status.json'
 if(!(Test-Path -LiteralPath $voicePath)){throw 'Native voice idle authority unavailable'}
 $voice=Get-Content -LiteralPath $voicePath -Raw|ConvertFrom-Json
 if($voice.phase -notin @('ready','waiting','off','hibernating')){throw 'Native voice is not idle'}
 # The release operator additionally verifies fresh paired terminal and any
 # external active owner claims before GO, as in the existing procedure.
 [ordered]@{idle=$true;pending=0;active=0;running=0;queued=0;receiver=$current.pid}|ConvertTo-Json -Compress;return
}
$record=[ordered]@{previous=$current.pid;node=$node;entry=$entry}
$record|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $Backup 'receiver-launch.json') -Encoding utf8
Push-Location $platform
try{& $node $entry --stop|Out-Null;if($LASTEXITCODE -ne 0){throw 'Normal receiver graceful stop not confirmed'}}finally{Pop-Location}
'{"drained":true}'
