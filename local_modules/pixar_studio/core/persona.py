"""Leitura das personas em `config/personas/*.json`."""

from local_modules.pixar_studio.core import paths

FAMILIES = ("sdxl_tags", "chroma_gguf", "z_image", "flux_dev")


def list_personas(directory=None):
    personas = []
    for file in sorted((directory or paths.CONFIG_DIR / "personas").glob("*.json")):
        try:
            personas.append(validate(paths.read_json(file)))
        except (ValueError, TypeError, KeyError) as exc:
            personas.append({"id": file.stem, "error": f"{file.name}: {exc}"})
    return personas


def get_persona(persona_id, directory=None):
    for persona in list_personas(directory):
        if persona["id"] == persona_id:
            if "error" in persona:
                raise ValueError(persona["error"])
            return persona
    raise ValueError(f"Persona desconhecida: {persona_id}")


def validate(data):
    for key in ("id", "name", "model_family", "base_checkpoint"):
        if not data.get(key):
            raise ValueError(f"campo obrigatório ausente: {key}")
    if data["model_family"] not in FAMILIES:
        raise ValueError(f"model_family inválida: {data['model_family']}")
    data.setdefault("visual_profile", "")
    data.setdefault("proportion_sliders", {})
    data.setdefault("custom_lora_sliders", [])
    data.setdefault("region_detailers", [])
    return data
