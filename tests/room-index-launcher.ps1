$ErrorActionPreference='Stop'
$src=Get-Content (Join-Path $PSScriptRoot '../modules/mapping/room-capture-index/start-index.ps1') -Raw
$from=$src.IndexOf('function NativeArgs');$to=$src.IndexOf('$stamp=',$from);if($from -lt 0 -or $to -le $from){throw 'anchor'}
$binding=[scriptblock]::Create($src.Substring($from,$to-$from))
$root=Join-Path ([IO.Path]::GetTempPath()) ('generated index '+[guid]::NewGuid())
try{
 New-Item -ItemType Directory -Path $root|Out-Null
 $index=$null; . $binding
 if($visual.Count -or $joint.Count -or $acoustic.Count){throw 'first install'}
 $model=Join-Path $root 'model with spaces'; New-Item -ItemType Directory $model|Out-Null
 $transform=Join-Path $root 'transform.json';$colmap=Join-Path $root 'colmap.exe';$vocab=Join-Path $root 'vocab.bin';$reference=Join-Path $root 'pulse.wav'
 foreach($f in @($transform,$colmap,$vocab,$reference)){Set-Content -LiteralPath $f 'generated fixture' -Encoding utf8NoBOM}
 $index=[pscustomobject]@{model=$model;transform=$transform;colmap=$colmap;vocab=$vocab;reference=$reference;referenceSha256=(Get-FileHash -LiteralPath $reference).Hash.ToLowerInvariant()}; . $binding
 if($visual.Count-ne 4 -or $joint.Count-ne 8 -or $acoustic.Count-ne 4){throw 'qualified args'}
 $arg=NativeArgs $visual;if(!$arg.Contains([string][char]34+$model+[string][char]34)){throw 'path quoting'}
 Set-Content -LiteralPath $reference 'changed' -Encoding utf8NoBOM; . $binding
 if($acoustic.Count -ne 0 -or $joint.Count-ne 8){throw 'changed acoustic should not block visual'}
 'PASS launcher first install and independent configured visual/joint/acoustic paths, whitespace quoting, acoustic identity mismatch does not block visual'
}finally{if((Resolve-Path -LiteralPath $root).Path -eq $root -and $root.StartsWith([IO.Path]::GetTempPath())){Remove-Item -LiteralPath $root -Recurse -Force}}

