# Envia um comando para a estação de microscópio pelo ADB.
# Exemplos:
#   .\estacao_cmd.ps1 foto
#   .\estacao_cmd.ps1 placa fonte-atx-01
#   .\estacao_cmd.ps1 texto "Foque no C12"
#   .\estacao_cmd.ps1 hora            (acerta o relógio da box com a hora do PC)
#   .\estacao_cmd.ps1 estado          (mostra o estado atual em JSON)
param([Parameter(Mandatory)][string]$Comando, [string]$Arg = "")
$adb = Join-Path $PSScriptRoot "..\platform-tools\adb.exe"
if ($Comando -eq "estado") { & $adb shell "cat /run/estacao.estado"; exit }
if ($Comando -eq "hora") { $Arg = [string][DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
$linha = ("$Comando $Arg").Trim() -replace "'", ""
& $adb shell "echo '$linha' > /run/estacao.cmd"
