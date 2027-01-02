from local_modules.pixar_studio.core import workflows


def nodes_of(graph, class_type):
    return [n for n in graph.values() if n["class_type"] == class_type]


def test_cadeia_de_loras_pula_zero_e_reporta_ausente(studio, servers):
    result = studio.generate({"persona_id": "exemplo", "seed": 7,
                              "sliders": {"body_build": 1.5, "musculature": -1.0, "eye_size": -2.0, "skin_sss": 0}})
    loras = [(n["inputs"]["lora_name"], n["inputs"]["strength_model"]) for n in nodes_of(servers.graphs[0], "LoraLoader")]
    assert loras == [("style\\stylized_3d.safetensors", 0.8), ("sliders/body_build.safetensors", 1.5),
                     ("sliders/stylization_3d.safetensors", 1.0), ("sliders/eye_size.safetensors", -2.0)]
    assert result["missing"] == ["sliders/musculature.safetensors"]


def test_pesos_sao_limitados(studio):
    persona = studio.persona("exemplo")
    loras, _ = workflows.resolve_loras(persona, studio.settings, {"body_build": 9, "eye_size": -9})
    assert ("sliders/body_build.safetensors", 2.0) in loras and ("sliders/eye_size.safetensors", -2.0) in loras


def test_detailer_por_regiao_encadeado(studio, servers):
    studio.generate({"persona_id": "exemplo", "seed": 1})
    graph = servers.graphs[0]
    assert len(nodes_of(graph, "ZenFaceDetailer")) == 2
    assert graph["region_hands"]["inputs"]["image"] == ["region_face", 0]
    assert graph["region_hands"]["inputs"]["positive"] == ["region_hands_text", 0]
    assert graph["save"]["inputs"]["images"] == ["region_hands", 0]


def test_detailer_desligado_ou_sem_detector_e_pulado(studio, servers):
    studio.generate({"persona_id": "exemplo", "seed": 1, "regions": []})
    assert not nodes_of(servers.graphs[0], "ZenFaceDetailer")
    persona = studio.persona("exemplo")
    persona["region_detailers"] = [{"id": "x", "detector_model": "bbox/nao_existe.pt", "enabled": True}]
    studio.persona = lambda _: persona
    result = studio.generate({"persona_id": "exemplo", "seed": 1})
    assert "bbox/nao_existe.pt" in result["missing"]
    assert servers.graphs[1]["save"]["inputs"]["images"] == ["decode", 0]


def test_familias_e_gguf(studio):
    values = {"checkpoint": "m.gguf", "clip": "c", "clip2": "d", "vae": "v"}
    for family in ("chroma_gguf", "z_image", "flux_dev"):
        nodes, _, _ = workflows.base_graph(family, values)
        assert nodes["unet"]["class_type"] == "UnetLoaderGGUF" and "weight_dtype" not in nodes["unet"]["inputs"]
    nodes, _, _ = workflows.base_graph("chroma_gguf", {**values, "checkpoint": "m.safetensors"})
    assert nodes["unet"]["class_type"] == "UNETLoader"


def test_todas_as_ligacoes_apontam_para_nos_existentes(studio, servers):
    for family in ("sdxl_tags", "chroma_gguf", "z_image", "flux_dev"):
        studio.generate({"persona_id": "exemplo", "seed": 1, "model_family": family})
    for graph in servers.graphs:
        for node in graph.values():
            for value in node["inputs"].values():
                if isinstance(value, list):
                    assert value[0] in graph
                else:
                    assert not str(value).startswith(("$", "{{"))


def test_consistencia_por_familia(studio, servers):
    studio.generate({"persona_id": "exemplo", "seed": 1})
    name = studio.gallery("exemplo")[0]["name"]
    studio.consistency({"persona_id": "exemplo", "seed": 2, "face_image": name})
    assert nodes_of(servers.graphs[-1], "IPAdapterFaceID")
    studio.consistency({"persona_id": "exemplo", "seed": 2, "face_image": name, "model_family": "flux_dev"})
    assert nodes_of(servers.graphs[-1], "ApplyPulidFlux")


def test_dataset_turnaround(studio, tmp_path):
    result = studio.dataset({"persona_id": "exemplo", "seed": 3})
    assert result["count"] == 18
    folder = next((tmp_path / "ssd" / "exemplo").glob("dataset_*/10_explorer-ex character"))
    assert len(list(folder.glob("*.png"))) == 18 and len(list(folder.glob("*.txt"))) == 18
