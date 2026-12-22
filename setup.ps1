# One-time setup: creates a private Python environment and a desktop + Start menu shortcut.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $env:LOCALAPPDATA "BipoConverter\venv"
if (-not (Test-Path "$venv\Scripts\pythonw.exe")) {
    Write-Host "Creating environment..."
    python -m venv $venv
}
& "$venv\Scripts\python.exe" -m pip install -q --upgrade pip
& "$venv\Scripts\python.exe" -m pip install -q -r (Join-Path $here "requirements.txt")
& "$venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'$here'); from PySide6.QtWidgets import QApplication; a=QApplication([]); import app; app.make_logo_pixmap(256).save(r'$here\assets\icon.ico','ICO')"

$shell = New-Object -ComObject WScript.Shell
$targets = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Bipo Converter.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Bipo Converter.lnk")
)
foreach ($lnkPath in $targets) {
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath = "$venv\Scripts\pythonw.exe"
    $lnk.Arguments = "`"$here\app.py`""
    $lnk.WorkingDirectory = $here
    $lnk.IconLocation = "$here\assets\icon.ico"
    $lnk.Description = "Bipo Converter"
    $lnk.Save()
}
Write-Host "Done! Launch 'Bipo Converter' from your desktop or Start menu."
