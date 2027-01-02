"""Rotas da Biblioteca e o "Aplicar na Persona / Settings"."""

from pathlib import Path

from local_modules.pixar_studio.core import model_hub, paths
from local_modules.pixar_studio.core.model_hub import HubError

# tipos cujo nome no ComfyUI leva a subpasta
_PREFIX = {"lora_style": "style/", "lora_character": "character/", "lora_slider": "sliders/", "lora_motion": "motion/",
           "detector": "bbox/"}


def comfy_name(job):
    return _PREFIX.get(job["request"]["kind"], "") + Path(job["files"][0]).name


def targets(job):
    """Destinos válidos para um download concluído: `[(id, rótulo, precisa_de_persona)]`."""
    kind, name = job["request"]["kind"], Path(job["files"][0]).name.lower()
    if kind in ("checkpoint", "diffusion_model", "gguf"):
        out = [("base_checkpoint", "Checkpoint da persona", True)]
        if "wan" in name:
            out += [("video.wan_high", "Settings: Wan high noise", False), ("video.wan_low", "Settings: Wan low noise", False)]
        if "ltx" in name:
            out.append(("video.ltx_checkpoint", "Settings: checkpoint LTX", False))
        return out
    if kind == "lora_style":
        return [("style_lora", "Style LoRA da persona", True)]
    if kind == "lora_character":
        return [("character_lora", "Character LoRA da persona", True)]
    if kind == "lora_slider":
        return [("custom_slider", "Novo slider da persona", True)]
    if kind == "lora_motion":
        return [("video.lightx2v_high", "Settings: Lightx2v high", False),
                ("video.lightx2v_low", "Settings: Lightx2v low", False)]
    if kind == "detector":
        return [("detector", "Novo detailer da persona", True)]
    if kind == "controlnet":
        return [("controlnet.depth", "Settings: ControlNet Depth (família da persona)", True),
                ("controlnet.normal", "Settings: ControlNet Normal (família da persona)", True)]
    if kind == "upscale":
        return [("upscale_model", "Settings: modelo de upscale", False)]
    if kind == "vae":
        return [("family.vae", "Settings: VAE da família da persona", True),
                ("video.wan_vae", "Settings: VAE do Wan", False)]
    if kind == "text_encoder":
        return [("family.clip", "Settings: encoder da família da persona", True),
                ("video.wan_clip", "Settings: encoder do Wan", False),
                ("video.ltx_text_encoder", "Settings: encoder do LTX", False)]
    if kind == "3d_character" and name.endswith((".blend", ".glb", ".gltf", ".fbx")):
        return [("character_model", "Personagem 3D da persona", True)]
    return []


def apply(editor, job, target, persona_id=""):
    if job["status"] != "done" or not job["files"]:
        raise HubError("O download ainda não terminou.")
    match = next((t for t in targets(job) if t[0] == target), None)
    if not match:
        raise HubError("Destino não aceita este tipo de arquivo.")
    persona = None
    if match[2]:
        if not persona_id:
            raise HubError("Escolha uma persona.")
        persona = editor.studio.persona(persona_id)
    name = comfy_name(job)
    section, _, key = target.partition(".")

    if section == "video":
        editor.save_settings({"video": {key: name}})
    elif section == "upscale_model":
        editor.save_settings({"upscale_model": name})
    elif section == "controlnet":
        family = persona["model_family"]
        if family not in editor.studio.settings["hybrid"]["controlnet"]:
            raise HubError(f"settings.json não tem hybrid.controlnet.{family}.")
        editor.save_settings({"hybrid": {"controlnet": {family: {key: name}}}})
    elif section == "family":
        family = persona["model_family"]
        if key not in editor.studio.settings["families"][family]:
            raise HubError(f"A família {family} não usa {key}.")
        editor.save_settings({"families": {family: {key: name}}})
    else:
        stem = paths.slugify(Path(name).stem) or "item"
        if target == "base_checkpoint":
            change = {"base_checkpoint": name}
        elif target == "character_model":
            change = {"character_model": Path(name).name}
        elif target in ("style_lora", "character_lora"):
            change = {target: {"file": name, "weight": 0.8}}
        elif target == "custom_slider":
            if any(s["lora_file"] == name for s in persona["custom_lora_sliders"]):
                return {"applied": target, "value": name}
            change = {"custom_lora_sliders": [*persona["custom_lora_sliders"], {
                "id": stem, "label": stem, "category": "geral", "lora_file": name,
                "min": -2.0, "max": 2.0, "step": 0.1, "default": 0.0}]}
        else:
            if any(r["detector_model"] == name for r in persona["region_detailers"]):
                return {"applied": target, "value": name}
            change = {"region_detailers": [*persona["region_detailers"], {
                "id": stem, "label": stem, "detector_model": name, "denoise": 0.4, "prompt_override": "",
                "enabled": True}]}
        editor.save_persona(change, persona_id)
    return {"applied": target, "value": name}


def add_routes(api, studio, editor, downloads):
    hub, config_dir = downloads.hub, Path(studio.library.config_dir)

    def packs():
        try:
            return paths.read_json(config_dir / "model_packs" / "starter_packs.json")["packs"]
        except (OSError, KeyError, TypeError) as exc:
            raise HubError(f"starter_packs.json ausente ou inválido: {exc}") from exc

    def view(job):
        out = downloads.public(job)
        out["targets"] = [{"id": i, "label": label, "persona": needs} for i, label, needs in targets(job)] \
            if job["status"] == "done" and job["files"] else []
        return out

    @api.get("/hub/search")
    def search(provider: str, q: str = "", kind: str = "checkpoint", limit: int = 20):
        return hub.search(provider, q, kind, limit)

    @api.get("/hub/files")
    def files(provider: str, id: str, kind: str = "checkpoint"):
        return hub.files(provider, id, kind)

    @api.get("/hub/paths")
    def hub_paths():
        roots = model_hub.disk_roots(studio.settings)
        return {"ssd": str(roots["ssd"]), "hd": str(roots["hd"]), "hd_mounted": model_hub.hd_mounted(studio.settings),
                "yaml": str(model_hub.write_extra_model_paths(studio.settings, config_dir)), "kinds": model_hub.KINDS}

    @api.get("/hub/config")
    def config():
        return hub.config()

    @api.post("/hub/config")
    def save_config(payload: dict):
        return hub.save_config(payload)

    @api.get("/hub/queue")
    def queue():
        return [view(downloads.get(j["id"])) for j in downloads.list()]

    @api.post("/hub/download", status_code=202)
    def download(payload: dict):
        fields = ("provider", "item_id", "file", "kind", "disk", "sha256", "filename", "label")
        given = {k: str(payload[k]) for k in fields if payload.get(k)}
        if "provider" not in given or "item_id" not in given:
            raise HubError("provider e item_id são obrigatórios.")
        return downloads.add(**given)

    @api.post("/hub/queue/cancel")
    def cancel(payload: dict):
        return downloads.cancel(payload.get("id", ""))

    @api.post("/hub/queue/resume")
    def resume(payload: dict):
        return downloads.resume(payload.get("id", ""))

    @api.post("/hub/queue/remove")
    def remove(payload: dict):
        return downloads.remove(payload.get("id", ""))

    @api.get("/hub/packs")
    def list_packs():
        return packs()

    @api.post("/hub/packs/install", status_code=202)
    def install(payload: dict):
        pack = next((p for p in packs() if p.get("id") == payload.get("id")), None)
        if not pack:
            raise HubError("Pack desconhecido.")
        added = [downloads.add(i["provider"], i["item"], i.get("file", ""), i["kind"],
                               payload.get("disk") or i.get("disk", "ssd"), i.get("sha256", ""), i.get("filename", ""),
                               i.get("filename") or f"{i['item'].rsplit('/', 1)[-1]} · {i['file'].rsplit('/', 1)[-1]}")
                 for i in pack["items"]]
        return {"added": len(added)}

    @api.post("/hub/apply")
    def apply_route(payload: dict):
        return apply(editor, downloads.get(payload.get("job_id", "")), payload.get("target", ""),
                     payload.get("persona_id", ""))
