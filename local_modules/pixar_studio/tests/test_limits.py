"""Teto de tier, HD obrigatório, assets 3D externos e gravação das settings."""

import json

import pytest

from local_modules.pixar_studio.core import model_hub, paths, workflows
from local_modules.pixar_studio.core.config_editor import ConfigEditor
from local_modules.pixar_studio.core.render3d import Render3D, studio_root


def test_settings_versionadas_vem_em_tier_0():
    assert paths.read_json(paths.CONFIG_DIR / "settings.json")["max_tier"] == "tier_0"


@pytest.mark.parametrize("limit", ["tier_0", None])
def test_tier_acima_do_limite_e_recusado(studio, limit):
    studio.settings["max_tier"] = limit
    with pytest.raises(ValueError, match="max_tier"):
        studio.plan({"persona_id": "exemplo", "preset_tier": "tier_1"}, 1)
    assert studio.plan({"persona_id": "exemplo"}, 1)["tier"] == "tier_0"


def test_interface_grava_so_no_local_e_nao_eleva_o_tier(studio):
    editor = ConfigEditor(studio)
    base = studio.library.config_dir / "settings.json"
    before = base.read_bytes()
    studio.settings["max_tier"] = "tier_0"
    with pytest.raises(ValueError, match="max_tier"):
        editor.save_settings({"max_tier": "tier_3"})
    editor.save_settings({"max_tier": "tier_0", "hybrid": {"denoise": 0.3}})
    local = json.loads((studio.library.config_dir / "settings.local.json").read_text(encoding="utf-8"))
    assert local == {"hybrid": {"denoise": 0.3}} and base.read_bytes() == before


def test_sem_o_hd_nada_cai_para_o_c(settings, tmp_path):
    settings.update(require_external=True, external_marker=str(tmp_path / "hd" / ".marca"))
    settings["blender"].update(local_root=str(tmp_path / "ssd3d"), external_root=str(tmp_path / "hd" / "3d"))
    (tmp_path / "hd").mkdir()  # outra unidade na mesma letra: sem a marca não vale
    for call in (lambda: paths.output_dir(settings, "ana"), lambda: studio_root(settings),
                 lambda: model_hub.destination(settings, "checkpoint", "ssd"),
                 lambda: model_hub.destination(settings, "hdri")):
        with pytest.raises(ValueError, match="HD externo"):
            call()
    assert not (tmp_path / "ssd").exists() and not (tmp_path / "ssd3d").exists()
    (tmp_path / "hd" / ".marca").write_text("ok")
    assert paths.output_dir(settings, "ana") == tmp_path / "hd" / "out" / "ana"


def test_assets_3d_externos(studio, tmp_path):
    root = tmp_path / "assets_hd"
    studio.settings["assets_3d_root"] = str(root)
    assert model_hub.destination(studio.settings, "3d_character")[0] == root / "characters"
    (root / "characters").mkdir(parents=True)
    (root / "characters" / "heroi_hd.glb").write_bytes(b"glb")
    render = Render3D(studio)
    assert "heroi_hd.glb" in render.characters()
    assert render.character_path("heroi_hd.glb") == root / "characters" / "heroi_hd.glb"
    assert render.assembled_dir == root / "assembled"


def test_galeria_nao_duplica_quando_as_duas_raizes_sao_a_mesma(studio, write):
    studio.settings["local_output_root"] = studio.settings["external_output_root"]
    write(paths.Path(studio.settings["external_output_root"]) / "exemplo" / "a.png", "x")
    assert [entry["name"] for entry in studio.gallery("exemplo")] == ["a.png"]


def test_adaptador_facedetailer_monta_o_grafo(studio):
    graph = workflows.build_t2i("sdxl_tags", {
        "checkpoint": "a.safetensors", "positive": "p", "negative": "n", "seed": 1, "width": 512, "height": 512,
        "steps": 8, "cfg": 2.0, "sampler": "euler", "scheduler": "karras"}, [],
        [{"id": "face", "detector_model": "bbox/face_yolov8m.pt", "denoise": 0.4}], detailer_backend="facedetailer")
    assert graph["region_face"]["class_type"] == "FaceDetailer"
    assert graph["region_face"]["inputs"]["bbox_detector"] == ["region_face_detector", 0]
    assert graph["save"]["inputs"]["images"] == ["region_face", 0]
