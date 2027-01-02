"""Criação e edição de personas e de `settings.json` pela interface web."""

import json
import os
import re
from pathlib import Path

from local_modules.pixar_studio import MODULE_ROOT
from local_modules.pixar_studio.core import paths
from local_modules.pixar_studio.core.persona import FAMILIES, validate
from local_modules.pixar_studio.core.render3d import studio_root
from local_modules.pixar_studio.core.workflows import SLIDER_MAX, SLIDER_MIN

ASSETS_DIR = MODULE_ROOT / "assets"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")
_GENERATION = {"width": (256, 2048, int), "height": (256, 2048, int), "steps": (1, 150, int), "cfg": (0.0, 30.0, float),
               "seed": (0, 2**32 - 1, int)}


def _fail(message):
    raise ValueError(message)


def _num(value, label, low, high, kind=float):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        _fail(f"{label}: número entre {low} e {high}.")
    if kind is int and int(value) != value:
        _fail(f"{label}: número inteiro.")
    return kind(value)


def _text(value, label, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str) or (required and not value.strip()):
        _fail(f"{label}: texto obrigatório." if required else f"{label}: deve ser texto.")
    return value.strip()


def _unique_id(entry, seen, label):
    ident = _text(entry.get("id"), f"{label}.id", True)
    if not re.match(r"^[A-Za-z0-9_-]{1,60}$", ident) or ident in seen:
        _fail(f"{label}: id inválido ou repetido: {ident}")
    seen.add(ident)
    return ident


def _lora(value, label):
    if not value:
        return None
    if isinstance(value, str):
        value = {"file": value}
    if not str(value.get("file") or "").strip():
        return None
    weight = value.get("weight", 1.0)
    return {"file": _text(value["file"], label, True), "weight": _num(weight, f"{label}.weight", -2.0, 2.0)}


def clean_persona(data):
    """Valida e normaliza. Campos desconhecidos são preservados."""
    out = {k: v for k, v in data.items() if k != "error"}
    out["id"] = _text(out.get("id"), "id", True)
    if not _ID.match(out["id"]):
        _fail("id: use letras minúsculas, números, _ e - (até 60).")
    out["name"] = _text(out.get("name"), "name", True)
    out["base_checkpoint"] = _text(out.get("base_checkpoint"), "base_checkpoint", True)
    if out.get("model_family") not in FAMILIES:
        _fail(f"model_family: use {', '.join(FAMILIES)}.")
    age = out.get("declared_age")
    out["declared_age"] = None if age in (None, "") else _num(age, "declared_age", 0, 200, int)
    for key in ("visual_profile", "trigger", "character_model"):
        out[key] = _text(out.get(key), key)
    if out["character_model"] and Path(out["character_model"]).name != out["character_model"]:
        _fail("character_model: informe só o nome do arquivo em assets/3d/characters.")
    out["style_lora"] = _lora(out.get("style_lora"), "style_lora")
    out["character_lora"] = _lora(out.get("character_lora"), "character_lora")
    out["face_reference_image"] = _text(out.get("face_reference_image"), "face_reference_image") or None

    out["proportion_sliders"] = {_text(k, "proportion_sliders", True): _num(v, k, SLIDER_MIN, SLIDER_MAX)
                                 for k, v in (out.get("proportion_sliders") or {}).items()}
    if "slider_loras" in out:
        out["slider_loras"] = {k: _text(v, f"slider_loras.{k}") for k, v in (out["slider_loras"] or {}).items() if v}

    seen, sliders = set(), []
    for entry in out.get("custom_lora_sliders") or []:
        ident = _unique_id(entry, seen, "custom_lora_sliders")
        low = _num(entry.get("min", SLIDER_MIN), f"{ident}.min", SLIDER_MIN, SLIDER_MAX)
        high = _num(entry.get("max", SLIDER_MAX), f"{ident}.max", SLIDER_MIN, SLIDER_MAX)
        if low >= high:
            _fail(f"{ident}: min precisa ser menor que max.")
        sliders.append({**entry, "id": ident, "label": _text(entry.get("label"), f"{ident}.label") or ident,
                        "category": _text(entry.get("category"), f"{ident}.category") or "geral",
                        "lora_file": _text(entry.get("lora_file"), f"{ident}.lora_file", True), "min": low, "max": high,
                        "step": _num(entry.get("step", 0.1), f"{ident}.step", 0.01, 2.0),
                        "default": _num(entry.get("default", 0.0), f"{ident}.default", low, high)})
    out["custom_lora_sliders"] = sliders

    seen, regions = set(), []
    for entry in out.get("region_detailers") or []:
        ident = _unique_id(entry, seen, "region_detailers")
        regions.append({**entry, "id": ident, "label": _text(entry.get("label"), f"{ident}.label") or ident,
                        "detector_model": _text(entry.get("detector_model"), f"{ident}.detector_model", True),
                        "denoise": _num(entry.get("denoise", 0.4), f"{ident}.denoise", 0.0, 1.0),
                        "prompt_override": _text(entry.get("prompt_override"), f"{ident}.prompt_override"),
                        "enabled": bool(entry.get("enabled"))})
    out["region_detailers"] = regions

    for key, limits in (("morph_sliders", (-10.0, 10.0)), ("bone_scales", (0.5, 1.5))):
        if key in out:
            out[key] = {k: _num(v, f"{key}.{k}", *limits) for k, v in (out[key] or {}).items()}
    if "rig_properties" in out:
        values = out["rig_properties"] or {}
        if not isinstance(values, dict) or not all(isinstance(v, (bool, int, float, str)) for v in values.values()):
            _fail("rig_properties: objeto com valores simples.")
    if "generation" in out:
        generation = {}
        for key, value in (out["generation"] or {}).items():
            if value in (None, ""):
                continue
            if key in ("prompt", "negative"):
                generation[key] = _text(value, key)
            elif key in _GENERATION:
                low, high, kind = _GENERATION[key]
                generation[key] = _num(value, f"generation.{key}", low, high, kind)
            else:
                _fail(f"generation: campo desconhecido {key}.")
        out["generation"] = generation
    return validate(out)


class ConfigEditor:
    def __init__(self, studio):
        self.studio = studio

    # ---------------------------------------------------------------- personas
    @property
    def persona_dir(self):
        return Path(self.studio.persona_dir or paths.CONFIG_DIR / "personas")

    def _files(self):
        """`{id: arquivo}`, mesmo quando o nome do arquivo difere do id."""
        found = {}
        for file in sorted(self.persona_dir.glob("*.json")):
            try:
                found[paths.read_json(file)["id"]] = file
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return found

    def _write(self, path, data):
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)

    def _check_face(self, reference, previous):
        """Aceita imagens das saídas do estúdio, dos renders ou de assets/. Quem libera tier restrito é `safety`."""
        if not reference or reference == previous:
            return reference
        path = Path(reference).resolve()
        roots = [*paths.output_roots(self.studio.settings), ASSETS_DIR, studio_root(self.studio.settings)]
        if (path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file()
                or not any(path.is_relative_to(Path(r).resolve()) for r in roots)):
            _fail("face_reference_image: escolha uma imagem de outputs/, de um render 3D ou de assets/.")
        return str(path)

    def save_persona(self, data, original_id=None):
        """`original_id` vazio cria; senão edita (o id pode mudar se estiver livre)."""
        files = self._files()
        if original_id and original_id not in files:
            _fail(f"Persona desconhecida: {original_id}")
        previous = paths.read_json(files[original_id]) if original_id else {}
        merged = clean_persona({**previous, **data})
        ident = merged["id"]
        if ident != original_id:
            slugs = {paths.slugify(other) for other in files if other != original_id}
            if paths.slugify(ident) in slugs or (self.persona_dir / f"{ident}.json").exists():
                _fail(f"Já existe uma persona com o id {ident} (ou que usa a mesma pasta de saída).")
        merged["face_reference_image"] = self._check_face(merged["face_reference_image"],
                                                          previous.get("face_reference_image"))
        self.persona_dir.mkdir(parents=True, exist_ok=True)
        target = files[original_id] if ident == original_id else self.persona_dir / f"{ident}.json"
        self._write(target, merged)
        if original_id and ident != original_id:
            files[original_id].unlink()
        return merged

    def duplicate_persona(self, source_id, new_id, name=""):
        source = self.studio.persona(source_id)
        return self.save_persona({**source, "id": new_id, "name": name or f"{source['name']} (cópia)"})

    def face_candidates(self, persona_id):
        found = [{"path": str(Path(item["dir"]) / item["name"]), "label": f"galeria: {item['name']}"}
                 for item in self.studio.gallery(persona_id) if not item["video"]] if persona_id else []
        found += [{"path": str(f), "label": f"assets: {f.relative_to(ASSETS_DIR).as_posix()}"}
                  for f in sorted(ASSETS_DIR.rglob("*")) if f.suffix.lower() in IMAGE_SUFFIXES]
        return found

    # ---------------------------------------------------------------- settings
    def save_settings(self, changes):
        """Só altera chaves que já existem, mantendo o tipo. Grava sempre em `settings.local.json`
        (ignorado pelo Git); o `settings.json` versionado nunca é tocado pela interface.
        `max_tier` só muda editando o arquivo à mão.
        """
        local_file = Path(self.studio.library.config_dir) / "settings.local.json"
        local = paths.read_json(local_file) if local_file.is_file() else {}

        def apply(change, live, stored, trail):
            if not isinstance(change, dict):
                _fail("settings: envie um objeto.")
            for key, value in change.items():
                label = ".".join([*trail, key])
                if key not in live:
                    if trail[-1:] != ["slider_loras"] or not isinstance(value, str):
                        _fail(f"Chave desconhecida em settings: {label}")
                    current = ""
                else:
                    current = live[key]
                if label == "max_tier":
                    if value != current:
                        _fail("max_tier só pode ser alterado editando config/settings.local.json.")
                    continue
                if isinstance(current, dict):
                    apply(value, current, stored.setdefault(key, {}), [*trail, key])
                    continue
                numeric = (int, float)
                if isinstance(current, bool) != isinstance(value, bool) or not (
                        isinstance(value, type(current)) or (isinstance(current, numeric) and isinstance(value, numeric))):
                    _fail(f"{label}: tipo diferente do atual ({type(current).__name__}).")
                live[key] = stored[key] = value

        live = json.loads(json.dumps(self.studio.settings))  # cópia: erro no meio não deixa estado parcial
        apply(changes, live, local, [])
        self._write(local_file, local)
        self.studio.settings.update(live)
        self.studio.client.url = self.studio.settings["comfy_url"].rstrip("/")
        return self.studio.settings
