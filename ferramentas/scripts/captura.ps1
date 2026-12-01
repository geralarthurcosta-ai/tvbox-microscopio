# Pede um quadro do microscópio à estação e traz para o PC (base da fase 5, integração com o Claude).
# Não entra na galeria nem exige placa aberta.
# Exemplos:
#   .\captura.ps1                 (como está na tela: zoom + brilho)
#   .\captura.ps1 -Inteira        (quadro cru 640x480 da câmera)
#   .\captura.ps1 -Nome jfl-prog  (nome do arquivo em dados\capturas)
param([switch]$Inteira, [string]$Nome = "")
$ErrorActionPreference = "Stop"
$adb = Join-Path $PSScriptRoot "..\platform-tools\adb.exe"
$pasta = Join-Path $PSScriptRoot "..\..\dados\capturas"
New-Item -ItemType Directory -Force $pasta | Out-Null

$antes = "$(& $adb shell "stat -c %y /run/captura.png 2>/dev/null")".Trim()
$modo = if ($Inteira) { "inteira" } else { "tela" }
& $adb shell "echo 'captura $modo' > /run/estacao.cmd"

# Espera o arquivo novo (a troca é atômica na box)
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 200
    $agora = "$(& $adb shell "stat -c %y /run/captura.png 2>/dev/null")".Trim()
    if ($agora -and $agora -ne $antes) { $ok = $true; break }
}
if (-not $ok) { Write-Error "A estação não gerou a captura (sem câmera?)" }

if (-not $Nome) { $Nome = Get-Date -Format "yyyyMMdd-HHmmss" }
$destino = Join-Path $pasta "$Nome.png"
& $adb pull /run/captura.png $destino | Out-Null
(Resolve-Path $destino).Path
