"""Fonte única de movimento: o que `stage/timeline.ts` e a câmera calculam, lido por Node sem Remotion.

Sem Node ou sem `esbuild` devolve `None`, com aviso; quem chama usa o próprio cálculo aproximado.
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from core.utils import registrar_log

STUDIO = Path(__file__).resolve().parents[2] / "remotion_studio"
SCRIPT = STUDIO / "scripts" / "export_stage_telemetry.mjs"
TIMEOUT_SEC = 20


def available() -> bool:
    return bool(shutil.which("node")) and (STUDIO / "node_modules" / "esbuild").is_dir() and SCRIPT.is_file()


def export(scenes: Sequence[Dict[str, Any]], aspect: str = "9:16") -> Optional[List[Dict[str, Any]]]:
    """`scenes`: `{"stage", "duration", "words": [(palavra, segundo)]}`. Uma entrada de telemetria por cena."""
    if not scenes:
        return []
    if not available():
        registrar_log("[VideoFactory] Telemetria do palco indisponível (Node/esbuild ausente); usando o cálculo aproximado.")
        return None
    try:
        done = subprocess.run(
            ["node", str(SCRIPT)], input=json.dumps({"aspect": aspect, "scenes": list(scenes)}, ensure_ascii=False),
            cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_SEC, check=True,
        )
        return json.loads(done.stdout)["scenes"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        detail = str(getattr(exc, "stderr", "") or exc).strip()[-300:]
        registrar_log(f"[VideoFactory] Telemetria do palco falhou; usando o cálculo aproximado: {detail}")
        return None
