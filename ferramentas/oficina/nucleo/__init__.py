import sys
from pathlib import Path

_FERRAMENTAS = Path(__file__).resolve().parents[2]
for _p in (str(_FERRAMENTAS / "mcp"), str(_FERRAMENTAS / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
