# Cria o atalho "Voz Dublador" na Area de Trabalho (somente ASCII para funcionar em qualquer Windows).
$ErrorActionPreference = 'Stop'
try {
    $root = Split-Path -Parent $PSScriptRoot
    $desktop = [Environment]::GetFolderPath('Desktop')
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $desktop 'Voz Dublador.lnk'))
    $lnk.TargetPath = (Join-Path $root 'INICIAR.bat')
    $lnk.WorkingDirectory = $root
    $lnk.WindowStyle = 7
    $ico = Join-Path $root 'assets\icon.ico'
    if (Test-Path $ico) { $lnk.IconLocation = $ico }
    $lnk.Description = 'Voz Dublador - voz de dublador em tempo real'
    $lnk.Save()
    Write-Host 'Atalho criado na Area de Trabalho.'
} catch {
    Write-Host 'Nao consegui criar o atalho (sem problema, use o INICIAR.bat).'
}
