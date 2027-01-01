"""Benchmark do palco em `swangle` (sem GPU): falha se algum estilo de referência passar de 350 ms/quadro.

Uso, na raiz do projeto: `python scripts/benchmark_swangle.py [--frames 45] [--styles ps2 ps1 minecraft]`.
Saída 0 = dentro do orçamento; 1 = estourou ou não mediu.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from handling_demo import PLACES, ROOT, demo_props  # noqa: E402

BUDGET_MS = 350.0
STYLES = ("ps2", "ps1", "minecraft")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=45)
    parser.add_argument("--styles", nargs="+", default=list(STYLES))
    args = parser.parse_args()
    node = shutil.which("node")
    if not node:
        print("node não encontrado no PATH")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        runs = [f"{style}_{place}" for style in args.styles for place in PLACES]
        for run in runs:
            style, place = run.rsplit("_", 1)
            path = Path(tmp) / f"{run}.json"
            path.write_text(json.dumps(demo_props(style, narrations=PLACES[place]), ensure_ascii=False), encoding="utf-8")
            files.append(str(path))
        done = subprocess.run(
            [node, "scripts/benchmark_frames.mjs", str(args.frames), "swangle", *files],
            cwd=ROOT / "remotion_studio", capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    results = {}
    for line in done.stdout.splitlines():
        if line.startswith('{"file"'):
            row = json.loads(line)
            results[row["file"]] = row["msPerFrame"]
    failed = done.returncode != 0
    for run in runs:
        value = results.get(run)
        ok = value is not None and value <= BUDGET_MS
        failed = failed or not ok
        print(f"{run:24s} {'sem medida' if value is None else f'{value:6.1f} ms/quadro'}  {'OK' if ok else 'FALHOU'} (teto {BUDGET_MS:.0f})")
    if done.returncode != 0:
        print(done.stderr[-2000:])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
