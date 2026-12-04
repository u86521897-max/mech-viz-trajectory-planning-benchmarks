param([switch]$Once)
$ErrorActionPreference='Stop'
$t=$PSScriptRoot
$output='C:/path/to/benchmark-work/Mech-Viz_臂型轨迹方案总表_仿真结果版.xlsx'
$staged=Join-Path $t 'simulation-staged.xlsx'
$results=Join-Path $t 'all-trajectory-simulation.jsonl'
$node='C:/path/to/codex-runtime/dependencies/node/bin/node.exe'
$py='C:/path/to/codex-runtime/dependencies/python/python.exe'
$formatter='C:/path/to/spreadsheet-skill/container_tools/set_default_font.py'
$formulas='C:/path/to/spreadsheet-skill/container_tools/check_formulas.py'
$last=-1
do {
 $count=if(Test-Path -LiteralPath $results){@(Get-Content -LiteralPath $results).Count}else{0}
  $runnerId=[int](Get-Content -LiteralPath (Join-Path $t 'simulation-runner.pid') -Raw)
 $runner=Get-Process -Id $runnerId -ErrorAction SilentlyContinue
 if($count -gt 0 -and ($last -lt 0 -or $count-$last -ge 50 -or (-not $runner -and $count -ne $last))){
  try {
   & $node (Join-Path $t 'build-simulation-report.mjs')
   if($LASTEXITCODE -ne 0){throw 'Workbook build failed'}
   & $py -c "import os,runpy,sys; os.fchmod=lambda fd,mode:None; sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')" $formatter $staged --font 'Microsoft YaHei' --middle --print-output '臂型轨迹台账'
   if($LASTEXITCODE -ne 0){throw 'Workbook formatting failed'}
   & $py $formulas $staged
   if($LASTEXITCODE -ne 0){throw 'Workbook verification failed'}
   $tempOutput=$output+'.pending'
   Copy-Item -LiteralPath $staged -Destination $tempOutput -Force
      try {[IO.File]::Move($tempOutput,$output,$true)}
   catch [System.IO.IOException] {
    [IO.File]::Move($tempOutput,$output.Replace('_仿真结果版.xlsx','_仿真结果快照.xlsx'),$true)
   }
   $last=$count
   "PUBLISHED $last $(Get-Date -Format 'HH:mm:ss')"
  }catch{ "REPORT RETRY $($_.Exception.Message)" }
 }
 if($Once){break}
 if(-not $runner -and $last -eq $count){break}
 Start-Sleep -Seconds 15
}while($true)