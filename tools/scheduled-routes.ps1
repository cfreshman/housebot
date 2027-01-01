param([Parameter(Mandatory=$true)][string]$Installation,
      [Parameter(Mandatory=$true)][string]$ExistingHome,
      [Parameter(Mandatory=$true)][string]$ExistingPlatform,
      [Parameter(Mandatory=$true)][string]$Backup,
      [ValidateSet('Check','Activate','Restore')][string]$Mode='Check')
$ErrorActionPreference='Stop'
$tasks=Get-ScheduledTask|Where-Object {
 $_.TaskName -match '^Housebot[.-]' -and $_.Triggers.Count -and $_.State -ne 'Disabled' -and
 $_.TaskName -notin 'Housebot-BrowserSensorPublisher','Housebot-HistoricalArchive'
}
$H=(Resolve-Path -LiteralPath $ExistingHome).Path
$T=(Resolve-Path -LiteralPath $ExistingPlatform).Path
$targets=@()
foreach($task in $tasks){
 $ac=$task.Actions[0]
 $sourceFile=Join-Path $Backup ($task.TaskName+'.xml')
 if(!(Test-Path -LiteralPath $sourceFile)){
  if($Mode -eq 'Restore'){throw 'No prior task snapshot'}
  [IO.File]::WriteAllText($sourceFile,(Export-ScheduledTask -TaskName $task.TaskName),[Text.Encoding]::Unicode)
 }
 [xml]$xml=[IO.File]::ReadAllText($sourceFile)
 $old=$xml.Task.Actions.Exec
 $path=[regex]::Match($old.Arguments,'(?i)[A-Z]:[\\/][A-Za-z0-9._\\/-]+\.(pyw?|ps1)(?=[\s"]|$)').Value
 if(!$path){throw "Review task location for $($task.TaskName)"}
 $normalized=[IO.Path]::GetFullPath($path)
 if($task.TaskName -eq 'Housebot-CameraCalibrationRuntime'){$new=Join-Path $Installation 'calibration-owner.ps1'}
 elseif($normalized.StartsWith($H+'\',[StringComparison]::OrdinalIgnoreCase)){$new=Join-Path $Installation ('housebot/'+$normalized.Substring($H.Length+1))}
 elseif($normalized.StartsWith($T+'\',[StringComparison]::OrdinalIgnoreCase)){$new=Join-Path $Installation ('turtle-hares/'+$normalized.Substring($T.Length+1))}
 else{throw "Task source outside reviewed roots"}
 $new=(Resolve-Path -LiteralPath $new).Path
 $proposed=$old.Arguments.Replace($path,$new)
 if($task.Actions.Count -ne 1 -or $old.Command -ne $ac.Execute -or $ac.Arguments -notin @($old.Arguments,$proposed)){throw "Task changed after baseline $($task.TaskName)"}
 if($new.EndsWith('.ps1')){
  $issues=$null
  [void][Management.Automation.Language.Parser]::ParseFile($new,[ref]$null,[ref]$issues)
  if($issues.Count){throw "PowerShell validation failed for $($task.TaskName)"}
 }
 $arguments=if($Mode -eq 'Restore'){$old.Arguments}else{$proposed}
 $targets+=[pscustomobject]@{name=$task.TaskName;args=$arguments;execute=$ac.Execute;folder=$ac.WorkingDirectory;changed=($arguments -ne $ac.Arguments)}
}
foreach($t in $targets){
 if($Mode -ne 'Check' -and $t.changed){
  $opts=@{Execute=$t.execute;Argument=$t.args}
  if($t.folder){$opts.WorkingDirectory=$t.folder}
  $action=New-ScheduledTaskAction @opts
  Set-ScheduledTask -TaskName $t.name -Action $action|Out-Null
  if((Get-ScheduledTask -TaskName $t.name).Actions[0].Arguments -ne $t.args){throw "Task update failed $($t.name)"}
 }
 Write-Output "$Mode $($t.name)"
}
