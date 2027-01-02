"""Preenche os templates API do ComfyUI e monta as cadeias dinâmicas."""

import copy

from local_modules.pixar_studio.core import paths

SLIDER_MIN, SLIDER_MAX = -2.0, 2.0


def template(name):
    return paths.read_json(paths.WORKFLOW_DIR / name)


def fill(node, values, links):
    """`{{x}}` vira o valor (mantendo o tipo); `$X` vira a ligação entre nós."""
    if isinstance(node, dict):
        return {k: fill(v, values, links) for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v, values, links) for v in node]
    if isinstance(node, str):
        if node.startswith("{{") and node.endswith("}}"):
            return values[node[2:-2]]
        if node.startswith("$") and node[1:] in links:
            return list(links[node[1:]])
    return node


def _clamp(value, low=SLIDER_MIN, high=SLIDER_MAX):
    low, high = max(SLIDER_MIN, float(low)), min(SLIDER_MAX, float(high))
    return max(low, min(high, float(value)))


def _lora_entry(spec):
    if not spec:
        return None
    if isinstance(spec, str):
        return spec, 1.0
    return spec["file"], float(spec.get("weight", 1.0))


def resolve_loras(persona, settings, overrides=None, available=None):
    """Lista `(arquivo, peso)` na ordem style, character, proporções e custom.

    Peso 0 é pulado. Arquivo fora de `available` é reportado, sem interromper.
    `available=None` significa "não foi possível listar": nada é descartado.
    """
    overrides = overrides or {}
    wanted = [e for e in (_lora_entry(persona.get("style_lora")), _lora_entry(persona.get("character_lora"))) if e]
    mapping = {**settings.get("slider_loras", {}), **persona.get("slider_loras", {})}
    for name, default in persona.get("proportion_sliders", {}).items():
        weight = _clamp(overrides.get(name, default))
        if weight and mapping.get(name):
            wanted.append((mapping[name], weight))
    for slider in persona.get("custom_lora_sliders", []):
        weight = _clamp(overrides.get(slider["id"], slider.get("default", 0.0)),
                        slider.get("min", SLIDER_MIN), slider.get("max", SLIDER_MAX))
        if weight:
            wanted.append((slider["lora_file"], weight))

    known = None if available is None else {str(a).replace("\\", "/").lower(): a for a in available}
    loras, missing = [], []
    for file, weight in wanted:
        if not weight:
            continue
        if known is None:
            loras.append((file, weight))
            continue
        real = known.get(file.replace("\\", "/").lower())
        if real is None:
            missing.append(file)
        else:
            loras.append((real, weight))  # o ComfyUI exige o nome exato da lista dele
    return loras, missing


def base_graph(family, values):
    loader = copy.deepcopy(template("loaders.json")[family])
    nodes = fill(loader["nodes"], values, {})
    if values["checkpoint"].lower().endswith(".gguf"):
        for node in nodes.values():
            if node["class_type"] == "UNETLoader":
                node["class_type"] = "UnetLoaderGGUF"
                node["inputs"].pop("weight_dtype", None)
    elif family == "chroma_gguf":
        nodes["unet"] = {"class_type": "UNETLoader",
                         "inputs": {"unet_name": values["checkpoint"], "weight_dtype": "default"}}
    return nodes, {"MODEL": loader["model"], "CLIP": loader["clip"], "VAE": loader["vae"]}, loader["latent_class"]


def build_t2i(family, values, loras, detailers=(), consistency=None, upscale_model="",
              detailer_backend="zenface", template_name="t2i_character_sliders.json"):
    nodes, links, latent_class = base_graph(family, values)

    for index, (file, weight) in enumerate(loras):
        key = f"lora_{index}"
        nodes[key] = {"class_type": "LoraLoader", "inputs": {
            "model": list(links["MODEL"]), "clip": list(links["CLIP"]), "lora_name": file,
            "strength_model": weight, "strength_clip": weight}}
        links["MODEL"], links["CLIP"] = [key, 0], [key, 1]

    if consistency:
        nodes.update(fill(consistency["nodes"], values, links))
        links["MODEL"] = consistency["model"]

    links["POSITIVE"] = ["positive", 0]
    if family == "flux_dev":
        nodes["guidance"] = {"class_type": "FluxGuidance",
                             "inputs": {"conditioning": ["positive", 0], "guidance": values["guidance"]}}
        links["POSITIVE"] = ["guidance", 0]
    links["NEGATIVE"] = ["negative", 0]
    links["IMAGE"] = ["decode", 0]

    body = template(template_name)
    save = body.pop("save")
    values = {**values, "latent_class": latent_class}
    nodes.update(fill(body, values, links))

    adapters = template("detailers.json")
    adapter = adapters.get(detailer_backend)
    for region in detailers if adapter else []:
        rid = f"region_{region['id']}"
        positive = links["POSITIVE"]
        if region.get("prompt_override"):
            nodes[f"{rid}_text"] = {"class_type": "CLIPTextEncode", "inputs": {
                "clip": list(links["CLIP"]), "text": region["prompt_override"]}}
            positive = [f"{rid}_text", 0]
        local = {**values, "detector": region["detector_model"], "denoise": float(region.get("denoise", 0.4))}
        nodes[f"{rid}_detector"] = fill(adapter["detector"], local, links)
        nodes[rid] = fill(adapter["detailer"], local,
                          {**links, "POSITIVE": positive, "DETECTOR": [f"{rid}_detector", 0]})
        links["IMAGE"] = [rid, adapter.get("image_output", 0)]

    if upscale_model:
        nodes["upscale_loader"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": upscale_model}}
        nodes["upscale"] = {"class_type": "ImageUpscaleWithModel", "inputs": {
            "upscale_model": ["upscale_loader", 0], "image": list(links["IMAGE"])}}
        links["IMAGE"] = ["upscale", 0]

    nodes["save"] = fill(save, values, links)
    return nodes
