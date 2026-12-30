"""Elenco fixo de cada canal: um `cast.json` com a ficha, o modelo e a voz de cada personagem.

O arquivo mora em `remotion_studio/public/assets/cast/<canal>/cast.json`, ao lado dos `.glb`, e nada passa pelo banco.
Na produção, `apply_cast` copia a ficha para os atores do roteiro que têm o mesmo `id`; o render só lê o `script.json`.
"""

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.video_factory.appearance import normalize_appearance, plain_key
from core.video_factory.asset_resolver import write_atomic
from core.video_factory.stage_contract import STAGE_ACTIONS

ROOT = Path(__file__).resolve().parents[2]
SHARED = "padrao"
MODEL_REF = re.compile(r"assets/cast/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*\.glb")
MAX_ACTORS_PER_CAST = 60

_lock = threading.RLock()


def cast_dir() -> Path:
    return Path(os.environ.get("VF_CAST_DIR") or ROOT / "remotion_studio" / "public" / "assets" / "cast")


def cast_slug(value: Any) -> str:
    """Nome de pasta seguro do canal; vazio cai no elenco compartilhado."""
    return plain_key(value).replace("_", "-")[:60].strip("-") or SHARED


def actor_key(value: Any) -> str:
    return plain_key(value)[:24].strip("_")


def _bounded(value: Any, low: float, high: float) -> Optional[float]:
    return round(min(high, max(low, float(value))), 3) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def normalize_profile(raw: Any) -> Optional[Dict[str, Any]]:
    """`CharacterProfile` pronto para gravar, ou None quando não há como identificar o personagem."""
    if not isinstance(raw, dict):
        return None
    actor_id = actor_key(raw.get("actor_id") or raw.get("id") or raw.get("name"))
    if not actor_id:
        return None
    profile: Dict[str, Any] = {"actor_id": actor_id, "name": " ".join(str(raw.get("name") or actor_id).split())[:60], "appearance": normalize_appearance(raw.get("appearance"))}
    model = str(raw.get("model_glb") or "")
    if MODEL_REF.fullmatch(model):
        profile["model_glb"] = model
    scale, offset = _bounded(raw.get("scale"), 0.35, 1.5), _bounded(raw.get("y_offset"), -1.0, 1.0)
    if scale is not None and scale != 1:
        profile["scale"] = scale
    if offset:
        profile["y_offset"] = offset
    clips = raw.get("clip_map")
    if isinstance(clips, dict):
        kept = {k: str(v).strip()[:80] for k, v in clips.items() if k in STAGE_ACTIONS and str(v or "").strip()}
        if kept:
            profile["clip_map"] = kept
    voice = re.sub(r"[^\w.:-]+", "", str(raw.get("voice_id") or ""))[:80]
    if voice:
        profile["voice_id"] = voice
    return profile


def load_cast(channel: Any = SHARED) -> List[Dict[str, Any]]:
    """Personagens do canal, na ordem do arquivo; arquivo ausente ou estragado vale como elenco vazio."""
    try:
        data = json.loads((cast_dir() / cast_slug(channel) / "cast.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found = (normalize_profile(item) for item in (data.get("actors") if isinstance(data, dict) else None) or [])
    return [p for p in found if p]


def _write(channel: Any, actors: List[Dict[str, Any]]) -> None:
    folder = cast_dir() / cast_slug(channel)
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(folder / "cast.json", (json.dumps({"version": 1, "actors": actors}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def find_actor(channel: Any, actor_id: Any) -> Optional[Dict[str, Any]]:
    key = actor_key(actor_id)
    return next((a for a in load_cast(channel) if a["actor_id"] == key), None)


def save_actor(channel: Any, raw: Any) -> Dict[str, Any]:
    """Cria ou substitui a ficha; quem não manda `model_glb` mantém o modelo que já estava ligado."""
    profile = normalize_profile(raw)
    if not profile:
        raise ValueError("Informe o nome ou o id do personagem.")
    with _lock:
        actors = load_cast(channel)
        old = next((a for a in actors if a["actor_id"] == profile["actor_id"]), None)
        if old and "model_glb" in old and "model_glb" not in raw:
            profile["model_glb"] = old["model_glb"]
        if not old and len(actors) >= MAX_ACTORS_PER_CAST:
            raise ValueError(f"O elenco já tem {MAX_ACTORS_PER_CAST} personagens.")
        _write(channel, [profile if a is old else a for a in actors] if old else [*actors, profile])
    return profile


def delete_actor(channel: Any, actor_id: Any) -> bool:
    """Tira a ficha do elenco e apaga o modelo que era só dela."""
    with _lock:
        actors = load_cast(channel)
        gone = next((a for a in actors if a["actor_id"] == actor_key(actor_id)), None)
        if not gone:
            return False
        kept = [a for a in actors if a is not gone]
        _write(channel, kept)
        model = gone.get("model_glb", "")
        if model.startswith(f"assets/cast/{cast_slug(channel)}/") and not any(a.get("model_glb") == model for a in kept):
            (cast_dir() / cast_slug(channel) / model.rsplit("/", 1)[1]).unlink(missing_ok=True)
    return True


def model_path(reference: Any) -> Optional[Path]:
    """Arquivo local de um `model_glb`, ou None se a referência não for do elenco ou o arquivo não existir."""
    text = str(reference or "")
    if not MODEL_REF.fullmatch(text):
        return None
    path = cast_dir().joinpath(*text.split("/")[2:])
    return path if path.is_file() else None


def apply_cast(scenes: List[Dict[str, Any]], channel: Any) -> List[str]:
    """Veste os atores do roteiro com a ficha do elenco. A ficha manda: é ela que mantém a identidade entre vídeos."""
    profiles = {a["actor_id"]: a for a in load_cast(channel)}
    warnings: List[str] = []
    for scene in scenes:
        stage = (scene.get("visual_elements") or {}).get("stage") if isinstance(scene.get("visual_elements"), dict) else None
        for actor in (stage or {}).get("actors") or []:
            profile = profiles.get(actor.get("id"))
            if not profile:
                continue
            if profile["appearance"]:
                actor["appearance"] = {**(actor.get("appearance") or {}), **profile["appearance"]}
            if "scale" in profile:
                actor["scale"] = profile["scale"]
            if "model_glb" not in profile:
                continue
            if model_path(profile["model_glb"]):
                actor.update({k: profile[k] for k in ("model_glb", "y_offset", "clip_map") if k in profile})
            else:
                message = f"Modelo de {profile['actor_id']} não está em disco: {profile['model_glb']}; o personagem sai com o corpo do estilo."
                if message not in warnings:
                    warnings.append(message)
    return warnings
