# Converte um device tree binário (.dtb) em texto no formato .dts.
# Feito à mão, sem dependências, para não precisar rodar ferramenta de terceiros sobre um arquivo vindo da box.
# Uso: pwsh -File dtb2dts.ps1 entrada.dtb saida.dts
param([Parameter(Mandatory)][string]$Entrada, [Parameter(Mandatory)][string]$Saida)

$b = [IO.File]::ReadAllBytes((Resolve-Path $Entrada))
function U32([int]$o) { return [uint32](([uint32]$b[$o] -shl 24) -bor ([uint32]$b[$o+1] -shl 16) -bor ([uint32]$b[$o+2] -shl 8) -bor [uint32]$b[$o+3]) }
function CStr([int]$o) { $e = $o; while ($b[$e] -ne 0) { $e++ }; return @([Text.Encoding]::ASCII.GetString($b, $o, $e - $o), $e) }

# 3490578157 = 0xd00dfeed (o literal hex viraria Int32 negativo no PowerShell)
if ((U32 0) -ne [uint32]3490578157) { throw "Não é um DTB (magic inválido)" }
$offStruct = U32 8; $offStrings = U32 12; $versao = U32 20

function FormataValor([int]$o, [int]$len) {
  if ($len -eq 0) { return $null }
  $d = $b[$o..($o + $len - 1)]
  # Lista de strings: termina em 0, só caracteres imprimíveis, sem strings vazias
  if ($d[-1] -eq 0) {
    $ok = $true; $prev0 = $true
    foreach ($c in $d) {
      if ($c -eq 0) { if ($prev0) { $ok = $false; break }; $prev0 = $true }
      elseif ($c -ge 0x20 -and $c -lt 0x7f) { $prev0 = $false }
      else { $ok = $false; break }
    }
    if ($ok) {
      $s = [Text.Encoding]::ASCII.GetString($d, 0, $len - 1) -split "`0"
      return ($s | ForEach-Object { '"' + ($_ -replace '\\','\\' -replace '"','\"') + '"' }) -join ', '
    }
  }
  if ($len % 4 -eq 0) {
    $cells = for ($i = 0; $i -lt $len; $i += 4) { '0x{0:x}' -f (U32 ($o + $i)) }
    return '<' + ($cells -join ' ') + '>'
  }
  return '[' + (($d | ForEach-Object { '{0:x2}' -f $_ }) -join ' ') + ']'
}

$sb = [Text.StringBuilder]::new()
[void]$sb.AppendLine("/dts-v1/;")
[void]$sb.AppendLine("// Gerado a partir de $([IO.Path]::GetFileName($Entrada)) (versão DTB $versao)")
$p = $offStruct; $nivel = 0
while ($true) {
  $tok = U32 $p; $p += 4
  switch ($tok) {
    1 { $r = CStr $p; $nome = $r[0]; $p = ($r[1] + 4) -band -bnot 3
        if ($nome -eq '') { $nome = '/' }
        [void]$sb.AppendLine(('    ' * $nivel) + "$nome {"); $nivel++ }
    2 { $nivel--; [void]$sb.AppendLine(('    ' * $nivel) + "};") }
    3 { $len = [int](U32 $p); $nameoff = [int](U32 ($p + 4)); $p += 8
        $pn = (CStr ($offStrings + $nameoff))[0]
        $v = FormataValor $p $len
        $linha = ('    ' * $nivel) + $pn + ($(if ($null -ne $v) { " = $v" } else { '' })) + ';'
        [void]$sb.AppendLine($linha)
        $p = ($p + $len + 3) -band -bnot 3 }
    4 { }
    9 { break }
    default { throw ("Token inesperado 0x{0:x} no offset {1}" -f $tok, ($p - 4)) }
  }
  if ($tok -eq 9) { break }
}
[IO.File]::WriteAllText($Saida, $sb.ToString())
"OK: $Saida"
