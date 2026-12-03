# Copies the latest Aasha Signals code from GitHub into this folder before the app starts,
# so the desktop app always matches the online link. Your data\ and results\ folders are not touched.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$zip = Join-Path $env:TEMP "aasha_main.zip"
$out = Join-Path $env:TEMP "aasha_main"
try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 `
        -Uri "https://github.com/ramidiassociates-coder/momentum-scanner/archive/refs/heads/main.zip" -OutFile $zip
    if (Test-Path $out) { Remove-Item $out -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $out -Force
    $src = Get-ChildItem $out | Select-Object -First 1
    $keep = @("launch.bat", "update.ps1")
    $types = @(".py", ".txt", ".md", ".csv", ".bat", ".sh")
    Get-ChildItem $src.FullName -File | Where-Object { ($types -contains $_.Extension) -and -not ($keep -contains $_.Name) } |
        Copy-Item -Destination $here -Force
    foreach ($d in "assets", ".streamlit", ".github") {
        if (Test-Path (Join-Path $src.FullName $d)) { Copy-Item (Join-Path $src.FullName $d) $here -Recurse -Force }
    }
    Write-Host "Aasha Signals updated to the latest version."
} catch {
    Write-Host "Could not update (no internet?). Starting the version already on this PC."
}
