# Creates a "Momentum Scanner" icon on your Windows desktop.
# Run: right-click > Run with PowerShell   (or: powershell -ExecutionPolicy Bypass -File install_desktop_icon.ps1)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath("Desktop")
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path $desktop "Momentum Scanner.lnk"))
$lnk.TargetPath = Join-Path $here "launch.bat"
$lnk.WorkingDirectory = $here
$lnk.IconLocation = (Join-Path $here "assets\icon.ico") + ",0"
$lnk.WindowStyle = 7   # start minimized
$lnk.Description = "India Momentum Scanner"
$lnk.Save()
Write-Host "Desktop icon created: Momentum Scanner"
