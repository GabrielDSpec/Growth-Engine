"""Testes unitários e de integração do Criador de Personagens PZ ("Elenco PZ")."""

import io
import json
import os
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image

from core.video_factory import blender_renderer, pz_character_studio, pz_skin_compositor, routes, storage


def _make_png(path: Path, size=(64, 64), color=(180, 140, 110, 255)) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", size, color)
    img.save(str(path), format="PNG")
    return str(path)


def _make_dummy_x(path: Path, has_sw: bool = False) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "xof 0303txt 0032\n"
    if has_sw:
        body += "SkinWeights {\n}\n"
    path.write_text(body, encoding="utf-8")
    return str(path)


class _DummyHandler:
    def __init__(self, body=None):
        raw = json.dumps(body or {}).encode("utf-8")
        self.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw))}
        self.rfile = io.BytesIO(raw)
        self.wfile = io.BytesIO()
        self.status = None
        self.sent_json = None
        self.sent_headers = {}

    def _send_json(self, payload, status=200):
        self.status = status
        self.sent_json = payload

    def send_response(self, status):
        self.status = status

    def send_header(self, k, v):
        self.sent_headers[k] = v

    def end_headers(self):
        return None


def _build_fake_pz_game(tmp_path: Path) -> Path:
    game = tmp_path / "pz_game"
    tx = game / "media" / "textures"
    mx = game / "media" / "models_X"

    _make_png(tx / "Body" / "MaleBody01.png", size=(128, 128), color=(210, 170, 140, 255))
    _make_png(tx / "Body" / "FemaleBody01.png", size=(128, 128), color=(220, 180, 150, 255))
    _make_png(tx / "Body" / "M_ZedBody01.png", size=(128, 128), color=(110, 130, 100, 255))
    _make_png(tx / "Clothes" / "Jacket" / "Jacket_Green.png", size=(128, 128), color=(40, 90, 50, 200))
    _make_png(tx / "Clothes" / "Trousers_Mesh" / "Jeans_Blue.png", size=(128, 128), color=(30, 55, 110, 200))
    _make_png(tx / "Clothes" / "Shoes_Socks_Textres" / "ArmyBoots.png", size=(128, 128), color=(35, 30, 28, 200))
    _make_png(tx / "Clothes" / "Hair_White.png", size=(64, 64), color=(240, 240, 240, 255))
    _make_png(tx / "Clothes" / "Hat" / "BaseballCap.png", size=(64, 64), color=(180, 30, 30, 255))
    _make_png(tx / "Clothes" / "Bag" / "BigHikingBagGreen.png", size=(64, 64), color=(45, 75, 45, 255))
    _make_png(tx / "Weapons" / "1handed" / "Crowbar.png", size=(64, 64), color=(120, 120, 130, 255))
    _make_png(tx / "BloodTextures" / "BloodMaskChest.png", size=(128, 128), color=(120, 15, 15, 160))

    _make_dummy_x(mx / "Skinned" / "Hair" / "Bob_Hair_CrewCut.X", has_sw=True)
    _make_dummy_x(mx / "Skinned" / "Hair" / "F_Hair_PonyTail.X", has_sw=True)
    _make_dummy_x(mx / "Skinned" / "Beards" / "Bob_Beard_Full.X", has_sw=True)
    _make_dummy_x(mx / "Static" / "Clothes" / "M_BaseballCap.x", has_sw=False)
    _make_dummy_x(mx / "Skinned" / "BackPacks" / "M_BigHikingBag.X", has_sw=True)
    _make_dummy_x(mx / "weapons" / "1handed" / "Crowbar.X", has_sw=False)
    return game


def test_character_crud_and_id_security(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(tmp_path / "storage"))

    with pytest.raises(ValueError):
        pz_character_studio.validate_character_id("../hack")
    with pytest.raises(ValueError):
        pz_character_studio.validate_character_id("foo/bar")
    with pytest.raises(ValueError):
        pz_character_studio.sanitize_character_id("..\\escape")

    saved = pz_character_studio.save_character(
        {
            "name": "Marcos Líder",
            "role": "survivor",
            "gender": "male",
            "hair_color": "ruivo",
            "beard_id": "Bob_Beard_Full",
            "hand_item_id": "crowbar",
            "bloody": True,
            "dirty": True,
        }
    )
    assert saved["id"] == "marcos_lider"
    assert saved["beard_id"] == "Bob_Beard_Full"
    assert saved["bloody"] is True
    assert saved["dirty"] is True

    # Feminino sempre limpa beard_id
    saved_f = pz_character_studio.save_character(
        {
            "name": "Ana",
            "role": "survivor",
            "gender": "female",
            "beard_id": "Bob_Beard_Full",
        }
    )
    assert saved_f["beard_id"] == ""

    loaded = pz_character_studio.get_character("marcos_lider")
    assert loaded and loaded["name"] == "Marcos Líder"
    assert len(pz_character_studio.list_characters()) == 2

    # Edição sobrescreve mesmo ID
    updated = pz_character_studio.save_character(
        {"id": "marcos_lider", "name": "Marcos Veterano", "gender": "male", "hair_color": "grisalho"}
    )
    assert updated["name"] == "Marcos Veterano"
    assert len(pz_character_studio.list_characters()) == 2

    assert pz_character_studio.delete_character("marcos_lider") is True
    assert pz_character_studio.delete_character("marcos_lider") is False
    assert pz_character_studio.get_character("marcos_lider") is None


def test_profile_skin_composition_and_cache(tmp_path):
    game = _build_fake_pz_game(tmp_path)
    cache = tmp_path / "cache"

    prof_clean = {
        "role": "survivor",
        "gender": "male",
        "body_id": "Body/MaleBody01.png",
        "shirt_id": "Clothes/Jacket/Jacket_Green.png",
        "pants_id": "Clothes/Trousers_Mesh/Jeans_Blue.png",
        "shoes_id": "Clothes/Shoes_Socks_Textres/ArmyBoots.png",
        "bloody": False,
        "dirty": False,
    }
    p1 = pz_skin_compositor.build_pz_character_skin(game_dir=str(game), cache_dir=str(cache), profile=prof_clean)
    p1_repeat = pz_skin_compositor.build_pz_character_skin(game_dir=str(game), cache_dir=str(cache), profile=prof_clean)
    assert p1 and os.path.isfile(p1)
    assert p1 == p1_repeat

    # Alterar dirty=True deve gerar hash/arquivo diferente e modificar pixels
    prof_dirty = {**prof_clean, "dirty": True}
    p_dirty = pz_skin_compositor.build_pz_character_skin(game_dir=str(game), cache_dir=str(cache), profile=prof_dirty)
    assert p_dirty and p_dirty != p1

    with Image.open(p1) as img_clean, Image.open(p_dirty) as img_dirty:
        assert img_clean.tobytes() != img_dirty.tobytes()

    # Remover camisa (shirt_id="") gera outra skin
    prof_noshirt = {**prof_clean, "shirt_id": ""}
    p_noshirt = pz_skin_compositor.build_pz_character_skin(game_dir=str(game), cache_dir=str(cache), profile=prof_noshirt)
    assert p_noshirt and p_noshirt != p1


def test_routes_character_options_crud_preview_and_traversal(tmp_path, monkeypatch):
    game = _build_fake_pz_game(tmp_path)
    cache = tmp_path / "cache"
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("VF_PZ_GAME_DIR", str(game))
    monkeypatch.setenv("VF_PZ_ASSETS_CACHE_DIR", str(cache))

    # GET /pz/character-options
    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "GET", "/api/video-factory/pz/character-options", {}) is True
    assert h.status == 200
    assert h.sent_json["game_detected"] is True
    assert h.sent_json["counts"]["hairs"] == 2
    assert h.sent_json["counts"]["beards"] == 1
    assert h.sent_json["counts"]["hats"] == 1
    assert h.sent_json["counts"]["backpacks"] == 1
    assert h.sent_json["counts"]["hand_items"] == 1

    # POST /pz/characters
    h = _DummyHandler({"name": "Carla", "gender": "female", "role": "survivor", "hair_color": "loiro"})
    assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/pz/characters", {}) is True
    assert h.status == 201
    cid = h.sent_json["character"]["id"]
    assert cid == "carla"

    # GET /pz/characters
    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "GET", "/api/video-factory/pz/characters", {}) is True
    assert h.status == 200
    assert len(h.sent_json["characters"]) == 1

    # POST /pz/characters/preview (mockado)
    prev_dir = Path(pz_character_studio.get_character_previews_dir(cache_dir=str(cache)))
    fake_png = _make_png(prev_dir / "char_abc123.png", size=(64, 96))
    with mock.patch.object(
        routes,
        "render_pz_character_preview",
        return_value={
            "ok": True,
            "cached": True,
            "hash": "abc123",
            "filename": "char_abc123.png",
            "path": fake_png,
            "url": "/api/video-factory/pz/character-previews/char_abc123.png",
            "render_sec": 0.0,
        },
    ):
        h = _DummyHandler({"profile": {"name": "Carla", "gender": "female"}})
        assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/pz/characters/preview", {}) is True
        assert h.status == 200
        assert h.sent_json["filename"] == "char_abc123.png"

    # GET /pz/character-previews/char_abc123.png (legítimo)
    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "GET", "/api/video-factory/pz/character-previews/char_abc123.png", {}) is True
    assert h.status == 200
    assert h.sent_headers.get("Content-Type") == "image/png"

    # GET path-traversal / extensão inválida bloqueados
    for bad in ("../secret.png", "..%2Fsecret.png", "evil.py", "a/b.png"):
        h = _DummyHandler()
        assert routes.handle_video_factory_request(h, "GET", f"/api/video-factory/pz/character-previews/{bad}", {}) is True
        assert h.status == 400

    # DELETE /pz/characters/<id>
    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "DELETE", f"/api/video-factory/pz/characters/{cid}", {}) is True
    assert h.status == 200
    assert h.sent_json["deleted"] is True


def test_protagonist_character_id_persistence_and_cache_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(tmp_path / "storage"))
    assert storage.normalize_protagonist_character_id("marcos_1") == "marcos_1"
    assert storage.normalize_protagonist_character_id("auto") == ""
    assert storage.normalize_protagonist_character_id("../bad") == ""

    # Hash de render do Remotion muda quando protagonist_character_id muda
    from core.video_factory import checkpoints

    script = {"title": "Teste", "scenes": [{"id": 1, "narration": "Oi"}]}
    fp_auto = checkpoints.compute_render_fingerprint(script, "", "pz_3d_isometric", "short_9_16", scene_mode="pz_cutscene")
    fp_char = checkpoints.compute_render_fingerprint(
        script, "", "pz_3d_isometric", "short_9_16", scene_mode="pz_cutscene", protagonist_character_id="marcos_1"
    )
    assert fp_auto != fp_char

    # Hash de cena Blender muda quando gear/hair_color do personagem muda
    base_hash = pz_character_studio.compute_character_profile_hash(
        {"role": "survivor", "gender": "male", "hair_color": "preto", "bloody": False, "dirty": False}
    )
    changed_hash = pz_character_studio.compute_character_profile_hash(
        {"role": "survivor", "gender": "male", "hair_color": "ruivo", "bloody": False, "dirty": False}
    )
    assert base_hash != changed_hash

    # Rota /jobs/create repassa protagonist_character_id
    with mock.patch.object(routes, "start_video_production", return_value="vid_test1") as m_start, mock.patch.object(
        routes, "get_video_job", return_value=None
    ):
        h = _DummyHandler(
            {
                "channel_id": 1,
                "tema": "Teste",
                "template_type": "pz_3d_isometric",
                "scene_mode": "pz_cutscene",
                "protagonist_character_id": "marcos_1",
            }
        )
        assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/jobs/create", {}) is True
        assert h.status == 202
        assert m_start.call_args.kwargs["protagonist_character_id"] == "marcos_1"

    # Rota /jobs/<id>/regenerate repassa override protagonist_character_id
    with mock.patch.object(routes, "regenerate_video_job", return_value={"ok": True, "job_id": "vid_new"}) as m_regen:
        h = _DummyHandler({"mode": "visual_only", "protagonist_character_id": "carla"})
        assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/jobs/vid_old/regenerate", {}) is True
        assert h.status == 202
        assert m_regen.call_args.kwargs["overrides"]["protagonist_character_id"] == "carla"


def test_mesh_hash_vs_skin_hash_separation():
    base = {
        "role": "survivor",
        "gender": "male",
        "body_id": "Body/MaleBody01.png",
        "shirt_id": "Clothes/Jacket/Jacket_Green.png",
        "pants_id": "Clothes/Trousers_Mesh/Jeans_Blue.png",
        "shoes_id": "Clothes/Shoes_Socks_Textres/ArmyBoots.png",
        "hair_id": "Bob_Hair_CrewCut",
        "hair_color": "preto",
        "beard_id": "Bob_Beard_Full",
        "beard_color": "preto",
        "hat_id": "M_BaseballCap",
        "backpack_id": "M_BigHikingBag",
        "hand_item_id": "crowbar",
        "bloody": False,
        "dirty": False,
    }
    anims = [{"label": "Idle", "path": "a.x"}, {"label": "Caminhando", "path": "b.x"}]

    mesh_base = pz_character_studio.compute_character_mesh_hash(base, animations=anims)
    skin_base = pz_character_studio.compute_character_skin_hash(base)

    # Trocar roupa, pele, sangue, sujeira ou cor de cabelo NÃO altera mesh_hash
    recolored = {
        **base,
        "body_id": "Body/MaleBody03.png",
        "shirt_id": "Clothes/Hoodie/Hoodie_Red.png",
        "pants_id": "Clothes/Trousers_Mesh/Jeans_Black.png",
        "shoes_id": "",
        "hair_color": "ruivo",
        "beard_color": "grisalho",
        "bloody": True,
        "dirty": True,
    }
    assert pz_character_studio.compute_character_mesh_hash(recolored, animations=anims) == mesh_base
    assert pz_character_studio.compute_character_skin_hash(recolored) != skin_base

    # Trocar geometria (cabelo/chapéu/mochila/arma/sexo) ALTERA mesh_hash
    for field, val in (
        ("hair_id", "Bob_Hair_Fresh"),
        ("beard_id", ""),
        ("hat_id", "M_ArmyHelmet"),
        ("backpack_id", ""),
        ("hand_item_id", "axe"),
        ("gender", "female"),
    ):
        changed = {**base, field: val}
        assert pz_character_studio.compute_character_mesh_hash(changed, animations=anims) != mesh_base


def test_glb_skin_and_vendor_three_routes(tmp_path, monkeypatch):
    from core import web_server

    game = _build_fake_pz_game(tmp_path)
    cache = tmp_path / "cache"
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("VF_PZ_GAME_DIR", str(game))
    monkeypatch.setenv("VF_PZ_ASSETS_CACHE_DIR", str(cache))

    # POST /pz/characters/skin-texture gera PNG real via Pillow
    h = _DummyHandler(
        {
            "profile": {
                "name": "Marcos",
                "gender": "male",
                "body_id": "Body/MaleBody01.png",
                "shirt_id": "Clothes/Jacket/Jacket_Green.png",
                "dirty": True,
            }
        }
    )
    assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/pz/characters/skin-texture", {}) is True
    assert h.status == 200
    skin_fname = h.sent_json["filename"]
    skin_url = h.sent_json["skin_url"]
    assert skin_url == f"/api/video-factory/pz/character-skins/{skin_fname}"

    # GET /pz/character-skins/<fname>
    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "GET", f"/api/video-factory/pz/character-skins/{skin_fname}", {}) is True
    assert h.status == 200
    assert h.sent_headers.get("Content-Type") == "image/png"

    # Path traversal bloqueado em character-skins
    for bad in ("../secret.png", "..%2Fsecret.png", "evil.js"):
        h = _DummyHandler()
        assert routes.handle_video_factory_request(h, "GET", f"/api/video-factory/pz/character-skins/{bad}", {}) is True
        assert h.status == 400

    # POST /pz/characters/glb (mockado) e servir .glb como model/gltf-binary
    prev_dir = Path(pz_character_studio.get_character_previews_dir(cache_dir=str(cache)))
    fake_glb = prev_dir / "mesh_deadbeef.glb"
    fake_glb.write_bytes(b"glTF" + b"\x00" * 16)
    with mock.patch.object(
        routes,
        "export_pz_character_glb",
        return_value={
            "ok": True,
            "cached": False,
            "mesh_hash": "deadbeef",
            "skin_hash": "1234",
            "filename": "mesh_deadbeef.glb",
            "path": str(fake_glb),
            "glb_url": "/api/video-factory/pz/character-previews/mesh_deadbeef.glb",
            "skin_url": skin_url,
            "animations": ["Idle", "Caminhando"],
            "export_sec": 1.2,
        },
    ):
        h = _DummyHandler({"profile": {"name": "Marcos", "gender": "male"}})
        assert routes.handle_video_factory_request(h, "POST", "/api/video-factory/pz/characters/glb", {}) is True
        assert h.status == 200
        assert h.sent_json["glb_url"].endswith(".glb")

    h = _DummyHandler()
    assert routes.handle_video_factory_request(h, "GET", "/api/video-factory/pz/character-previews/mesh_deadbeef.glb", {}) is True
    assert h.status == 200
    assert h.sent_headers.get("Content-Type") == "model/gltf-binary"

    # Validação de /vendor/three/...
    valid_js = web_server.resolve_safe_vendor_three_path("build/three.module.js")
    assert valid_js.name == "three.module.js" and valid_js.is_file()
    for bad in ("../package.json", "../../core/config.py", "build/three.module.cjs", "package.json", "a\\b.js"):
        with pytest.raises(ValueError):
            web_server.resolve_safe_vendor_three_path(bad)


def test_real_http_three_js_mime_csp_and_preview_contract(tmp_path, monkeypatch):
    import base64
    import hashlib
    import re
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer

    from core import web_server

    cache = tmp_path / "cache"
    monkeypatch.setenv("VF_PZ_ASSETS_CACHE_DIR", str(cache))

    prev_dir = Path(pz_character_studio.get_character_previews_dir(cache_dir=str(cache)))
    _make_png(prev_dir / "char_http_ok.png", size=(64, 96), color=(100, 140, 180, 255))

    class _SilentHandler(web_server.GrowthEngineHandler):
        def log_message(self, format, *args):
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), _SilentHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. GET / inclui CSP com hash sha256 exato do importmap e blob: em img-src/connect-src
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            csp = resp.headers.get("Content-Security-Policy") or ""
        m_im = re.search(r'<script\s+type=["\']importmap["\']\s*>(.*?)</script>', html, re.DOTALL | re.IGNORECASE)
        assert m_im is not None
        im_body = m_im.group(1).replace("\r\n", "\n").replace("\r", "\n")
        expected_hash = "'sha256-" + base64.b64encode(hashlib.sha256(im_body.encode("utf-8")).digest()).decode("ascii") + "'"
        assert expected_hash in csp
        assert "blob:" in csp

        # 2. Módulos JS reais servidos com Content-Type javascript (nunca text/plain)
        for path in (
            "/pz_char_viewer.js",
            "/vendor/three/build/three.module.js",
            "/vendor/three/examples/jsm/controls/OrbitControls.js",
            "/vendor/three/examples/jsm/loaders/GLTFLoader.js",
            "/vendor/three/examples/jsm/utils/BufferGeometryUtils.js",
        ):
            with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
                assert resp.status == 200, path
                ctype = (resp.headers.get("Content-Type") or "").lower()
                assert "javascript" in ctype, f"{path} -> {ctype}"
                assert "text/plain" not in ctype
                assert len(resp.read()) > 100

        # 3. Path traversal bloqueado em /vendor/three/
        try:
            urllib.request.urlopen(f"{base}/vendor/three/..%2Fpackage.json", timeout=5)
            pytest.fail("Deveria bloquear traversal em /vendor/three/")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400

        # 4. Contrato JSON de POST /api/video-factory/pz/characters/preview + GET image/png
        fake_url = "/api/video-factory/pz/character-previews/char_http_ok.png"
        with mock.patch.object(
            routes,
            "render_pz_character_preview",
            return_value={
                "ok": True,
                "cached": True,
                "hash": "http_ok",
                "filename": "char_http_ok.png",
                "path": str(prev_dir / "char_http_ok.png"),
                "url": fake_url,
                "preview_url": fake_url,
                "render_sec": 0.0,
            },
        ):
            req = urllib.request.Request(
                f"{base}/api/video-factory/pz/characters/preview",
                data=json.dumps({"profile": {"name": "Teste", "gender": "male"}}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Origin": base},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 200
                data = json.loads(resp.read().decode("utf-8"))
                assert data["url"] == fake_url
                assert data["preview_url"] == fake_url

        with urllib.request.urlopen(f"{base}{fake_url}", timeout=5) as resp:
            assert resp.status == 200
            assert "image/png" in (resp.headers.get("Content-Type") or "").lower()
            assert resp.read().startswith(b"\x89PNG\r\n\x1a\n")
    finally:
        server.shutdown()
        server.server_close()

