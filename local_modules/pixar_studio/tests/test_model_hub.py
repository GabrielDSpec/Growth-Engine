import hashlib
import io
import json
import urllib.error
import urllib.request
import zipfile
from collections import namedtuple
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from local_modules.pixar_studio.core import model_hub, safety
from local_modules.pixar_studio.core.download_manager import MARGIN, DownloadManager, safe_unzip
from local_modules.pixar_studio.core.model_hub import Hub, HubError
from local_modules.pixar_studio.web.router import create_app

DATA = b"0123456789" * 100
SHA = hashlib.sha256(DATA).hexdigest()
Usage = namedtuple("Usage", "total used free")
PLENTY = lambda path: Usage(0, 0, 10**12)


class Reply(io.BytesIO):
    def __init__(self, body=b"", status=200, headers=None):
        super().__init__(body)
        self.status, self.headers = status, {"Content-Length": str(len(body)), **(headers or {})}


class Net:
    """Rede de mentira: `routes` casa por trecho do caminho; arquivos respeitam `Range`."""

    def __init__(self):
        self.calls, self.routes, self.files = [], {}, {}
        self.ignore_range = False

    def __call__(self, url, headers=None, timeout=60):
        headers = headers or {}
        self.calls.append((url, headers))
        path = urlsplit(url).path
        if path in self.files:
            body = self.files[path]
            start = int(headers.get("Range", "bytes=0-")[6:-1])
            if start and not self.ignore_range:
                if start >= len(body):
                    raise urllib.error.HTTPError(url, 416, "range", {}, None)
                return Reply(body[start:], 206, {"Content-Range": f"bytes {start}-{len(body) - 1}/{len(body)}"})
            return Reply(body)
        for prefix, payload in self.routes.items():
            if path == prefix:
                return Reply(json.dumps(payload).encode())
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)


def civitai_model(**flags):
    return {"id": 7, "name": "Estilo Bonito", "tags": ["style"], "nsfw": False, "poi": False, "minor": False,
            "modelVersions": [{"id": 70, "name": "v1", "files": [
                {"id": 700, "name": "bonito.safetensors", "sizeKB": len(DATA) / 1024, "primary": True,
                 "downloadUrl": "https://civitai.com/api/download/models/70", "hashes": {"SHA256": SHA.upper()}}]}], **flags}


@pytest.fixture
def net():
    fake = Net()
    model = civitai_model()
    fake.routes = {
        "/api/models": [{"id": "dono/estilo", "tags": ["lora"]}],
        "/api/models/dono/estilo": {"tags": ["lora"]},
        "/api/models/dono/estilo/tree/main": [
            {"type": "file", "path": "sub/estilo.safetensors", "size": 12,
             "lfs": {"oid": SHA, "size": len(DATA)}},
            {"type": "file", "path": "README.md", "size": 5}],
        "/api/v1/models": {"items": [model, civitai_model(id=8, poi=True), civitai_model(id=9, minor=True)]},
        "/api/v1/models/7": model,
        "/assets": {"studio_a": {"name": "Studio A", "tags": ["indoor"]}, "mato": {"name": "Mato", "tags": []}},
        "/files/studio_a": {"hdri": {"1k": {"hdr": {"url": "https://dl.polyhaven.org/f/studio_a_1k.hdr",
                                                     "size": len(DATA), "md5": hashlib.md5(DATA).hexdigest()}}}},
        "/files/cadeira": {"blend": {"1k": {"blend": {
            "url": "https://dl.polyhaven.org/f/cadeira_1k.blend", "size": len(DATA),
            "include": {"textures/cor.jpg": {"url": "https://dl.polyhaven.org/f/cor.jpg", "size": len(DATA)}}}}}},
        "/v3/search": {"results": [{"uid": "a" * 32, "name": "Robo", "tags": [], "archives": {"glb": {"size": 5}}}]},
        "/v3/models/" + "a" * 32: {"name": "Robo", "tags": []},
        "/v3/models/" + "a" * 32 + "/download": {"glb": {"url": "https://cdn.example/robo.glb", "size": len(DATA)}},
    }
    for path in ("/dono/estilo/resolve/main/sub/estilo.safetensors", "/api/download/models/70", "/f/studio_a_1k.hdr",
                 "/f/cadeira_1k.blend", "/f/cor.jpg", "/robo.glb", "/m/x.safetensors"):
        fake.files[path] = DATA
    return fake


@pytest.fixture
def hub(settings, config, net, tmp_path, monkeypatch):
    for name in model_hub.TOKEN_NAMES.values():
        monkeypatch.delenv(name, raising=False)
    (config / "tokens.local.json").unlink(missing_ok=True)
    settings["model_dirs"] = [str(tmp_path / "ssd_models"), str(tmp_path / "hd_models")]
    settings["extra_query_params"] = {}
    return Hub(settings, config, opener=net)


@pytest.fixture
def manager(hub, tmp_path):
    return DownloadManager(hub, inline=True, assets_dir=tmp_path / "assets3d", disk_usage=PLENTY)


# ---------------------------------------------------------------- provedores
def test_huggingface_search_files_download(hub, manager, net, tmp_path):
    assert hub.search("huggingface", "estilo", "lora_style")["results"][0]["id"] == "dono/estilo"
    assert [f["file"] for f in hub.files("huggingface", "dono/estilo", "lora_style")] == ["sub/estilo.safetensors"]
    job = manager.add("huggingface", "dono/estilo", "sub/estilo.safetensors", "lora_style")
    assert job["status"] == "done", job["error"]
    assert (tmp_path / "ssd_models" / "loras" / "style" / "estilo.safetensors").read_bytes() == DATA


def test_civitai_filters_real_people_and_minors(hub, manager, net):
    found = hub.search("civitai", "estilo", "lora_character")
    assert [r["id"] for r in found["results"]] == ["7", "9"] and found["blocked"] == 1
    assert manager.add("civitai", "7", "70/700", "lora_character")["status"] == "done"
    for flags in ({"poi": True}, {"minor": True, "nsfw": True}):
        net.routes["/api/v1/models/7"] = civitai_model(**flags)
        with pytest.raises(safety.SafetyError):
            hub.files("civitai", "7", "lora_character")
        job = manager.add("civitai", "7", "70/700", "lora_style")
        assert job["status"] == "error" and "Bloqueado" in job["error"]


def test_pasted_civitai_link_uses_same_filter(hub, manager, net):
    net.routes["/api/v1/model-versions/70"] = {"modelId": 7}
    net.routes["/api/v1/models/7"] = civitai_model(poi=True)
    job = manager.add("url", "https://civitai.com/api/download/models/70", kind="lora_character", filename="a.safetensors")
    assert job["status"] == "error" and "pessoa real" in job["error"]


def test_blocked_reason_only_combines_minor_with_sexual():
    assert model_hub.blocked_reason("loli_nsfw_pack")
    assert model_hub.blocked_reason("kids-style", nsfw=True)
    assert model_hub.blocked_reason("kids cartoon backgrounds") is None
    assert model_hub.blocked_reason("adult style", nsfw=True) is None


def test_polyhaven_hdri_and_multifile_prop(hub, manager, tmp_path):
    assert [r["id"] for r in hub.search("polyhaven", "indoor", "hdri")["results"]] == ["studio_a"]
    assert manager.add("polyhaven", "studio_a", "1k/hdr", "hdri")["status"] == "done"
    assert (tmp_path / "assets3d" / "environments" / "studio_a_1k.hdr").is_file()
    assert manager.add("polyhaven", "cadeira", "1k/blend", "3d_prop")["status"] == "done"
    assert (tmp_path / "assets3d" / "props" / "cadeira" / "textures" / "cor.jpg").read_bytes() == DATA


def test_sketchfab_needs_token_and_keeps_it_off_the_cdn(hub, manager, net):
    assert hub.search("sketchfab", "robo", "3d_character")["results"][0]["size"] == 5
    assert "SKETCHFAB_TOKEN" in manager.add("sketchfab", "a" * 32, "glb", "3d_character")["error"]
    hub.save_config({"tokens": {"SKETCHFAB_TOKEN": "segredo-sk"}})
    job = manager.add("sketchfab", "a" * 32, "glb", "3d_character")
    assert job["status"] == "done", job["error"]
    sent = {urlsplit(url).hostname: headers.get("Authorization") for url, headers in net.calls}
    assert sent["api.sketchfab.com"] == "Token segredo-sk" and sent["cdn.example"] is None


def test_redirect_to_another_host_drops_authorization():
    request = urllib.request.Request("https://huggingface.co/a", headers={"Authorization": "Bearer x", "Range": "bytes=1-"})
    handler = model_hub._SafeRedirect()
    cdn = handler.redirect_request(request, None, 302, "", {}, "https://cdn.example/b")
    assert not cdn.has_header("Authorization") and cdn.get_header("Range") == "bytes=1-"
    assert handler.redirect_request(request, None, 302, "", {}, "https://huggingface.co/b").has_header("Authorization")


# ---------------------------------------------------------------- parâmetros e tokens
def test_extra_query_params_reach_provider(hub, net, config):
    hub.save_config({"extra_query_params": {"civitai": {"sort": "Newest", "nsfw": False, "baseModels": ["a", "b"]}}})
    hub.search("civitai", "x", "lora_style")
    query = parse_qs(urlsplit(net.calls[-1][0]).query)
    assert query["sort"] == ["Newest"] and query["nsfw"] == ["false"] and query["baseModels"] == ["a", "b"]
    saved = json.loads((config / "settings.local.json").read_text(encoding="utf-8"))
    assert saved["extra_query_params"]["civitai"]["sort"] == "Newest"
    for bad in ({"civitai": {"token": "x"}}, {"outro": {}}, {"civitai": {"a": {"b": 1}}}, []):
        with pytest.raises(HubError):
            hub.save_config({"extra_query_params": bad})


def test_tokens_are_masked(hub, manager, net):
    hub.save_config({"tokens": {"HF_TOKEN": "hf_supersecreto"}})
    assert "hf_supersecreto" not in json.dumps(hub.config())
    assert hub.mask("erro hf_supersecreto em https://x/y?token=abcdef") == "erro *** em https://x/y?token=***"

    def boom(url, headers=None, timeout=60):
        raise OSError("falhou com hf_supersecreto")
    hub.opener = boom
    job = manager.add("url", "https://x.example/m/x.safetensors?token=abcdef", kind="vae")
    assert "hf_supersecreto" not in job["error"] and "abcdef" not in json.dumps(job)
    assert "hf_supersecreto" not in manager.queue_file.read_text(encoding="utf-8")


def test_token_from_environment(hub, monkeypatch):
    monkeypatch.setenv("CIVITAI_API_KEY", "chave-do-ambiente")
    assert hub.headers_for("https://civitai.com/x") == {"Authorization": "Bearer chave-do-ambiente"}
    assert hub.headers_for("http://civitai.com/x") == {} and hub.headers_for("https://civitai.com.evil.example/x") == {}


# ---------------------------------------------------------------- motor
URL = "https://x.example/m/x.safetensors"
TARGET = ("ssd_models", "vae", "x.safetensors")


def _part(tmp_path, content):
    part = tmp_path.joinpath(*TARGET[:-1], TARGET[-1] + ".part")
    part.parent.mkdir(parents=True)
    part.write_bytes(content)
    return part


def test_resume_with_range(manager, net, tmp_path):
    part = _part(tmp_path, DATA[:300])
    job = manager.add("url", URL, kind="vae", sha256=SHA)
    assert job["status"] == "done", job["error"]
    assert net.calls[-1][1]["Range"] == "bytes=300-" and not part.exists()
    assert tmp_path.joinpath(*TARGET).read_bytes() == DATA and job["percent"] == 100


def test_server_ignoring_range_restarts(manager, net, tmp_path):
    net.ignore_range = True
    _part(tmp_path, b"lixo")
    assert manager.add("url", URL, kind="vae", sha256=SHA)["status"] == "done"
    assert tmp_path.joinpath(*TARGET).read_bytes() == DATA


def test_complete_part_answers_416(manager, tmp_path):
    _part(tmp_path, DATA)
    assert manager.add("url", URL, kind="vae", sha256=SHA)["status"] == "done"


def test_wrong_hash_discards(manager, tmp_path):
    job = manager.add("url", URL, kind="vae", sha256="0" * 64)
    assert "Hash" in job["error"] and not list(tmp_path.joinpath("ssd_models", "vae").iterdir())


def test_cancel_keeps_part_and_resume_finishes(manager, net, tmp_path):
    class Cancelling(Reply):
        def read(self, size=-1):
            manager.cancelled.update(manager.jobs)
            return super().read(100)
    manager.hub.opener = lambda url, headers=None, timeout=60: Cancelling(DATA)
    job = manager.add("url", URL, kind="vae")
    assert job["status"] == "cancelled" and tmp_path.joinpath("ssd_models", "vae", "x.safetensors.part").exists()
    manager.hub.opener = net
    assert manager.resume(job["id"])["status"] == "done"
    assert tmp_path.joinpath(*TARGET).read_bytes() == DATA


def test_part_from_another_origin_is_not_appended(manager, net, tmp_path):
    part = _part(tmp_path, b"de outro link")
    part.with_name(part.name + ".src").write_text("outra-origem", encoding="utf-8")
    assert manager.add("url", URL, kind="vae")["status"] == "done"
    assert "Range" not in net.calls[-1][1] and tmp_path.joinpath(*TARGET).read_bytes() == DATA
    assert not part.with_name(part.name + ".src").exists()


def test_queue_persists_and_running_goes_back(manager, hub):
    job = manager.add("url", URL, kind="vae")
    manager.jobs[job["id"]]["status"] = "running"
    manager._save()
    assert DownloadManager(hub, inline=True).jobs[job["id"]]["status"] == "queued"


def test_existing_different_file_is_not_overwritten(manager, tmp_path):
    target = tmp_path.joinpath(*TARGET)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"meu arquivo")
    assert manager.add("url", URL, kind="vae", sha256=SHA)["status"] == "error"
    assert target.read_bytes() == b"meu arquivo"


def test_html_page_is_rejected(manager):
    manager.hub.opener = lambda url, headers=None, timeout=60: Reply(b"<html>", headers={"Content-Type": "text/html"})
    assert "HTML" in manager.add("url", URL, kind="vae")["error"]


@pytest.mark.parametrize("name", ["../x.safetensors", "a\\..\\x.safetensors", "C:x.safetensors", "nul.safetensors",
                                  "/etc/x.safetensors", "x.safetensors:stream", "x.exe"])
def test_path_traversal_and_bad_names(manager, name):
    with pytest.raises(HubError):
        manager.add("url", URL, kind="vae", filename=name)


def test_traversal_from_provider_data(manager, net):
    net.routes["/files/cadeira"]["blend"]["1k"]["blend"]["include"] = {
        "../../fora.jpg": {"url": "https://dl.polyhaven.org/f/cor.jpg", "size": 1}}
    assert "inválido" in manager.add("polyhaven", "cadeira", "1k/blend", "3d_prop")["error"]


def test_zip_slip(tmp_path):
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("../fora.txt", "x")
    with pytest.raises(HubError):
        safe_unzip(archive, tmp_path / "out")
    assert not (tmp_path / "fora.txt").exists()


def test_free_space_margin(manager, tmp_path):
    manager.disk_usage = lambda path: Usage(0, 0, MARGIN + 10)
    assert "Espaço insuficiente" in manager.add("civitai", "7", "70/700", "lora_style")["error"]
    assert not list(tmp_path.joinpath("ssd_models").rglob("*.part"))


def test_hd_fallback_and_hd_when_mounted(manager, settings, tmp_path):
    job = manager.add("url", URL, kind="vae", disk="hd")
    assert job["disk"] == "ssd" and job["warnings"] and tmp_path.joinpath(*TARGET).is_file()
    (tmp_path / "hd").mkdir()
    job = manager.add("url", URL, kind="upscale", disk="hd")
    assert job["disk"] == "hd" and (tmp_path / "hd_models" / "upscale_models" / "x.safetensors").is_file()


def test_extra_model_paths_yaml(settings, hub, config):
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(model_hub.write_extra_model_paths(settings, config).read_text(encoding="utf-8"))
    assert set(data) == {"pixar_studio_ssd", "pixar_studio_hd"}
    assert data["pixar_studio_hd"]["base_path"].endswith("hd_models")
    assert data["pixar_studio_ssd"]["ultralytics_bbox"] == "ultralytics/bbox/"


def test_starter_packs_are_valid(config, settings):
    packs = json.loads((config / "model_packs" / "starter_packs.json").read_text(encoding="utf-8"))["packs"]
    assert {p["id"] for p in packs} == {"sfw_minimal_comfy", "blender_lighting_cc0", "video_wan_ltx_template"}
    for item in (i for p in packs for i in p["items"]):
        model_hub.destination(settings, item["kind"], item.get("disk", "ssd"))
        if item.get("filename"):
            model_hub.check_suffix(model_hub.safe_name(item["filename"]), item["kind"])


# ---------------------------------------------------------------- rotas
@pytest.fixture
def api(studio, manager):
    return TestClient(create_app(studio, inline_jobs=True, downloads=manager), base_url="http://127.0.0.1")


def test_routes_search_download_apply(api, studio, hub, config):
    assert (config / "extra_model_paths.yaml").is_file()
    assert api.get("/api/hub/search?provider=civitai&q=x&kind=lora_style").json()["blocked"] == 1
    assert api.get("/api/hub/files?provider=civitai&id=7&kind=lora_style").json()[0]["file"] == "70/700"
    assert api.get("/api/hub/paths").json()["hd_mounted"] is False
    body = {"provider": "civitai", "item_id": "7", "file": "70/700", "kind": "lora_style"}
    assert api.post("/api/hub/download", json=body).status_code == 202
    job = api.get("/api/hub/queue").json()[0]
    assert job["status"] == "done" and job["targets"][0]["id"] == "style_lora"
    done = api.post("/api/hub/apply", json={"job_id": job["id"], "target": "style_lora", "persona_id": "exemplo"})
    assert done.status_code == 200, done.text
    assert studio.persona("exemplo")["style_lora"]["file"] == "style/bonito.safetensors"
    assert api.post("/api/hub/apply", json={"job_id": job["id"], "target": "upscale_model"}).status_code == 400
    assert api.post("/api/hub/queue/remove", json={"id": job["id"]}).json() == {"ok": True}
    assert api.get("/api/hub/queue").json() == []


def test_routes_packs_config_and_origin(api):
    assert len(api.get("/api/hub/packs").json()) == 3
    assert api.post("/api/hub/packs/install", json={"id": "nada"}).status_code == 400
    saved = api.post("/api/hub/config", json={"tokens": {"HF_TOKEN": "hf_nao_vaza"}})
    assert saved.json()["tokens"]["HF_TOKEN"]["set"] and "hf_nao_vaza" not in saved.text
    assert "hf_nao_vaza" not in api.get("/api/settings").text
    assert api.post("/api/hub/config", json={}, headers={"origin": "http://evil.example"}).status_code == 403
    assert api.post("/api/hub/download", json={"provider": "url"}).status_code == 400


def test_pack_install(api):
    assert api.post("/api/hub/packs/install", json={"id": "blender_lighting_cc0"}).json() == {"added": 2}


def test_wan_accepts_windows_subfolder_names(studio, settings, servers):
    from local_modules.pixar_studio.core.video_bridge import VideoBridge
    settings["video"].update(lightx2v_high="motion/h.safetensors", lightx2v_low="motion/l.safetensors")
    studio.client.choices = lambda *a: ["motion\\h.safetensors", "motion\\l.safetensors"]
    studio.client.upload = lambda path: "img.png"
    graph, missing = VideoBridge(studio)._wan_graph("x", "p", 81, 1, [])
    assert not missing and graph["high_lora_0"]["inputs"]["lora_name"] == "motion\\h.safetensors"


def test_child_model_downloads_and_works_only_in_tier_0(studio, manager, net, config):
    net.routes["/api/v1/models/7"] = civitai_model(minor=True)
    job = manager.add("civitai", "7", "70/700", "lora_style")
    assert job["status"] == "done" and any("tier_0" in w for w in job["warnings"])
    assert safety.child_models(config) == {"bonito.safetensors"}
    used = ["style/bonito.safetensors"]
    assert safety.check_child(config, "tier_0", ["a forest story"], used) is True
    assert safety.check_child(config, "tier_3", ["x"], ["outro.safetensors"]) is False
    for tier, text in (("tier_1", "x"), ("tier_0", "nsfw")):
        with pytest.raises(safety.SafetyError):
            safety.check_child(config, tier, [text], used)
        with pytest.raises(safety.SafetyError):
            safety.check_child(config, tier, [text], source={"child_model": True})


def test_generation_enforces_child_registry(studio, config):
    safety.register_child_models(config, ["stylized_3d.safetensors"])
    request = {"persona_id": "exemplo", "seed": 1}
    result = studio.generate(request)
    assert json.loads(open(result["files"][0][:-4] + ".json", encoding="utf-8").read())["child_model"] is True
    with pytest.raises(safety.SafetyError):
        studio.generate({**request, "preset_tier": "tier_1"})
