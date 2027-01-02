"""Monta o Pixar Studio (`local_modules/pixar_studio`) em `/pixar-studio` no servidor do Growth Engine.

Só stdlib aqui: o estúdio é importado no primeiro pedido à rota, nunca no boot nem nos imports.
"""

import json
import threading
from urllib.parse import urlsplit

from core.utils import registrar_log

PREFIX = "/pixar-studio"
INSTALL_HINT = ("pip install --no-deps --target local_modules/pixar_studio/vendor "
                "-r local_modules/pixar_studio/requirements-studio.txt "
                "e pip install \"opentelemetry-api>=1.44.0\"")

_app = None
_lock = threading.Lock()


def _build_app():
    import importlib

    importlib.invalidate_caches()  # `vendor/` pode ter sido instalado com o servidor no ar
    return importlib.import_module("local_modules.pixar_studio.web.router").create_app()


def _get_app():
    global _app
    with _lock:
        if _app is None:
            _app = _build_app()  # falha não fica em cache: o próximo pedido tenta de novo
        return _app


def handle_pixar_studio_request(handler):
    """True se o pedido era do estúdio (e já foi respondido)."""
    path = urlsplit(handler.path).path
    if path != PREFIX and not path.startswith(PREFIX + "/"):
        return False
    try:
        app = _get_app()
        from local_modules.pixar_studio.web.asgi_bridge import serve
    except Exception as error:
        registrar_log(f"[PixarStudio] Indisponível: {type(error).__name__}: {error}")
        _unavailable(handler, error)
        return True
    serve(handler, app, PREFIX)
    return True


def _unavailable(handler, error):
    if isinstance(error, ImportError):
        message = f"Pixar Studio sem dependências. Na raiz do projeto: {INSTALL_HINT}"
    else:
        message = "Pixar Studio não iniciou. Veja o log do Growth Engine."
    data = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
    handler.send_response(503)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)
