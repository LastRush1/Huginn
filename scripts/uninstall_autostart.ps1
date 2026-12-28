$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "Huginn.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item $ShortcutPath -Force
    Write-Host "Автозапуск удалён: $ShortcutPath"
} else {
    Write-Host "Ярлык автозапуска не найден."
}
