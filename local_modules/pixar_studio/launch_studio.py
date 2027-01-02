"""Utilitário opcional. O ponto oficial é o próprio Growth Engine (`iniciar_growth_engine.bat`),
que já serve o estúdio em http://127.0.0.1:4174/pixar-studio/.

    python local_modules/pixar_studio/launch_studio.py               # só o estúdio (porta 8190)
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from local_modules.pixar_studio.web.router import create_app  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--standalone", action="store_true", help="aceito por compatibilidade; é o único modo")
    parser.add_argument("--port", type=int, default=8190)
    args = parser.parse_args(argv)

    import uvicorn

    print(f"Pixar Studio: http://127.0.0.1:{args.port}/")
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
