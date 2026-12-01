# Print da tela da estação (vídeo + interface, como a pessoa vê) para o PC.
# Serve para conferir os layouts (por exemplo, com o monitor em pé).
# Exemplos:
#   .\captura_tela.ps1                  (dados\capturas\tela-<data>.png)
#   .\captura_tela.ps1 -Nome menu-em-pe (dados\capturas\menu-em-pe.png)
param([string]$Nome = "")
$ErrorActionPreference = "Stop"
$adb = Join-Path $PSScriptRoot "..\platform-tools\adb.exe"
$pasta = Join-Path $PSScriptRoot "..\..\dados\capturas"
New-Item -ItemType Directory -Force $pasta | Out-Null

$antes = "$(& $adb shell "stat -c %y /run/tela.png 2>/dev/null")".Trim()
& $adb shell "echo captura_tela > /run/estacao.cmd"

# Espera o arquivo novo (a troca é atômica na box)
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 200
    $agora = "$(& $adb shell "stat -c %y /run/tela.png 2>/dev/null")".Trim()
    if ($agora -and $agora -ne $antes) { $ok = $true; break }
}
if (-not $ok) { Write-Error "A estação não gerou o print" }

if (-not $Nome) { $Nome = "tela-" + (Get-Date -Format "yyyyMMdd-HHmmss") }
$destino = Join-Path $pasta "$Nome.png"
& $adb pull /run/tela.png $destino | Out-Null
(Resolve-Path $destino).Path
