"""Camada web do estúdio: só ela precisa das dependências próprias (FastAPI/uvicorn) de `vendor/`."""

import sys

from local_modules.pixar_studio import MODULE_ROOT

# Vale só para o processo que importar a camada web. O `opentelemetry` vem do .venv, nunca de `vendor/`: é um pacote
# dividido entre pastas, e duas versões no mesmo processo quebram o import do FastAPI.
_VENDOR = str(MODULE_ROOT / "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)
