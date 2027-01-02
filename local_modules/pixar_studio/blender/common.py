"""Utilidades dos scripts que rodam dentro do Blender. Só `bpy` e biblioteca padrão.

O Python do Blender (3.13) não pode importar o pacote do estúdio: o `vendor/` foi compilado para outro Python.
"""

import json
import sys
from pathlib import Path


def read_job():
    """Lê o JSON passado em `-- --job <arquivo>`."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--job" not in argv:
        return {}
    return json.loads(Path(argv[argv.index("--job") + 1]).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
