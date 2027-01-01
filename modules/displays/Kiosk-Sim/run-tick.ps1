# Optional isolated Task Scheduler entry point. No install or schedule here.
# Invoke in its own hidden powershell process after owner-approved benchmark.
param([Parameter(Mandatory=$true)][string]$Python)
$ErrorActionPreference='Stop'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:NUMEXPR_NUM_THREADS='1'
$script=Join-Path $PSScriptRoot 'producer.py'
$p=Start-Process -FilePath $Python -ArgumentList @('"' + $script + '"','tick','--threads','2') -WindowStyle Hidden -PassThru
try {$p.PriorityClass='BelowNormal'} catch {Write-Warning 'Could not set worker priority; inspect before enabling schedule.'}
$p.WaitForExit()
exit $p.ExitCode
