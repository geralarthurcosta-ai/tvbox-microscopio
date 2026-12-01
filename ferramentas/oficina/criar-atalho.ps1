$ErrorActionPreference = "Stop"
$oficina = $PSScriptRoot
$pythonw = Join-Path $oficina ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Falta $pythonw (rode 'uv sync' em $oficina)" }
$destino = Join-Path ([Environment]::GetFolderPath("Desktop")) "Oficina.lnk"
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut($destino)
$atalho.TargetPath = $pythonw
$atalho.Arguments = "janela_app.py"
$atalho.WorkingDirectory = $oficina
$atalho.IconLocation = (Join-Path $oficina "icone.ico") + ",0"
$atalho.Description = "Oficina: aumento de resolucao das fotos do microscopio"
$atalho.Save()
Write-Output "Atalho criado: $destino"
