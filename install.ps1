# Instalador de 1 linha do Voz Dublador (repositorio publico).
# No PowerShell:
#   irm https://raw.githubusercontent.com/EPLS21/voz-dublador/main/install.ps1 | iex
$ErrorActionPreference = 'Stop'
$repo = 'EPLS21/voz-dublador'
$dest = Join-Path $env:LOCALAPPDATA 'VozDublador'

Write-Host '== Voz Dublador: baixando e instalando =='
$zip = Join-Path $env:TEMP 'voz-dublador.zip'
$tmp = Join-Path $env:TEMP 'voz-dublador-extract'
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
} catch {
    Write-Host 'Nao consegui baixar. Baixe o ZIP manualmente em https://github.com/' $repo
    exit 1
}
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive $zip -DestinationPath $tmp -Force
$src = Get-ChildItem $tmp -Directory | Select-Object -First 1
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item (Join-Path $src.FullName '*') $dest -Recurse -Force
Remove-Item $zip -Force -ErrorAction SilentlyContinue
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Arquivos em: $dest"
& cmd.exe /c "`"$dest\INSTALAR.bat`""
