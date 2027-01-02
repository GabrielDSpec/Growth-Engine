"""Estúdio local de personagens 3D estilizados (módulo isolado, fora do Git)."""

import sys
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parent
# Dependências próprias (FastAPI/uvicorn). Vão na frente: o venv do Growth Engine tem um opentelemetry
# antigo que quebra o import do FastAPI. Vale só para o processo que importar o estúdio.
_VENDOR = str(MODULE_ROOT / "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)
