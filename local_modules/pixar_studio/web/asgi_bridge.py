"""Atende um app ASGI de dentro de um handler do `http.server` (a rota nativa fica em `core/pixar_studio_mount.py`)."""

import asyncio
from urllib.parse import unquote, urlsplit

MAX_BODY = 2 * 1024 * 1024


def call_asgi(app, method, target, headers, body, client=("127.0.0.1", 0)):
    parts = urlsplit(target)
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": unquote(parts.path), "raw_path": parts.path.encode(), "query_string": parts.query.encode(),
        "root_path": "", "client": client, "server": ("127.0.0.1", 0),
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers],
    }
    response = {"status": 500, "headers": [], "body": bytearray()}
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            await asyncio.Event().wait()  # sem desconexão: a resposta termina antes
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            response["status"], response["headers"] = message["status"], message.get("headers", [])
        else:
            response["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return response["status"], [(k.decode("latin-1"), v.decode("latin-1")) for k, v in response["headers"]], bytes(response["body"])


def serve(handler, app, prefix):
    """Responde o pedido atual do `handler` (já sabidamente sob `prefix`) com o app ASGI."""
    if urlsplit(handler.path).path == prefix:  # os caminhos da interface são relativos: exigem a barra final
        handler.send_response(308)
        handler.send_header("Location", prefix + "/")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    length = int(handler.headers.get("Content-Length") or 0)
    if not 0 <= length <= MAX_BODY:
        handler.send_error(413)
        return
    body = handler.rfile.read(length) if length else b""
    status, headers, content = call_asgi(
        app, handler.command, handler.path[len(prefix):], list(handler.headers.items()), body, handler.client_address)
    handler.send_response(status)
    for key, value in headers:
        handler.send_header(key, value)
    handler.end_headers()
    # Em blocos: um envio único grande trava por vários segundos no loopback do Windows
    for start in range(0, len(content), 65536):
        handler.wfile.write(content[start:start + 65536])
