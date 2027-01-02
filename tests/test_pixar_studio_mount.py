"""Rota nativa `/pixar-studio` no servidor do Growth Engine."""

import json
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from core import pixar_studio_mount as mount
from core.web_server import GrowthEngineHandler

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "local_modules" / "pixar_studio" / "vendor"


class _QuietHandler(GrowthEngineHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def base_url(monkeypatch):
    monkeypatch.setattr(mount, "_app", None)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _get(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_importar_o_servidor_nao_carrega_o_estudio():
    code = ("import sys, threading; import core.web_server; "
            "assert not [m for m in sys.modules if m.startswith(('local_modules', 'fastapi'))]; "
            "assert not any('pixar_studio' in p for p in sys.path); assert threading.active_count() == 1")
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_sem_dependencias_responde_503_e_o_resto_segue(base_url, monkeypatch):
    def missing():
        raise ModuleNotFoundError("No module named 'fastapi'")

    monkeypatch.setattr(mount, "_build_app", missing)
    status, body = _get(f"{base_url}/pixar-studio/api/personas")
    assert status == 503 and mount.INSTALL_HINT in json.loads(body)["error"]
    assert _get(f"{base_url}/index.html")[0] == 200


@pytest.mark.skipif(not VENDOR.is_dir(), reason="dependências do estúdio não instaladas (vendor/)")
def test_estudio_responde_na_mesma_instancia(base_url, monkeypatch):
    def isolated():
        from local_modules.pixar_studio.web.router import create_app
        from local_modules.pixar_studio.core import model_hub
        from local_modules.pixar_studio.core.download_manager import DownloadManager
        from local_modules.pixar_studio.core.studio import Studio

        studio = Studio()
        # sem trabalhadores em thread: o teste não pode retomar downloads reais da máquina
        downloads = DownloadManager(model_hub.Hub(studio.settings, Path(studio.library.config_dir)), inline=True)
        return create_app(studio, inline_jobs=True, downloads=downloads)

    monkeypatch.setattr(mount, "_build_app", isolated)
    status, body = _get(f"{base_url}/pixar-studio/")
    assert status == 200 and b"Pixar Studio" in body
    status, body = _get(f"{base_url}/pixar-studio/api/personas")
    assert status == 200 and "exemplo" in [p["id"] for p in json.loads(body)]
    assert _get(f"{base_url}/pixar-studio/static/app.js")[0] == 200
    assert _get(f"{base_url}/pixar-studio/api/personas", Host="evil.example")[0] == 403
