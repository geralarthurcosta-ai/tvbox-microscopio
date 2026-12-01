import json
import shutil
import subprocess
import time
from pathlib import Path

import placas

IMAGEM = "imagem.png"
RESERVA = Path.home() / ".local" / "bin" / "claude.exe"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROMPT = (
    f"A imagem {IMAGEM}, nesta pasta, é uma foto de microscópio de um componente eletrônico numa placa. "
    "Leia a marcação impressa no componente. A imagem pode estar girada: leia o texto na orientação certa. "
    "Transcreva cada linha exatamente como está impressa, sem completar o que estiver cortado ou ilegível. "
    "Para cada linha, diga a certeza (alta, media ou baixa) e, em poucas palavras, quais caracteres são duvidosos "
    "(por exemplo, \"O ou 0; G ou C\"). "
    "Responda só com um objeto JSON, sem texto fora dele: "
    '{"linhas": [{"texto": "...", "certeza": "alta|media|baixa", "duvidosos": "..."}], '
    '"componente": "o que a peça provavelmente é, se der para dizer", "observacoes": "..."}. '
    f"São no máximo {placas.LINHAS_MAX} linhas, cada uma com no máximo {placas.TEXTO_MAX} caracteres."
)
OPCOES = ["--output-format", "json", "--tools", "Read", "--allowedTools", "Read", "--setting-sources", "",
          "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"]


class AnaliseErro(Exception):
    pass


def extrai_json(texto):
    decodificador = json.JSONDecoder()
    for i, ch in enumerate(texto):
        if ch != "{":
            continue
        try:
            obj, _ = decodificador.raw_decode(texto, i)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    raise AnaliseErro("a resposta do Claude não trouxe a leitura em JSON")


class Claude:
    def __init__(self, comando=None, timeout=180):
        self.comando = comando
        self.timeout = timeout

    def _comando(self):
        if self.comando:
            return list(self.comando)
        achado = shutil.which("claude") or (str(RESERVA) if RESERVA.exists() else None)
        return [achado] if achado else None

    def disponivel(self):
        cmd = self._comando()
        return bool(cmd) and Path(cmd[0]).exists()

    def le(self, pasta):
        cmd = self._comando()
        if not cmd or not Path(cmd[0]).exists():
            raise AnaliseErro("Claude Code não encontrado no PC")
        try:
            r = subprocess.run(cmd + ["-p", PROMPT] + OPCOES, cwd=str(pasta), capture_output=True,
                               timeout=self.timeout, creationflags=SEM_JANELA, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise AnaliseErro(f"o Claude passou do tempo ({self.timeout:.0f} s)") from None
        except OSError as e:
            raise AnaliseErro(f"o Claude não abriu ({e.strerror or e})") from None
        try:
            saida = json.loads(r.stdout.decode("utf-8", errors="replace"))
        except ValueError:
            raise AnaliseErro(f"o Claude saiu com código {r.returncode} sem resposta") from None
        if saida.get("is_error") or r.returncode != 0:
            raise AnaliseErro(f"Claude: {' '.join(str(saida.get('result', '')).split())[:80] or 'erro'}")
        leitura = extrai_json(str(saida.get("result", "")))
        uso = saida.get("usage") or {}
        registro = {**leitura, "tipo": "analise",
                    "modelo": next(iter(saida.get("modelUsage") or {}), ""),
                    "segundos": round(saida.get("duration_ms", 0) / 1000, 1),
                    "tokens_entrada": sum(int(uso.get(k, 0)) for k in
                                          ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
                    "tokens_saida": int(uso.get("output_tokens", 0)),
                    "custo_usd": float(saida.get("total_cost_usd", 0.0)),
                    "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
        try:
            return {**placas.valida_analise(registro), "tipo": "analise"}
        except ValueError as e:
            raise AnaliseErro(f"leitura fora do formato ({e})") from None
