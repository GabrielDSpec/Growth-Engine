from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from fastapi.testclient import TestClient

from local_modules.pixar_studio.web.asgi_bridge import serve
from local_modules.pixar_studio.web.router import create_app


@pytest.fixture
def client(studio):
    return TestClient(create_app(studio, inline_jobs=True, allowed_hosts=("testserver",)))


def test_rotas_basicas(client):
    assert client.get("/").status_code == 200 and client.get("/static/app.js").status_code == 200
    assert client.get("/api/personas").json()[0]["id"] == "exemplo"
    assert "pose" in client.get("/api/banks").json()
    assert client.get("/api/tags?q=zz").json() == []
    assert client.get("/api/banks?tier=tier_9").status_code == 400


def test_gerar_galeria_aprovar(client):
    job = client.post("/api/generate", json={"persona_id": "exemplo", "batch": 4, "seed": 5}).json()
    assert job["status"] == "done" and len(job["result"]["files"]) == 4 and job["done"] == 4
    items = client.get("/api/gallery?persona=exemplo").json()
    name = items[0]["name"]
    assert client.get(f"/api/file?persona=exemplo&name={name}").status_code == 200
    assert client.post("/api/gallery/approve", json={"persona_id": "exemplo", "name": name}).status_code == 200
    assert any(i["approved"] for i in client.get("/api/gallery?persona=exemplo").json())
    animate = client.post("/api/animate", json={"persona_id": "exemplo", "image": name}).json()
    assert animate["status"] == "done", animate["error"]


def test_erros_e_trava_chegam_ao_job(client):
    assert client.post("/api/generate", json={}).status_code == 400
    job = client.post("/api/generate", json={"persona_id": "exemplo", "prompt": "child", "preset_tier": "tier_1"}).json()
    assert job["status"] == "error" and "Bloqueado" in job["error"]
    assert client.post("/api/compose", json={"persona_id": "exemplo", "batch": 1}).status_code == 200


def test_diagnostico_e_vram(client):
    data = client.get("/api/diagnostics").json()
    assert data["active_disk"] == "C:" and "sliders/musculature.safetensors" in data["missing_models"]
    assert client.post("/api/free-vram").json() == {"ok": True}


def test_origem_externa_e_bloqueada(client):
    assert client.post("/api/free-vram", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/personas", headers={"Host": "evil.example"}).status_code == 403


def test_montagem_dentro_do_http_server(studio, tmp_path):
    class Base(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(tmp_path), **kwargs)

        def do_GET(self):
            if self.path.startswith("/pixar-studio"):
                serve(self, app, "/pixar-studio")
            else:
                super().do_GET()

        def do_POST(self):
            if self.path.startswith("/pixar-studio"):
                serve(self, app, "/pixar-studio")
            else:
                self.send_error(418)

    (tmp_path / "ge.txt").write_text("growth")
    app = create_app(studio, inline_jobs=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Base)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        assert httpx.get(f"{url}/ge.txt").text == "growth"
        assert httpx.post(f"{url}/outra").status_code == 418
        assert httpx.get(f"{url}/pixar-studio").headers["location"] == "/pixar-studio/"
        assert "Pixar Studio" in httpx.get(f"{url}/pixar-studio/").text
        job = httpx.post(f"{url}/pixar-studio/api/generate", json={"persona_id": "exemplo"}).json()
        assert job["status"] == "done"
    finally:
        server.shutdown()
        server.server_close()
