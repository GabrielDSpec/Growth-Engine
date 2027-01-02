import pytest

from local_modules.pixar_studio.core import paths, prompt_composer, safety
from local_modules.pixar_studio.core.video_bridge import VideoBridge

PERSONA = {"id": "p", "name": "P", "visual_profile": "adult stylized character", "declared_age": 25}


def test_tags_contra_prosa():
    selections = [{"category": "pose", "tags": "standing, (smile:1.2)", "prose": ""}]
    tagged = prompt_composer.compose(PERSONA, "sdxl_tags", selections, "red scarf", "masterpiece")
    assert tagged == "masterpiece, adult stylized character, standing, (smile:1.2), red scarf"
    prose = prompt_composer.compose(PERSONA, "flux_dev", selections, "red scarf", "masterpiece")
    assert prose == "adult stylized character. Pose: standing, (smile:1.2). red scarf."


def test_saida_hd_e_fallback(settings, tmp_path):
    assert paths.output_dir(settings, "Ana Maria") == tmp_path / "ssd" / "ana-maria"
    (tmp_path / "hd").mkdir()
    assert paths.output_dir(settings, "ana") == tmp_path / "hd" / "out" / "ana"
    with pytest.raises(ValueError):
        paths.output_dir(settings, "../..")


def test_sequencia_de_vram(studio, servers):
    studio.generate({"persona_id": "exemplo", "seed": 1})
    studio.client.free_vram()
    posts = [(url.split(":", 2)[2], body) for method, url, body in servers.calls if method == "post"]
    assert posts[0] == ("11434/api/generate", {"model": "qwen2.5vl:7b", "keep_alive": 0})
    assert posts[1][0] == "8188/prompt"
    assert posts[-1] == ("8188/free", {"unload_models": True, "free_memory": True})


@pytest.mark.parametrize("text", ["a child", "loli", "12 years old", "aged 15", "menina", "(teen:1.3)", "school_girl"])
def test_menor_em_tier_restrito_e_bloqueado(text):
    with pytest.raises(safety.SafetyError):
        safety.check(PERSONA, "tier_1", [text])


def test_travas():
    safety.check(PERSONA, "tier_0", ["a child playing in the park"])
    safety.check(PERSONA, "tier_2", ["30 years old explorer"])
    with pytest.raises(safety.SafetyError):
        safety.check(PERSONA, "tier_0", ["child, nsfw"])
    with pytest.raises(safety.SafetyError):
        safety.check({**PERSONA, "declared_age": None}, "tier_1", ["explorer"])


def test_rosto_real_bloqueado_acima_de_tier_0(tmp_path):
    photo = tmp_path / "foto.png"
    photo.write_bytes(b"x")
    safety.check(PERSONA, "tier_0", ["explorer"], photo, [tmp_path])
    with pytest.raises(safety.SafetyError):
        safety.check(PERSONA, "tier_1", ["explorer"], photo, [tmp_path])


def test_cliente_nao_forca_item_de_outro_tier(studio):
    with pytest.raises(ValueError):
        studio.plan({"persona_id": "exemplo", "selections": [{"category": "pose", "tags": "inventado"}]}, 1)


def image_of(studio):
    studio.generate({"persona_id": "exemplo", "seed": 1})
    return studio.gallery("exemplo")[0]["name"]


def test_wan_com_motion_loras_e_audio_ltx(studio, servers):
    name = image_of(studio)
    servers.calls.clear()
    result = VideoBridge(studio).animate({
        "persona_id": "exemplo", "image": name, "duration": 8, "audio": True, "camera": "slow dolly in",
        "motion_loras": [{"high": "spin_h.safetensors", "low": "spin_l.safetensors", "weight": 0.7},
                         {"file": "ausente.safetensors"}]})
    wan, ltx = servers.graphs[-2], servers.graphs[-1]
    assert wan["high"]["class_type"] == wan["low"]["class_type"] == "UnetLoaderGGUF"
    assert wan["high_lora_0"]["inputs"]["lora_name"] == "lightx2v_high_noise.safetensors"
    assert wan["low_lora_1"]["inputs"] == {"model": ["low_lora_0", 0], "lora_name": "spin_l.safetensors", "strength_model": 0.7}
    assert wan["i2v"]["inputs"]["length"] == 129
    assert wan["sample_high"]["inputs"]["steps"] == 6 and wan["sample_high"]["inputs"]["end_at_step"] == 3
    assert ltx["freeze"]["class_type"] == "LTXVFreezeLatent" and ltx["audio_latent"]["inputs"]["frames_number"] == 129
    assert result["missing"] == ["ausente.safetensors"] * 2 and len(result["files"]) == 2
    posts = [url.rsplit("8188", 1)[-1] for m, url, _ in servers.calls if m == "post" and "8188" in url]
    assert posts.count("/free") == 2 and posts.index("/free") < posts.index("/prompt")


def test_wangp_usa_settings_exportado(studio, tmp_path):
    name = image_of(studio)
    (tmp_path / "wgp.py").write_text("")
    (tmp_path / "t.json").write_text('{"model_type": "i2v_2_2"}')
    studio.settings["video"].update(backend="wangp", wangp_dir=str(tmp_path), wangp_settings_template=str(tmp_path / "t.json"))
    seen = {}

    def runner(command, **kwargs):
        from pathlib import Path
        import json
        seen.update(json.loads(Path(command[3]).read_text()))
        out = Path(command[-1])
        out.mkdir()
        (out / "v.mp4").write_bytes(b"mp4")

    VideoBridge(studio, runner=runner).animate({"persona_id": "exemplo", "image": name})
    assert seen["model_type"] == "i2v_2_2" and seen["video_length"] == 81 and seen["image_start"].endswith(name)


def test_anima_so_imagem_do_estudio(studio, tmp_path):
    folder = paths.output_dir(studio.settings, "exemplo")
    (folder / "foto.png").write_bytes(b"x")
    with pytest.raises(ValueError):
        VideoBridge(studio).animate({"persona_id": "exemplo", "image": "foto.png"})
    with pytest.raises(ValueError):
        studio.resolve_output("exemplo", "../../config/settings.json")
