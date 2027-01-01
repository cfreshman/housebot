[CmdletBinding()]param([string]$MachineConfig=$env:HOUSEBOT_MACHINE_CONFIG)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
# Capture receipt format and exact saved-session/hash checks remain in consume.py.
if(!$MachineConfig){$MachineConfig=Join-Path $repo '../turtle-hares/config/local.json'}
$index=$null
if(Test-Path -LiteralPath $MachineConfig){$index=(Get-Content -LiteralPath $MachineConfig -Raw|ConvertFrom-Json).roomCaptureIndex}
$root=Join-Path $repo 'state/room-captures'
$entry=Join-Path $PSScriptRoot 'consume.py'
$py=Join-Path $repo '.venv/Scripts/python.exe'
function NativeArgs($v){return (($v|ForEach-Object {[string][char]34+[string]$_+[string][char]34}) -join ' ')}
$visual=@();$joint=@();$acoustic=@()
if($index -and $index.model -and $index.transform -and (Test-Path -LiteralPath $index.model -PathType Container) -and (Test-Path -LiteralPath $index.transform -PathType Leaf)){
 $visual=@('--model',$index.model,'--transform',$index.transform)
 if($index.colmap -and $index.vocab -and (Test-Path -LiteralPath $index.colmap -PathType Leaf) -and (Test-Path -LiteralPath $index.vocab -PathType Leaf)){$joint=$visual+@('--colmap',$index.colmap,'--vocab',$index.vocab)}
}
if($index -and $index.reference -and $index.referenceSha256 -match '^[0-9a-fA-F]{64}$' -and (Test-Path -LiteralPath $index.reference -PathType Leaf)){
 if((Get-FileHash -LiteralPath $index.reference).Hash.ToLowerInvariant() -eq $index.referenceSha256.ToLowerInvariant()){$acoustic=@('--reference',$index.reference,'--reference-sha256',$index.referenceSha256.ToLowerInvariant())}
}
$stamp=Get-Date -Format yyyyMMdd-HHmmss
$env:OMP_NUM_THREADS='1';$env:OPENBLAS_NUM_THREADS='1';$env:MKL_NUM_THREADS='1'
$env:OPENCV_FOR_THREADS_NUM='1'
$child=Start-Process -FilePath $py -ArgumentList (NativeArgs (@('-B','-u',$entry,'--watch','--root',$root)+$visual+$acoustic)) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot/index-$stamp.out" -RedirectStandardError "$PSScriptRoot/index-$stamp.err"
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
   $watch=Join-Path $PSScriptRoot 'sfm_watch.py'; if(Test-Path -LiteralPath $watch){$candidate=Start-Process -FilePath $py -ArgumentList (NativeArgs (@('-B','-u',$watch,$root)+$joint)) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot/sfm-watch-$stamp.out" -RedirectStandardError "$PSScriptRoot/sfm-watch-$stamp.err"; $candidate.PriorityClass='BelowNormal'}
   Write-Output "Room capture index $($s.phase) · $($s.pid)";return
 }
}
throw 'Index launch not confirmed'
