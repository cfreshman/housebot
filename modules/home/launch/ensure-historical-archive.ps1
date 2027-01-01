param([switch]$DefineOnly)
function Normalize-ArchivePath([string]$Path){
 try { return [IO.Path]::GetFullPath($Path.Replace('/','\')).TrimEnd('\').ToLowerInvariant() } catch { return $null }
}
function Test-ArchiveProcess($Process,[string]$Script,[string]$State,[string]$Source=''){
 if(!$Process.CommandLine){return $false}
 $argv=@([regex]::Matches($Process.CommandLine,'"([^"]*)"|([^\s"]+)')|ForEach-Object { if($_.Groups[1].Success){$_.Groups[1].Value}else{$_.Groups[2].Value} })
 $scriptPath=Normalize-ArchivePath $Script; $statePath=Normalize-ArchivePath $State
 $scriptFound=$false; $stateFound=$false; $sourceFound=!$Source
 for($i=1;$i -lt $argv.Count;$i++){
  if($argv[$i] -match '\.py$' -and (Normalize-ArchivePath $argv[$i]) -eq $scriptPath){$scriptFound=$true}
  if($argv[$i] -eq '--state' -and $i+1 -lt $argv.Count){if((Normalize-ArchivePath $argv[$i+1]) -eq $statePath){$stateFound=$true}}
  elseif($argv[$i] -match '^--state=(.+)$'){if((Normalize-ArchivePath $Matches[1]) -eq $statePath){$stateFound=$true}}
  if($argv[$i] -eq '--source' -and $i+1 -lt $argv.Count -and $argv[$i+1] -eq $Source){$sourceFound=$true}
  elseif($argv[$i] -match '^--source=(.+)$' -and $Matches[1] -eq $Source){$sourceFound=$true}
 }
 return ($scriptFound -and $stateFound -and $sourceFound)
}
if($DefineOnly){return}
$root=Split-Path -Parent $PSScriptRoot
$state=Join-Path $root 'state'
$policy=Join-Path $state 'historical-sensor-policy.json'
$sha=[Security.Cryptography.SHA256]::Create()
try{$id=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes((Normalize-ArchivePath $state)))).Replace('-','')}finally{$sha.Dispose()}
$mutex=New-Object Threading.Mutex($false,"Global\HousebotHistoricalArchive-$id")
$held=$false
try{
 try{$held=$mutex.WaitOne(0)}catch [Threading.AbandonedMutexException]{$held=$true}
 if(!$held){return}
 if(!(Test-Path -LiteralPath $policy)){return}
 $cfg=Get-Content -Raw -LiteralPath $policy|ConvertFrom-Json
 if($cfg.enabled -ne $true -or $cfg.retentionSeconds -ne 604800){return}
 $python=Join-Path $root '.venv/Scripts/python.exe'
 function Ensure-ArchiveProcess($script,$arguments,$name,$source=''){
  # Fresh process snapshot under launch mutex. Fail closed on an unavailable CIM query.
  $running=Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction Stop
  $match=@($running|Where-Object {Test-ArchiveProcess $_ $script $state $source})
  if($match.Count -eq 0){
   Start-Process -FilePath $python -ArgumentList (@('-B','-u',('"'+$script+'"'))+$arguments) -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $state "$name.stdout.log") -RedirectStandardError (Join-Path $state "$name.stderr.log")
  }
 }
 Ensure-ArchiveProcess (Join-Path $root 'research/question-loop-stage/sensor_archive.py') @('--state',('"'+$state+'"')) 'historical-sensor'
 if($cfg.transportModes.living -eq 'subscriber' -and !(Get-NetUDPEndpoint -LocalAddress 127.0.0.1 -LocalPort 19555 -ErrorAction SilentlyContinue)){
  Ensure-ArchiveProcess (Join-Path $root 'src/housebot/perception/transport_archive_subscriber.py') @('--state',('"'+$state+'"'),'--source','living','--port','19555') 'transport-archive-living' 'living'
 }
}finally{if($held){$mutex.ReleaseMutex()};$mutex.Dispose()}
