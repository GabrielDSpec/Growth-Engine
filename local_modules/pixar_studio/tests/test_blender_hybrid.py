"""Trilha B: descoberta de morphs (Blender real), armazenamento, manifesto, payload híbrido e API web."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from local_modules.pixar_studio.core import paths, safety
from local_modules.pixar_studio.core.hybrid_pipeline import HybridPipeline
from local_modules.pixar_studio.core.render3d import CHARACTERS_DIR, SCRIPTS, Render3D, find_blender, studio_root
from local_modules.pixar_studio.web.router import create_app

from conftest import PNG

MORPHS = {"BODY_torso_width", "BODY_head_round", "FACE_smile", "GRAFT_hair_length"}

try:
    BLENDER = find_blender({"blender": {}})
except ValueError:
    BLENDER = None
needs_blender = pytest.mark.skipif(BLENDER is None, reason="Blender 5.x não instalado")


class FakeBlender:
    """Faz o papel do `subprocess.run`: grava os passes e o resultado que os scripts gravariam."""

    def __init__(self):
        self.jobs, self.commands = [], []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        job = json.loads(Path(command[-1]).read_text(encoding="utf-8"))
        self.jobs.append(job)
        catalog = {"meshes": [{"name": "body", "role": "main"}], "rig_properties": [], "categories": {}, "bones": [],
                   "shape_keys": [{"mesh": "body", "name": "BODY_x", "value": 0, "slider_min": 0, "slider_max": 1,
                                   "is_basis": False, "driven": False, "category": "BODY"}]}
        result = {"catalog": catalog, "blender_version": "5.3.1"}
        if "output_dir" in job:
            target = Path(job["output_dir"])
            target.mkdir(parents=True, exist_ok=True)
            passes = {}
            for name in ("beauty", "depth", "normal", "silhouette_mask"):
                (target / f"{name}.png").write_bytes(PNG + name.encode())
                passes[name] = str(target / f"{name}.png")
            camera = {"preset": "full_body_35mm", "width": 768, "height": 1344}
            result.update(frames=[{"passes": passes, "camera": camera, "render_seconds": 0.1}], engine="BLENDER_EEVEE",
                          script_seconds=0.1, applied={"missing_morphs": [], "missing_properties": [], "missing_bones": []})
        Path(job["result"]).write_text(json.dumps(result), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")


@pytest.fixture
def blender_settings(settings, tmp_path):
    settings["blender"].update(executable=__file__, external_root=str(tmp_path / "hd" / "pixar"),
                               local_root=str(tmp_path / "ssd3d"))
    return settings


@pytest.fixture
def fake_blender():
    return FakeBlender()


@pytest.fixture
def render3d(studio, blender_settings, config, fake_blender, tmp_path):
    characters = tmp_path / "characters"
    characters.mkdir()
    (characters / "test_mannequin.blend").write_bytes(b"blend")
    return Render3D(studio, fake_blender, characters, config / "morph_catalog", config / "poses", tmp_path / "assembled")


@pytest.fixture
def hybrid(studio, render3d, servers):
    original = servers.get

    def get(url, **kwargs):
        if url.endswith("/object_info/ControlNetLoader"):
            servers.calls.append(("get", url, None))
            from conftest import Response
            names = ["sdxl_depth.safetensors", "sdxl_normal.safetensors"]
            return Response({"ControlNetLoader": {"input": {"required": {"control_net_name": [names]}}}})
        return original(url, **kwargs)

    servers.get = get
    return HybridPipeline(studio, render3d)


@pytest.fixture
def client(studio, render3d):
    return TestClient(create_app(studio, inline_jobs=True, allowed_hosts=("testserver",), render3d=render3d))


# ---------------------------------------------------------------- Blender real
@needs_blender
def test_descoberta_multimalha_no_blender_real(tmp_path):
    settings = paths.read_json(paths.CONFIG_DIR / "settings.json")
    # com as preferências do usuário (como em produção): pega nomes traduzidos e add-ons

    class Studio:
        pass

    studio = Studio()
    studio.settings = settings
    render = Render3D(studio, characters_dir=tmp_path, catalog_dir=tmp_path / "catalog")
    target = tmp_path / "test_mannequin.blend"
    done = subprocess.run([BLENDER, "--background", "--python-exit-code", "1", "--python",
                           str(SCRIPTS / "create_test_mannequin.py"), "--", "--job",
                           _job(tmp_path, {"output": str(target)})], capture_output=True, timeout=600)
    assert done.returncode == 0, done.stdout[-2000:]
    catalog = render.scan("test_mannequin.blend")
    morphs = {(k["mesh"], k["name"]) for k in catalog["shape_keys"] if not k["is_basis"]}
    assert {name for _, name in morphs} == MORPHS
    assert ("mannequin_graft_hair", "GRAFT_hair_length") in morphs
    roles = {m["name"]: m["role"] for m in catalog["meshes"]}
    assert roles["mannequin_body"] == "main" and roles["mannequin_graft_hair"] == "attached"
    assert {"ik_fk", "mustard_outfit_visible", "look_strength"} <= {p["name"] for p in catalog["rig_properties"]}

    persona = paths.read_json(paths.CONFIG_DIR / "personas" / "manequim_3d.json")
    result = render.run_blender("render_passes.py", {"character": str(target), "persona": persona,
                                                     "camera": {"scale": 0.25}, "output_dir": str(tmp_path / "out")})
    passes = result["frames"][0]["passes"]
    assert all(Path(p).read_bytes().startswith(b"\x89PNG") for p in passes.values()) and len(passes) == 4
    assert not any(result["applied"].values())


def _job(folder, data):
    path = folder / "job.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


# ---------------------------------------------------------------- armazenamento e manifesto
def test_usa_o_hd_quando_montado_e_cai_para_o_c(blender_settings):
    assert studio_root(blender_settings) == Path(blender_settings["blender"]["local_root"])
    Path(blender_settings["external_drive"]).mkdir()
    assert studio_root(blender_settings) == Path(blender_settings["blender"]["external_root"])


def test_cai_para_o_c_se_o_hd_recusar_escrita(blender_settings):
    drive = Path(blender_settings["external_drive"])
    drive.mkdir()
    (drive / "pixar").write_text("arquivo no lugar da pasta")
    assert studio_root(blender_settings) == Path(blender_settings["blender"]["local_root"])


def test_render_registra_manifesto_da_trilha_a(studio, render3d, fake_blender):
    result = render3d.render({"persona_id": "manequim_3d", "seed": 7, "morphs": {"BODY_x": 0.5}, "pose": "wave"})
    image = Path(result["files"][0])
    meta = json.loads(image.with_suffix(".json").read_text(encoding="utf-8"))
    assert {"persona_id", "model_family", "preset_tier", "seed", "positive", "negative", "loras", "regions",
            "missing", "warnings", "checkpoint", "created_at", "workflow", "file", "sha256", "approved"} <= set(meta)
    assert meta["source"] == "blender" and meta["seed"] == 7
    assert safety.is_studio_output(image, paths.output_roots(studio.settings))
    folder = Path(result["render_dir"])
    assert safety.is_studio_output(folder / "beauty.png", [folder])
    assert (folder / "manifest.json").is_file()
    assert studio.gallery("manequim_3d")[0]["name"] == image.name
    job = fake_blender.jobs[-1]
    assert job["morphs"] == {"BODY_x": 0.5} and job["pose"]["id"] == "wave" and job["persona"]["declared_age"] == 24
    assert "--disable-autoexec" in fake_blender.commands[-1]


def test_3d_exige_persona_adulta_em_qualquer_tier(studio, render3d, config, write, fake_blender):
    data = paths.read_json(config / "personas" / "manequim_3d.json")
    for change in ({"declared_age": 15}, {"declared_age": None}, {"visual_profile": "a child"}):
        write(config / "personas" / "manequim_3d.json", {**data, **change})
        with pytest.raises(safety.SafetyError):
            render3d.render({"persona_id": "manequim_3d"})
    assert not fake_blender.jobs


def test_personagem_fora_da_pasta_e_recusado(render3d):
    with pytest.raises(ValueError):
        render3d.render({"persona_id": "manequim_3d", "character": "..\\segredo.blend"})


# ---------------------------------------------------------------- híbrido
def test_payload_hibrido(hybrid, servers):
    result = hybrid.run({"persona_id": "exemplo", "character": "test_mannequin.blend", "denoise": 0.9, "seed": 3,
                         "regions": ["face"], "sliders": {"eye_size": 1.0}})
    graph = servers.graphs[-1]
    assert graph["sampler"]["inputs"]["denoise"] == 0.65  # limitado à faixa
    assert graph["sampler"]["inputs"]["positive"] == ["normal_apply", 0]
    assert graph["latent"]["class_type"] == "VAEEncode" and graph["beauty_scale"]["inputs"]["height"] == 1344
    assert graph["depth_apply"]["class_type"] == "ControlNetApplyAdvanced"
    loras = [n["inputs"]["lora_name"] for n in graph.values() if n["class_type"] == "LoraLoader"]
    assert "sliders/eye_size.safetensors" in loras and "style\\stylized_3d.safetensors" in loras
    assert graph["region_face"]["class_type"] == "ZenFaceDetailer" and "region_hands" not in graph
    assert servers.uploads == 3
    posts = [(url, body) for method, url, body in servers.calls if method == "post"]
    order = [url.split("/", 3)[3] for url, _ in posts]
    assert order.index("api/generate") < order.index("prompt") < order.index("free")
    assert posts[order.index("api/generate")][1]["keep_alive"] == 0
    assert posts[order.index("free")][1] == {"unload_models": True, "free_memory": True}
    meta = json.loads(Path(result["files"][0]).with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["source"] == "hybrid" and meta["denoise"] == 0.65


def test_hibrido_sem_normal_e_sem_detailer(hybrid, servers, studio):
    studio.settings["detailer_backend"] = "ausente"
    hybrid.run({"persona_id": "exemplo", "character": "test_mannequin.blend", "use_normal": False, "regions": ["face"]})
    graph = servers.graphs[-1]
    assert "normal_apply" not in graph and "region_face" not in graph
    assert graph["sampler"]["inputs"]["positive"] == ["depth_apply", 0] and servers.uploads == 2


def test_hibrido_barra_tier_restrito_antes_de_renderizar(hybrid, fake_blender, servers):
    with pytest.raises(safety.SafetyError):
        hybrid.run({"persona_id": "exemplo", "character": "test_mannequin.blend", "preset_tier": "tier_1",
                    "prompt": "child"})
    assert not fake_blender.jobs and not servers.graphs


# ---------------------------------------------------------------- API da aba 3D
def test_rotas_3d(client):
    options = client.get("/api/3d/options").json()
    assert options["characters"] == ["test_mannequin.blend"] and len(options["cameras"]) == 6
    catalog = client.get("/api/3d/catalog?character=test_mannequin.blend").json()
    assert catalog["shape_keys"][0]["name"] == "BODY_x"
    assert client.post("/api/3d/scan", json={"character": "test_mannequin.blend"}).status_code == 200
    assert client.post("/api/3d/scan", json={"character": "../x.blend"}).status_code == 400
    job = client.post("/api/3d/render", json={"persona_id": "manequim_3d"}).json()
    assert job["status"] == "done", job["error"]
    depth = job["result"]["frames"][0]["passes"]["depth"]
    assert client.get("/api/3d/pass", params={"path": depth}).status_code == 200
    assert client.get("/api/3d/pass", params={"path": str(CHARACTERS_DIR / "test_mannequin.blend")}).status_code == 404
    offline = client.post("/api/3d/hybrid", json={"persona_id": "manequim_3d"}).json()
    assert offline["status"] in ("done", "error")


def test_api_recusa_cliente_de_outra_maquina(studio, render3d):
    app = create_app(studio, inline_jobs=True, allowed_hosts=("testserver",), render3d=render3d)
    assert TestClient(app, client=("192.168.0.9", 5000)).get("/api/settings").status_code == 403


# ---------------------------------------------------------------- editor
def full_persona():
    return {
        "id": "nova_heroina", "name": "Nova Heroína", "declared_age": 27, "visual_profile": "adult heroine",
        "model_family": "flux_dev", "base_checkpoint": "flux.safetensors", "trigger": "nh",
        "character_model": "test_mannequin.blend", "style_lora": {"file": "style/a.safetensors", "weight": 0.7},
        "character_lora": {"file": "character/b.safetensors", "weight": 1.0},
        "proportion_sliders": {"body_build": 0.5},
        "custom_lora_sliders": [{"id": "ears", "label": "Orelhas", "category": "rosto", "lora_file": "s/e.safetensors",
                                 "min": -1, "max": 1, "step": 0.1, "default": 0.2}],
        "region_detailers": [{"id": "eyes", "label": "Olhos", "detector_model": "bbox/eyes.pt", "denoise": 0.3,
                              "prompt_override": "sharp eyes", "enabled": False}],
        "generation": {"prompt": "smiling", "negative": "blur", "seed": 11, "width": 768, "height": 1024,
                       "steps": 12, "cfg": 3.0},
    }


def test_crud_completo_de_persona(client, config, studio):
    created = client.post("/api/persona/save", json={"persona": full_persona()})
    assert created.status_code == 200, created.json()
    assert (config / "personas" / "nova_heroina.json").is_file()
    assert client.get("/api/persona?id=nova_heroina").json()["custom_lora_sliders"][0]["id"] == "ears"

    plan = studio.plan({"persona_id": "nova_heroina"}, 1)
    assert "smiling" in plan["positive"] and "blur" in plan["negative"]
    assert (plan["preset"]["width"], plan["preset"]["steps"], plan["preset"]["cfg"]) == (768, 12, 3.0)
    assert studio._seed({"persona_id": "nova_heroina"}) == 11

    edited = {**full_persona(), "custom_lora_sliders": [], "region_detailers": [], "name": "Editada"}
    saved = client.post("/api/persona/save", json={"persona": edited, "original_id": "nova_heroina"}).json()
    assert saved["name"] == "Editada" and saved["custom_lora_sliders"] == [] and saved["region_detailers"] == []

    copy = client.post("/api/persona/duplicate", json={"source_id": "nova_heroina", "new_id": "copia"}).json()
    assert copy["id"] == "copia" and copy["name"].endswith("(cópia)")
    assert {p["id"] for p in client.get("/api/personas").json()} >= {"nova_heroina", "copia"}
    assert client.post("/api/persona/duplicate", json={"source_id": "copia", "new_id": "nova_heroina"}).status_code == 400
    assert client.post("/api/persona/duplicate", json={"source_id": "copia", "new_id": "nova-heroina"}).status_code == 400


@pytest.mark.parametrize("change", [
    {"id": "../fora"}, {"name": ""}, {"model_family": "x"}, {"declared_age": "vinte"}, {"character_model": "../a.blend"},
    {"custom_lora_sliders": [{"id": "a", "lora_file": "f", "min": 1, "max": -1}]},
    {"region_detailers": [{"id": "a", "detector_model": ""}]}, {"generation": {"steps": 9999}},
    {"face_reference_image": "C:\\Windows\\win.ini"},
])
def test_persona_invalida_e_recusada(client, config, change):
    response = client.post("/api/persona/save", json={"persona": {**full_persona(), **change}})
    assert response.status_code == 400
    assert not (config / "personas" / "nova_heroina.json").exists()


def test_referencia_de_rosto_vinda_do_render_3d(client, studio):
    job = client.post("/api/3d/render", json={"persona_id": "manequim_3d"}).json()
    image = job["result"]["files"][0]
    candidates = client.get("/api/face-candidates?persona=manequim_3d").json()
    assert any(Path(c["path"]) == Path(image) for c in candidates)
    persona = client.get("/api/persona?id=manequim_3d").json()
    saved = client.post("/api/persona/save", json={"persona": {**persona, "face_reference_image": image},
                                                   "original_id": "manequim_3d"})
    assert saved.status_code == 200, saved.json()
    safety.check(saved.json(), "tier_1", [], saved.json()["face_reference_image"], paths.output_roots(studio.settings))


def test_settings_editavel_e_tipado(client, config, studio):
    assert client.post("/api/settings", json={"hybrid": {"denoise": 0.5},
                                               "families": {"sdxl_tags": {"steps": 20}}}).status_code == 200
    stored = paths.read_json(config / "settings.local.json")
    assert stored["hybrid"]["denoise"] == 0.5 and stored["families"]["sdxl_tags"]["steps"] == 20
    assert studio.settings["hybrid"]["denoise"] == 0.5
    assert client.post("/api/settings", json={"inventada": 1}).status_code == 400
    assert client.post("/api/settings", json={"comfy_url": 5}).status_code == 400
    assert client.post("/api/settings", json={"comfy_url": "http://127.0.0.1:9999/", "detailer_backend": 1}).status_code == 400
    assert studio.client.url == "http://127.0.0.1:8188"  # erro não aplica nada pela metade


def test_settings_aceita_lista(client, config):
    assert client.post("/api/settings", json={"model_dirs": ["D:\\modelos"]}).status_code == 200
    assert paths.read_json(config / "settings.local.json")["model_dirs"] == ["D:\\modelos"]
    assert client.post("/api/settings", json={"model_dirs": "D:\\modelos"}).status_code == 400
