[CmdletBinding(SupportsShouldProcess=$true)]
param(
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-p]{32}$')][string]$ExtensionId,
 [Parameter(Mandatory=$true)][ValidateRange(1024,65535)][int]$Port,
 [switch]$Apply
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$extensionDir=Join-Path $repo 'KioskAudioCapture'
$hostDir=Join-Path $repo 'KioskAudioNative/bin/Release/net9.0'
$exe=Join-Path $hostDir 'KioskAudioNative.exe'
$cfgPath=Join-Path $hostDir 'kiosk-native-config.json'
$manifestPath=Join-Path $hostDir 'kiosk-native-host.json'
$key='HKCU:\Software\Google\Chrome\NativeMessagingHosts\dev.housebot.kiosk_audio'
$profilePath=Join-Path $repo 'work/dot-box-tv-window/tv-profile'
if(!(Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Build native host first.'}
if(!(Test-Path -LiteralPath $profilePath -PathType Container)){throw 'Dedicated TV Chrome profile unavailable.'}
$origin="chrome-extension://$ExtensionId/"
# Refuse to replace any pre-existing configuration: preserve existing enrollment.
if((Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath $cfgPath) -or (Test-Path -LiteralPath $manifestPath)){
 throw 'Existing enrollment present. Inspect and explicitly remove/restore before registering.'
}
if(!$Apply){[pscustomobject]@{staged=$true;profile=$profilePath;extension=$extensionDir;allowedOrigin=$origin;host=$exe;port=$Port;requiresExplicitActionClick=$true};return}
if(!$PSCmdlet.ShouldProcess('Dedicated TV Chrome extension native host','Create per-user exact-origin registration')){return}
# No secret in output, extension, script arguments, or repo-tracked config.
$secretBytes=[byte[]]::new(32)
[Security.Cryptography.RandomNumberGenerator]::Fill($secretBytes)
$token=[Convert]::ToHexString($secretBytes).ToLowerInvariant()
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
$acl=[Security.AccessControl.FileSecurity]::new()
$acl.SetAccessRuleProtection($true,$false)
foreach($owner in @($sid,[Security.Principal.SecurityIdentifier]::new('S-1-5-18'))){
 $rule=[Security.AccessControl.FileSystemAccessRule]::new($owner,'FullControl','Allow')
 $acl.AddAccessRule($rule)
}
# Create config with exact private ACL before writing token.
try{
 New-Item -ItemType File -Path $cfgPath -ErrorAction Stop | Out-Null
 Set-Acl -LiteralPath $cfgPath -AclObject $acl
 [IO.File]::WriteAllText($cfgPath,(@{extensionOrigin=$origin;token=$token;port=$Port}|ConvertTo-Json -Compress))
 [IO.File]::WriteAllText($manifestPath,(@{name='dev.housebot.kiosk_audio';description='Housebot kiosk-only audio bridge';path=$exe;type='stdio';allowed_origins=@($origin)}|ConvertTo-Json -Compress))
 New-Item -Path $key -Force | Out-Null
 Set-Item -Path $key -Value $manifestPath
 if((Get-Item -LiteralPath $key).GetValue('') -ne $manifestPath){throw 'Native registration did not verify'}
 [pscustomobject]@{registered=$true;profile=$profilePath;extension=$extensionDir;allowedOrigin=$origin;port=$Port;requiresExplicitActionClick=$true}
}catch{
 # Only rollback the exact files/key this workflow created; no recursive deletion.
 if(Test-Path -LiteralPath $key){if((Get-Item -LiteralPath $key).GetValue('') -eq $manifestPath){Remove-Item -LiteralPath $key}}
 foreach($item in @($manifestPath,$cfgPath)){if(Test-Path -LiteralPath $item -PathType Leaf){Remove-Item -LiteralPath $item}}
 throw
}finally{[Array]::Clear($secretBytes,0,$secretBytes.Length);$token=$null}
