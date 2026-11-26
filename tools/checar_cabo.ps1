# Verifica se existe um cabo de audio virtual (VB-Cable / Voicemeeter) instalado.
$found = $false
try {
    $names = @()
    $names += (Get-CimInstance Win32_SoundDevice -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
    $names += (Get-PnpDevice -Class AudioEndpoint -ErrorAction SilentlyContinue | ForEach-Object { $_.FriendlyName })
    foreach ($n in $names) {
        if ($n -match 'VB-Audio|CABLE|VoiceMeeter') { $found = $true }
    }
} catch { }

if ($found) {
    Write-Host 'Cabo de audio virtual encontrado. Tudo certo.'
} else {
    Write-Host ''
    Write-Host '[!] Nao achei o VB-Cable (microfone virtual) neste PC.'
    Write-Host '    1) Baixe o "VBCABLE_Driver_Pack" gratuito em: https://vb-audio.com/Cable/'
    Write-Host '    2) Extraia, execute VBCABLE_Setup_x64.exe como Administrador e REINICIE o PC.'
    Write-Host '    (Se voce ja instalou, ignore este aviso.)'
    try { Start-Process 'https://vb-audio.com/Cable/' } catch { }
}
