"""Limpa as texturas e os sprites gerados pelo ComfyUI (`assets/generated/textures/`).

Uso, na raiz do projeto: `python scripts/clean_generated_assets.py [--dry-run] [--max-mb 300]`.

Arquivo órfão (imagem sem registro ou registro sem imagem) sempre sai. Sem `--max-mb`, sai todo rascunho; com ele, só
os rascunhos mais antigos, até a pasta caber no teto. `status: approved` no registro nunca é apagado.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.video_factory.comfy_assets import textures_dir  # noqa: E402


def plan(folder: Path, max_mb: Optional[float] = None) -> List[Path]:
    """Arquivos a apagar."""
    if not folder.is_dir():
        return []
    files = [f for f in folder.iterdir() if f.is_file()]
    doomed: List[Path] = []
    drafts = []
    kept_bytes = 0
    for stem in sorted({f.stem for f in files}):
        group = [f for f in files if f.stem == stem]
        size = sum(f.stat().st_size for f in group)
        names = {f.suffix for f in group}
        if not {".png", ".json"} <= names:
            # Registro aprovado sem a imagem fica: pode ser restauração pela metade.
            if not any(f.suffix == ".json" and _status(f) == "approved" for f in group):
                doomed += group
            continue
        meta = folder / f"{stem}.json"
        kept_bytes += size
        # Registro ilegível conta como aprovado: na dúvida, não se apaga.
        if _status(meta) == "draft":
            drafts.append((meta.stat().st_mtime, stem, group, size))
    for _, _, group, size in sorted(drafts, key=lambda d: d[:2]):
        if max_mb is not None and kept_bytes <= max_mb * 1024 * 1024:
            break
        doomed += group
        kept_bytes -= size
    return doomed


def _status(meta: Path) -> str:
    try:
        return "draft" if json.loads(meta.read_text(encoding="utf-8"))["status"] == "draft" else "approved"
    except (OSError, ValueError, KeyError, TypeError):
        return "approved"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="só lista o que sairia")
    parser.add_argument("--max-mb", type=float, help="teto da pasta; apaga os rascunhos mais antigos até caber")
    args = parser.parse_args(argv)
    doomed = plan(textures_dir(), args.max_mb)
    total = sum(f.stat().st_size for f in doomed)
    for path in doomed:
        print(f"{'sairia' if args.dry_run else 'apagado'}: {path.name}")
        if not args.dry_run:
            path.unlink(missing_ok=True)
    print(f"{len(doomed)} arquivo(s), {total / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
