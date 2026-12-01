# Gera os logos da estação "Lab Arthur" no formato que o U-Boot da box usa:
# BMP 24 bits sem compressão. bootlogo 1280x720 e fastbootlogo 246x257.
# Uso: pwsh -File gera_logo.ps1 <pasta_saida>
param([Parameter(Mandatory)][string]$Saida)
Add-Type -AssemblyName System.Drawing
New-Item -ItemType Directory -Force $Saida | Out-Null

$fundo   = [System.Drawing.Color]::FromArgb(255, 20, 23, 27)
$branco  = [System.Drawing.Color]::FromArgb(255, 236, 239, 242)
$acento  = [System.Drawing.Color]::FromArgb(255, 64, 196, 170)
$cinza   = [System.Drawing.Color]::FromArgb(255, 132, 142, 152)

function Desenha-Microscopio($g, [float]$cx, [float]$cy, [float]$s, [float]$traco) {
    # Microscópio em traço, centrado em (cx, cy), escala s (~altura total = 2*s)
    $p  = New-Object System.Drawing.Pen($branco, $traco)
    $p.StartCap = $p.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    $p.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    $pa = New-Object System.Drawing.Pen($acento, $traco)
    $pa.StartCap = $pa.EndCap = [System.Drawing.Drawing2D.LineCap]::Round

    # Coordenadas em unidades de s, com origem em (cx, cy)
    function P([float]$x, [float]$y) { [System.Drawing.PointF]::new($cx + $x*$s, $cy + $y*$s) }

    # Tubo: eixo da ocular (E) até a base do tubo (B), inclinado
    $E = @(-0.40, -0.92); $B = @(-0.02, 0.10)
    $dx = $B[0]-$E[0]; $dy = $B[1]-$E[1]; $L = [math]::Sqrt($dx*$dx + $dy*$dy)
    $ux = $dx/$L; $uy = $dy/$L          # direção do eixo (para baixo)
    $nx = $uy; $ny = -$ux               # perpendicular (para a direita/cima)
    $w = 0.15
    $tubo = @( (P ($E[0]+$nx*$w) ($E[1]+$ny*$w)), (P ($B[0]+$nx*$w) ($B[1]+$ny*$w)),
               (P ($B[0]-$nx*$w) ($B[1]-$ny*$w)), (P ($E[0]-$nx*$w) ($E[1]-$ny*$w)) )
    $g.DrawPolygon($p, [System.Drawing.PointF[]]$tubo)
    # Ocular (tampa mais larga) e objetiva (mais estreita, abaixo do tubo)
    $we = $w + 0.07
    $g.DrawLine($p, (P ($E[0]+$nx*$we) ($E[1]+$ny*$we)), (P ($E[0]-$nx*$we) ($E[1]-$ny*$we)))
    $O = @(($B[0]+$ux*0.16), ($B[1]+$uy*0.16)); $wo = 0.07
    $obj = @( (P ($B[0]+$nx*$wo) ($B[1]+$ny*$wo)), (P ($O[0]+$nx*$wo) ($O[1]+$ny*$wo)),
              (P ($O[0]-$nx*$wo) ($O[1]-$ny*$wo)), (P ($B[0]-$nx*$wo) ($B[1]-$ny*$wo)) )
    $g.DrawPolygon($p, [System.Drawing.PointF[]]$obj)

    # Braço: sai da base e segura o tubo pelo meio, pelo lado de trás
    $M = @((($E[0]+$B[0])/2 + $nx*$w), (($E[1]+$B[1])/2 + $ny*$w))
    $g.DrawBezier($p, (P 0.42 0.95), (P 0.42 0.45), (P 0.62 -0.05), (P $M[0] $M[1]))

    # Base e platina (presa ao braço)
    $g.DrawLine($p, (P -0.80 0.95), (P 0.70 0.95))
    $g.DrawLine($p, (P -0.50 0.42), (P 0.44 0.42))

    # Lâmina com a amostra (acento), logo abaixo da objetiva
    $g.DrawLine($pa, (P ($O[0]-0.20) 0.34), (P ($O[0]+0.20) 0.34))
    $p.Dispose(); $pa.Dispose()
}

function Salva-Bmp24($bmp, [string]$caminho) {
    $b24 = New-Object System.Drawing.Bitmap($bmp.Width, $bmp.Height, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
    $g = [System.Drawing.Graphics]::FromImage($b24); $g.DrawImage($bmp, 0, 0, $bmp.Width, $bmp.Height); $g.Dispose()
    $b24.Save($caminho, [System.Drawing.Imaging.ImageFormat]::Bmp)
    $b24.Save([IO.Path]::ChangeExtension($caminho, '.png'), [System.Drawing.Imaging.ImageFormat]::Png)
    $b24.Dispose()
}

function Texto-Centralizado($g, [string]$t, $fonte, $cor, [float]$cx, [float]$y, [float]$espaco = 0) {
    $br = New-Object System.Drawing.SolidBrush($cor)
    if ($espaco -eq 0) {
        $tam = $g.MeasureString($t, $fonte)
        $g.DrawString($t, $fonte, $br, $cx - $tam.Width / 2, $y)
    } else {
        # letras espaçadas
        $larg = 0; foreach ($c in $t.ToCharArray()) { $larg += $g.MeasureString([string]$c, $fonte, 1000, [System.Drawing.StringFormat]::GenericTypographic).Width + $espaco }
        $x = $cx - ($larg - $espaco) / 2
        foreach ($c in $t.ToCharArray()) {
            $g.DrawString([string]$c, $fonte, $br, $x, $y, [System.Drawing.StringFormat]::GenericTypographic)
            $x += $g.MeasureString([string]$c, $fonte, 1000, [System.Drawing.StringFormat]::GenericTypographic).Width + $espaco
        }
    }
    $br.Dispose()
}

# ---------- bootlogo 1280x720 ----------
$bmp = New-Object System.Drawing.Bitmap(1280, 720)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear($fundo)
# círculo de "campo de visão" ao redor do microscópio
$pc = New-Object System.Drawing.Pen($cinza, 3); $g.DrawEllipse($pc, 640 - 150, 285 - 150, 300, 300); $pc.Dispose()
Desenha-Microscopio $g 650 285 105 9
$fTit = New-Object System.Drawing.Font('Segoe UI Semibold', 54, [System.Drawing.FontStyle]::Regular, [System.Drawing.GraphicsUnit]::Pixel)
$fSub = New-Object System.Drawing.Font('Segoe UI', 22, [System.Drawing.FontStyle]::Regular, [System.Drawing.GraphicsUnit]::Pixel)
Texto-Centralizado $g 'LAB ARTHUR' $fTit $branco 640 470 10
Texto-Centralizado $g 'ESTAÇÃO DE MICROSCÓPIO' $fSub $acento 640 548 6
$g.Dispose()
Salva-Bmp24 $bmp (Join-Path $Saida 'bootlogo.bmp'); $bmp.Dispose()

# ---------- fastbootlogo 246x257 ----------
$bmp = New-Object System.Drawing.Bitmap(246, 257)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear($fundo)
Desenha-Microscopio $g 128 100 62 5
$fFb = New-Object System.Drawing.Font('Segoe UI Semibold', 22, [System.Drawing.FontStyle]::Regular, [System.Drawing.GraphicsUnit]::Pixel)
Texto-Centralizado $g 'FASTBOOT' $fFb $acento 123 205 3
$g.Dispose()
Salva-Bmp24 $bmp (Join-Path $Saida 'fastbootlogo.bmp'); $bmp.Dispose()
"ok"
