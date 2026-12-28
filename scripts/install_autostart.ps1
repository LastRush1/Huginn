$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$RunScript = Join-Path $ProjectRoot "run.py"

if (-not (Test-Path $PythonW)) {
    throw "Не найден $PythonW. Сначала создайте виртуальное окружение .venv."
}

$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "Huginn.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonW
$Shortcut.Arguments = "`"$RunScript`""
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "Huginn - GitHub Trend Radar & AI Digest"
$Shortcut.Save()

Write-Host "Автозапуск установлен: $ShortcutPath"
