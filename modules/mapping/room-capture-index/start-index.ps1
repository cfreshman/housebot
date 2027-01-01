[CmdletBinding()]param()
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$app=Join-Path $repo 'research/housebot-app-stage'
$release=Get-Content (Join-Path $PSScriptRoot '../spatial-endpoints-20261231/release.json') -Raw|ConvertFrom-Json
foreach($k in @('room-capture-store.mjs','room-endpoints.mjs')){
 if((Get-FileHash (Join-Path $app $k)).Hash.ToLowerInvariant() -ne $release.files.$k){throw 'Receipt format changed'}
}
$root=Join-Path $repo 'state/room-captures'
$entry=Join-Path $PSScriptRoot 'consume.py'
$py=Join-Path $repo '.venv/Scripts/python.exe'
$model=Join-Path $repo 'state/calibration/gecko-scan/retry-cross'
$transform=Join-Path $repo 'state/calibration/reference-display-transform.json'
$reference=(Resolve-Path (Join-Path $repo '../turtle-hares/work/dot-linked-speakers/group-quiet-calibration-020.wav')).Path
if((Get-FileHash $reference).Hash.ToLowerInvariant() -ne '20f533f137a93227b947fd940754d0ce76f8007d284f60c4bbcae4f125011a2f'){throw 'Original reference unavailable'}
$stamp=Get-Date -Format yyyyMMdd-HHmmss
$env:OMP_NUM_THREADS='1';$env:OPENBLAS_NUM_THREADS='1';$env:MKL_NUM_THREADS='1'
$env:OPENCV_FOR_THREADS_NUM='1'
$child=Start-Process -FilePath $py -ArgumentList @('-B','-u',$entry,'--watch','--root',$root,'--model',$model,'--transform',$transform,'--reference',$reference) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot/index-$stamp.out" -RedirectStandardError "$PSScriptRoot/index-$stamp.err"
$child.PriorityClass='BelowNormal'
for($i=0;$i -lt 24;$i++){
 Start-Sleep -Milliseconds 450
 if($child.HasExited){throw 'Index start failed'}
 if(!(Test-Path "$root/index-worker.json")){continue}
 $s=Get-Content "$root/index-worker.json" -Raw|ConvertFrom-Json
 $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($s.pid)"
 if($p.ParentProcessId -eq $child.Id -and $p.CommandLine.Contains('consume.py') -and $s.phase -in @('listening','indexing')){
   (Get-Process -Id $s.pid).PriorityClass='BelowNormal'
   $files=@{}
   foreach($f in ('beacons.py','consume.py','localize_scan.py','localize.py','scan_index.py')){$files[$f]=(Get-FileHash (Join-Path $PSScriptRoot $f)).Hash.ToLowerInvariant()}
   [pscustomobject]@{pid=$s.pid;parent=$child.Id;phase=$s.phase;at=[datetimeoffset]::UtcNow;files=$files}|ConvertTo-Json|Set-Content "$PSScriptRoot/active-index.json"
   $watch=Join-Path $PSScriptRoot 'sfm_watch.py'; if(Test-Path -LiteralPath $watch){$candidate=Start-Process -FilePath $py -ArgumentList @('-B','-u',$watch,$root,'--model',$model,'--transform',$transform,'--colmap',(Join-Path $repo 'state/reconstruction/colmap/version-4.2.1/bin/colmap.exe'),'--vocab',(Join-Path $repo 'state/reconstruction/colmap/vocab_tree_faiss_flickr100K_words256K.bin')) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot/sfm-watch-$stamp.out" -RedirectStandardError "$PSScriptRoot/sfm-watch-$stamp.err"; $candidate.PriorityClass='BelowNormal'}
   Write-Output "Room capture index $($s.phase) · $($s.pid)";return
 }
}
throw 'Index launch not confirmed'
