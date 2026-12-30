# Usage: capture.ps1 -Out <folder> [-Cases 0,1,...]   Runs one case at a time so captures do not disturb each other.
param([string]$Out, [int[]]$Cases = (0..6))
$root = $PSScriptRoot
$csvDir = "$root\Saved\Profiling\CSV"
New-Item -ItemType Directory -Force $Out | Out-Null
foreach ($n in $Cases) {
    $before = @(Get-ChildItem $csvDir -Filter *.csv -ErrorAction SilentlyContinue | ForEach-Object Name)
    $p = Start-Process 'C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe' -PassThru -ArgumentList "`"$root\PerfLab.uproject`" /Engine/Maps/Entry?game=/Script/PerfLab.LabGameMode -game -RenderOffscreen -ResX=1280 -ResY=720 -ForceRes -NoVSync -NoSound -unattended -nosplash -csvGpuStats -ExitAfterCsvProfiling -LabCase=$n -abslog=`"$root\Saved\Logs\case$n.log`""
    if (-not $p.WaitForExit(150000)) { Stop-Process -Id $p.Id -Force; "case $n stopped after 150s"; continue }
    $f = Get-ChildItem $csvDir -Filter *.csv | Where-Object { $before -notcontains $_.Name } | Select-Object -First 1
    if ($f) { Copy-Item $f.FullName "$Out\case$n.csv" -Force; "case $n ok" } else { "case $n produced no csv (exit $($p.ExitCode))" }
}
