"""Configuração e resolução de pastas de saída."""

import json
import os
import re
import unicodedata
from pathlib import Path

from local_modules.pixar_studio import MODULE_ROOT

CONFIG_DIR = MODULE_ROOT / "config"
WORKFLOW_DIR = MODULE_ROOT / "workflows" / "comfyui"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_settings(path=None):
    """`settings.json`, com `settings.local.json` (opcional) sobrepondo chave a chave."""
    settings = read_json(path or CONFIG_DIR / "settings.json")
    local = Path(path).with_name("settings.local.json") if path else CONFIG_DIR / "settings.local.json"
    if local.is_file():
        _merge(settings, read_json(local))
    return settings


def _merge(base, extra):
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value


def slugify(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def require_external(settings):
    """Com `require_external`, sem o HD de dados nada é gravado (não há fallback para o `C:`)."""
    if not settings.get("require_external"):
        return False
    marker = settings.get("external_marker")
    if not (os.path.isfile(marker) if marker else os.path.isdir(settings["external_drive"])):
        raise ValueError(f"HD externo não conectado: {marker or settings['external_drive']} não encontrado. "
                         "Conecte o HD e tente de novo; nada foi gravado no C:.")
    return True


def output_roots(settings):
    return [Path(settings["external_output_root"]), Path(settings["local_output_root"])]


def output_dir(settings, persona_id):
    """`I:\\...\\outputs\\<persona>` com o HD montado; senão a mesma estrutura no `C:`.

    Resolvida a cada chamada: o HD pode ser conectado ou removido com o servidor no ar.
    """
    name = slugify(persona_id)
    if not name:
        raise ValueError("Nome de persona inválido.")
    external, local = output_roots(settings)
    if require_external(settings):
        (external / name).mkdir(parents=True, exist_ok=True)
        return external / name
    if os.path.isdir(settings["external_drive"]):
        try:
            (external / name).mkdir(parents=True, exist_ok=True)
            return external / name
        except OSError:
            pass
    (local / name).mkdir(parents=True, exist_ok=True)
    return local / name
