"""Motor 3D Híbrido (Blender Headless EEVEE Next + Biblioteca Global de Modelos 3D .glb/.fbx).

Gerencia:
- Detecção automática do Blender no Windows/Linux (`BLENDER_PATH`, `PATH`, `C:\\Program Files\\Blender Foundation`).
- Biblioteca global de modelos 3D (`media/video_factory/models_3d/<role>/`) usada tanto pelo Blender quanto pelo Three.js (`GLTFLoader`).
- Orquestração híbrida (`auto` | `blender_eevee` | `threejs_glb`) que renderiza cenas 3D cinematográficas no Blender quando disponível, com fallback transparente para Three.js + `.glb`.
"""

import glob
import hashlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.utils import registrar_log
from core.video_factory import storage as vf_storage
from core.video_factory.checkpoints import load_checkpoint, save_checkpoint
from core.video_factory.diorama_layout import (
    DEFAULT_CHARACTER_FACING_DEG,
    WINDOW_ACTION_FACING_DEG,
    build_diorama_plan,
    build_video_director_bible,
)
from core.video_factory.pz_anim_catalog import (
    build_or_load_pz_anim_catalog,
    pick_pz_native_animation,
    resolve_best_animation,
    is_locomotion_variant,
    required_prop,
    resolve_pz_archetype,
)
from blender_studio.scene_fx import fx_from_beats, normalize_scene_fx
from core.video_factory.video_qa_auditor import audit_and_fix_scene, auto_qa_enabled, build_auto_qa_report
from core.video_factory.pz_navgrid import (
    SURVIVOR_WALK_TPS,
    build_path_waypoints,
    process_frames_for_audio,
    survivor_speed_for_action,
    zombie_speed_for_index,
)
from core.video_factory.pz_pack_reader import (
    build_or_load_pz_index,
    extract_tiles_by_prefixes,
    get_pz_game_dir,
    prepare_diorama_tile_kit,
)
from core.video_factory.pz_character_studio import (
    resolve_character_render_spec,
    resolve_character_tolerant,
)
from core.video_factory.pz_skin_compositor import (
    build_pz_character_skin,
    detect_pz_rigged_meshes,
)
from core.video_factory.spritesheet import (
    DEFAULT_CELL_HEIGHT,
    DEFAULT_CELL_WIDTH,
    DEFAULT_COLUMNS,
    build_spritesheet,
)

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BLENDER_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "render_scene.py")
BLENDER_DIORAMA_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "render_diorama.py")
DEFAULT_BLENDER_TIMEOUT_SEC = 300
_BLENDER_RENDER_LOCK = threading.Lock()
_BATCH_LINE_RE = re.compile(r"\[render_diorama\] LOTE \d+/\d+ (OK|FALHA)")
_SCRIPT_VERSION_RE = re.compile(r'SCRIPT_VERSION\s*=\s*["\']([^"\']+)["\']')

VALID_3D_ROLES = ("survivor", "zombie", "vehicle", "building", "prop", "environment")
ALLOWED_3D_EXTENSIONS = {".glb", ".gltf", ".fbx", ".blend", ".obj"}
THREEJS_3D_EXTENSIONS = {".glb", ".gltf"}
VALID_RENDER_ENGINES = {"auto", "blender_eevee", "threejs_glb"}
from core.video_factory.storage import VALID_SCENE_MODES as _STORAGE_VALID_SCENE_MODES
from core.video_factory.storage import normalize_scene_mode as _storage_normalize_scene_mode

VALID_SCENE_MODES = set(_STORAGE_VALID_SCENE_MODES)


def normalize_scene_mode(scene_mode: Optional[str]) -> str:
    return _storage_normalize_scene_mode(scene_mode)


def is_diorama_scene_mode(scene_mode: Optional[str]) -> bool:
    return normalize_scene_mode(scene_mode) in {"diorama_pz", "pz_cutscene"}
VALID_ISO_DIRECTIONS_4 = ("S", "W", "N", "E")
VALID_ISO_DIRECTIONS_8 = ("S", "SW", "W", "NW", "N", "NE", "E", "SE")
_VALID_ISO_DIR_SET = set(VALID_ISO_DIRECTIONS_8)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_blender_render_lock() -> threading.Lock:
    """Retorna o lock global que garante no máximo 1 processo Blender por vez."""
    return _BLENDER_RENDER_LOCK


def get_blender_timeout_sec(override: Optional[int] = None) -> int:
    if override is not None and int(override) > 0:
        return int(override)
    raw = str(os.environ.get("VF_BLENDER_TIMEOUT_SEC") or "").strip()
    if raw:
        try:
            parsed = int(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return DEFAULT_BLENDER_TIMEOUT_SEC


def _blender_subprocess_kwargs() -> Dict[str, Any]:
    if os.name == "nt":
        flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
        flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags}
    return {}


def get_blender_script_version(script_path: Optional[str] = None) -> str:
    target = script_path or BLENDER_SCRIPT_PATH
    if not os.path.isfile(target):
        return "missing"
    try:
        with open(target, "r", encoding="utf-8", errors="replace") as handle:
            head = handle.read(4096)
        match = _SCRIPT_VERSION_RE.search(head)
        ver = match.group(1).strip() if match else "unknown"
        stat = os.stat(target)
        return f"{os.path.basename(target)}:{ver}:{int(stat.st_mtime)}:{stat.st_size}"
    except OSError:
        return "unknown"


def _file_sig(path: str) -> str:
    if not path:
        return ""
    try:
        if os.path.isfile(path):
            st = os.stat(path)
            return f"{os.path.realpath(path)}:{st.st_size}:{int(st.st_mtime)}"
        if os.path.isdir(path):
            items = []
            for name in sorted(os.listdir(path)):
                full = os.path.join(path, name)
                if os.path.isfile(full):
                    st = os.stat(full)
                    items.append(f"{name}:{st.st_size}:{int(st.st_mtime)}")
            return f"{os.path.realpath(path)}:[" + ",".join(items) + "]"
    except OSError:
        return path
    return ""


def compute_blender_scene_hash(
    scene_spec: Dict[str, Any],
    preset: Optional[Dict[str, Any]],
    model_paths: Optional[Dict[str, str]],
    hdri_path: str,
    width: int,
    height: int,
    fps: int,
    script_version: Optional[str] = None,
    extra_assets: Optional[Dict[str, Any]] = None,
    scene_mode: str = "realistic",
) -> str:
    eff_mode = normalize_scene_mode(scene_mode)
    models_sig = {k: _file_sig(v) for k, v in sorted((model_paths or {}).items())}
    extras = dict(extra_assets or {})
    if hdri_path and "hdri_path" not in extras:
        extras["hdri_path"] = hdri_path
    extras_sig = {
        k: (
            _file_sig(v)
            if isinstance(v, str) and (k.endswith(("_path", "_dir")) or os.path.exists(v))
            else v
        )
        for k, v in sorted(extras.items())
    }
    canonical = json.dumps(
        {
            "scene_mode": eff_mode,
            "scene_spec": scene_spec or {},
            "preset": preset or {},
            "models": models_sig,
            "hdri": _file_sig(hdri_path),
            "extras": extras_sig,
            "width": int(width),
            "height": int(height),
            "fps": int(fps),
            "script_version": script_version if script_version is not None else get_blender_script_version(),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_iso_directions(directions: Any) -> List[str]:
    if directions is None or directions == "":
        return list(VALID_ISO_DIRECTIONS_4)
    if isinstance(directions, bool):
        raise ValueError("Direções inválidas. Use 4, 8 ou lista de direções (S, SW, W, NW, N, NE, E, SE).")
    if isinstance(directions, (int, float)):
        num = int(directions)
        if num == 4:
            return list(VALID_ISO_DIRECTIONS_4)
        if num == 8:
            return list(VALID_ISO_DIRECTIONS_8)
        raise ValueError(f"Quantidade de direções inválida ({num}). Use 4 ou 8.")
    if isinstance(directions, str):
        token = directions.strip().upper()
        if token == "4":
            return list(VALID_ISO_DIRECTIONS_4)
        if token == "8":
            return list(VALID_ISO_DIRECTIONS_8)
        parts = [p.strip().upper() for p in token.replace(";", ",").split(",") if p.strip()]
        invalid = [p for p in parts if p not in _VALID_ISO_DIR_SET]
        if invalid or not parts:
            raise ValueError(f"Direções inválidas: {', '.join(invalid or [directions])}. Use 4, 8 ou S/SW/W/NW/N/NE/E/SE.")
        return parts
    if isinstance(directions, (list, tuple)):
        clean: List[str] = []
        for item in directions:
            d = str(item or "").strip().upper()
            if d not in _VALID_ISO_DIR_SET:
                raise ValueError(f"Direção inválida '{item}'. Use: {', '.join(VALID_ISO_DIRECTIONS_8)}.")
            if d not in clean:
                clean.append(d)
        if not clean:
            raise ValueError("Informe ao menos uma direção válida.")
        return clean
    raise ValueError("Formato de direções inválido.")


def get_models_3d_root() -> str:
    root = os.path.join(vf_storage.STORAGE_ROOT, "models_3d")
    os.makedirs(root, exist_ok=True)
    return root


def _validate_role(role: str) -> str:
    clean = str(role or "").strip().lower()
    if clean not in VALID_3D_ROLES:
        raise ValueError(f"Papel 3D inválido '{role}'. Use: {', '.join(VALID_3D_ROLES)}.")
    return clean


def _sanitize_3d_filename(filename: str) -> str:
    base = os.path.basename(str(filename or "").strip())
    if not base or "/" in filename or "\\" in filename or ".." in filename or "\x00" in filename:
        raise ValueError("Nome de arquivo 3D inválido.")
    stem, ext = os.path.splitext(base)
    ext_low = ext.lower()
    if ext_low not in ALLOWED_3D_EXTENSIONS:
        raise ValueError(
            f"Extensão 3D não suportada ({ext_low or 'sem extensão'}). "
            f"Use: {', '.join(sorted(ALLOWED_3D_EXTENSIONS))}."
        )
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_") or "modelo_3d"
    return f"{safe_stem[:64]}{ext_low}"


def list_3d_models() -> Dict[str, List[Dict[str, Any]]]:
    """Lista todos os modelos 3D cadastrados por papel na Biblioteca 3D."""
    root = get_models_3d_root()
    result: Dict[str, List[Dict[str, Any]]] = {role: [] for role in VALID_3D_ROLES}
    for role in VALID_3D_ROLES:
        role_dir = os.path.join(root, role)
        if not os.path.isdir(role_dir):
            continue
        for name in sorted(os.listdir(role_dir)):
            full = os.path.join(role_dir, name)
            ext = os.path.splitext(name)[1].lower()
            if not os.path.isfile(full) or ext not in ALLOWED_3D_EXTENSIONS:
                continue
            result[role].append(
                {
                    "role": role,
                    "filename": name,
                    "ext": ext,
                    "size_bytes": os.path.getsize(full),
                    "path": full,
                    "threejs_compatible": ext in THREEJS_3D_EXTENSIONS,
                    "blender_compatible": True,
                }
            )
    return result


def resolve_active_3d_models(for_threejs: bool = False) -> Dict[str, str]:
    """Retorna o primeiro modelo compatível por papel `{role: caminho_absoluto}`.

    Prioridade:
      1. `media/video_factory/models_3d/<role>/`
      2. `I:\\modelos3d\\mixamo\\characters\\` (e personagens Mixamo fora de `procedural/`)
      3. Outros modelos externos fora de `procedural/`
      4. `I:\\modelos3d\\procedural\\` apenas como último fallback.
    """
    catalog = list_3d_models()
    chosen: Dict[str, str] = {}
    for role, items in catalog.items():
        for item in items:
            if for_threejs and not item.get("threejs_compatible"):
                continue
            chosen[role] = item["path"]
            break
    missing = [r for r in VALID_3D_ROLES if r not in chosen]
    if missing:
        extra = [
            a for a in scan_extra_library()
            if (a["threejs_compatible"] or not for_threejs) and not _is_likely_animation_only_fbx(a)
        ]
        extra.sort(key=lambda a: (_asset_priority_tier(a), a["rel_path"].lower()))
        for role in missing:
            hints = ROLE_EXTRA_HINTS.get(role, ())
            for tier in (0, 1, 2, 3):
                tier_assets = [a for a in extra if _asset_priority_tier(a) == tier]
                if not tier_assets:
                    continue
                found = None
                for hint in hints:
                    found = next((a for a in tier_assets if hint in a["name"].lower()), None)
                    if found:
                        break
                if found:
                    chosen[role] = found["path"]
                    break
    return chosen


# --- Biblioteca externa (pasta do usuário, ex.: I:\modelos3d) -------------------------------
EXTRA_LIBRARY_DEFAULT = r"I:\modelos3d"
EXTRA_LIB_EXTENSIONS = {".glb", ".gltf", ".fbx", ".obj", ".blend"}
MIN_STABLE_FBX_BYTES = 10 * 1024
FBX_RECENT_WRITE_GUARD_SEC = 5.0
ROLE_EXTRA_HINTS: Dict[str, tuple] = {
    "survivor": ("pz_male_base", "pz_female_base", "survivor", "x bot", "x_bot", "y bot", "y_bot", "character"),
    "zombie": ("zombie", "parasite", "pz_male_base", "pz_female_base"),
    "vehicle": ("covered_car", "car"),
    "building": ("shelf", "cabinet"),
    "prop": ("barrel_01", "barrel", "cardboard"),
    "environment": ("dead_tree", "fir_tree"),
}
_MIXAMO_CHAR_HINTS = (
    "x bot",
    "x_bot",
    "y bot",
    "y_bot",
    "vanguard",
    "parasite",
    "warrok",
    "character",
    "rigged",
)
_MIXAMO_ANIM_EXTRA_HINTS = (
    "dance",
    "dancing",
    "golf",
    "dice",
    "entry",
    "twist",
    "looking",
    "talking",
    "wave",
    "jump",
    "kick",
    "turn",
    "sit",
    "laying",
    "stand up",
    "clapping",
    "cheer",
)


def _normalize_anim_tokens(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(str(filename or "")))[0].lower()
    stem = re.sub(r"[_\-\.\(\)]+", " ", stem)
    return re.sub(r"\s+", " ", stem).strip()


def _is_stable_fbx(path: str) -> bool:
    """Ignora .fbx vazios (< 10 KB), bloqueados ou modificados nos últimos 5s (download ativo).

    Nota: usa `0 <= (now - mtime) < 5.0` para não descartar arquivos com timestamp de fuso/ZIP
    ligeiramente no futuro.
    """
    try:
        st = os.stat(path)
    except OSError:
        return False
    if st.st_size < MIN_STABLE_FBX_BYTES:
        return False
    age = time.time() - st.st_mtime
    if 0.0 <= age < FBX_RECENT_WRITE_GUARD_SEC:
        return False
    try:
        with open(path, "rb") as handle:
            chunk = handle.read(16)
        if not chunk:
            return False
    except (PermissionError, OSError):
        return False
    return True


_AVOID_ANIM_TOKENS = (
    "backward",
    "backwards",
    "catwalk",
    "turn 180",
    "turn left",
    "turn right",
    "to stop",
    "to stand",
    "start walking",
    "strut",
    "dance",
    "dancing",
    "golf",
    "soccer",
    "dice",
    "breakdance",
    "hip hop",
    "rumba",
    "salsa",
    "twist",
    "cheer",
    "clapping",
    "sitting",
    "laying",
    "prone",
    "pose",
    "push up",
    "plank",
    "jump attack",
    "goalkeeper",
    "falling idle",
    "to standing idle",
)


def classify_mixamo_animation_name(filename: str) -> str:
    """Classifica um arquivo .fbx de animação Mixamo pelo nome, filtrando clipes ruins/de costas."""
    text = _normalize_anim_tokens(filename)
    if not text:
        return "other"
    tokens = set(text.split())

    def _has_any(words: tuple) -> bool:
        return any((w in tokens) if " " not in w else (w in text) for w in words)

    is_zombie = _has_any(("zombie", "undead", "crawler", "shambl", "shambling"))
    if is_zombie:
        if _has_any(("attack", "attacking", "bite", "biting", "punch", "punching", "swipe", "hit", "claw", "eat", "eating", "kicking", "headbutt", "neck bite")):
            return "zombie_attack"
        if _has_any(("scream", "screaming", "roar", "roaring", "yell", "yelling", "agony", "howl")):
            return "zombie_scream"
        if _has_any(("run", "running", "sprint", "sprinting", "chase", "chasing", "charge")):
            return "zombie_run"
        if _has_any(("walk", "walking", "shambl", "shambling", "crawl", "crawling", "limp", "stagger", "move", "moving")):
            return "zombie_walk"
        if _has_any(("idle", "stand", "standing", "wait", "breath", "breathing", "alert", "turn")):
            return "zombie_idle"
        return "zombie_idle"

    # Andar cambaleante serve muito bem como fallback de zumbi caminhando
    if "drunk walk" in text:
        return "zombie_walk"

    # Rejeita clipes de costas, desfile, dança, esporte e poses estáticas para humanos
    if _has_any(_AVOID_ANIM_TOKENS) or "back" in tokens or "drunk" in tokens:
        return "other"

    if _has_any(("death", "die", "dying", "dead", "knocked", "collapse")):
        return "death"
    if _has_any(("panic", "panicking", "terrified", "scared", "flee", "fleeing", "fear", "nervous", "shock")):
        return "panic"
    if _has_any(("aim", "aiming", "shoot", "shooting", "rifle", "pistol", "gun", "fire", "firing", "reload", "reloading", "shotgun")):
        return "aim"
    if _has_any(("crouch", "crouching", "sneak", "sneaking", "stealth", "kneel", "kneeling", "duck")):
        return "crouch"
    if _has_any(("run", "running", "sprint", "sprinting", "jog", "jogging", "dash", "fast")):
        return "run"
    if _has_any(("walk", "walking", "march", "marching", "step", "pace")):
        return "walk"
    if _has_any(("idle", "stand", "standing", "wait", "breath", "breathing", "look", "looking")):
        return "idle"
    return "other"


def _is_likely_animation_only_fbx(asset: Dict[str, Any]) -> bool:
    """Identifica clipes .fbx do Mixamo que são apenas animações (sem skin/personagem base)."""
    rel_low = str(asset.get("rel_path") or "").replace("\\", "/").lower()
    if rel_low.startswith("mixamo/characters/"):
        return False
    ext = str(asset.get("ext") or "").lower()
    if ext != ".fbx":
        return False
    if not rel_low.startswith("mixamo/"):
        return False
    norm_name = _normalize_anim_tokens(asset.get("name") or "")
    cat = classify_mixamo_animation_name(asset.get("name") or "")
    has_char_hint = any(h in norm_name for h in _MIXAMO_CHAR_HINTS)
    if has_char_hint and cat == "other":
        return False
    if cat != "other":
        return True
    if any(h in norm_name for h in _MIXAMO_ANIM_EXTRA_HINTS):
        return True
    return False


def _asset_priority_tier(asset: Dict[str, Any]) -> int:
    rel_low = str(asset.get("rel_path") or "").replace("\\", "/").lower()
    if rel_low.startswith("mixamo/characters/"):
        return 0
    if rel_low.startswith("mixamo/"):
        return 1
    if rel_low.startswith("procedural/"):
        return 3
    return 2


def get_extra_library_root() -> str:
    """Pasta externa de modelos (env `VF_MODELS_3D_DIR`; vazio desativa). Padrão: I:\\modelos3d."""
    raw = os.environ.get("VF_MODELS_3D_DIR")
    root = EXTRA_LIBRARY_DEFAULT if raw is None else str(raw).strip().strip('"')
    return root if root and os.path.isdir(root) else ""


def scan_extra_library() -> List[Dict[str, Any]]:
    """Varre recursivamente a biblioteca externa. Ignora .fbx instáveis (<10 KB / <5s / bloqueados)."""
    root = get_extra_library_root()
    if not root:
        return []
    assets: List[Dict[str, Any]] = []
    for dirpath, _dirs, files in os.walk(root):
        for fname in sorted(files):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in EXTRA_LIB_EXTENSIONS:
                continue
            full = os.path.join(dirpath, fname)
            if ext == ".fbx" and not _is_stable_fbx(full):
                continue
            try:
                size_bytes = os.path.getsize(full)
            except OSError:
                continue
            rel = os.path.relpath(full, root)
            assets.append(
                {
                    "name": os.path.splitext(fname)[0],
                    "path": full,
                    "rel_path": rel.replace("\\", "/"),
                    "group": rel.replace("\\", "/").split("/")[0],
                    "ext": ext,
                    "size_bytes": size_bytes,
                    "threejs_compatible": ext in THREEJS_3D_EXTENSIONS,
                }
            )
    return assets


def scan_mixamo_animations(root_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """Cataloga arquivos .fbx de animação estáveis em `I:\\modelos3d\\` (priorizando `mixamo/`)."""
    root = str(root_dir).strip().strip('"') if root_dir is not None else get_extra_library_root()
    if not root or not os.path.isdir(root):
        return []
    animations: List[Dict[str, Any]] = []
    for dirpath, _dirs, files in os.walk(root):
        for fname in sorted(files):
            if os.path.splitext(fname)[1].lower() != ".fbx":
                continue
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, root).replace("\\", "/")
            rel_low = rel.lower()
            if rel_low.startswith("procedural/") or rel_low.startswith("mixamo/characters/"):
                continue
            if not _is_stable_fbx(full):
                continue
            stem = os.path.splitext(fname)[0]
            norm_name = _normalize_anim_tokens(stem)
            category = classify_mixamo_animation_name(stem)
            # Ignora personagens base conhecidos (X Bot / Y Bot) na raiz de mixamo/ sem verbo de animação.
            if any(h in norm_name for h in ("x bot", "x_bot", "y bot", "y_bot")) and category == "other":
                continue
            try:
                size_bytes = os.path.getsize(full)
            except OSError:
                continue
            is_mixamo = rel_low.startswith("mixamo/") or "mixamo" in rel_low
            animations.append(
                {
                    "name": stem,
                    "path": full,
                    "rel_path": rel,
                    "category": category,
                    "group": rel.split("/")[0],
                    "size_bytes": size_bytes,
                    "is_mixamo": is_mixamo,
                }
            )
    animations.sort(key=lambda a: (not a["is_mixamo"], a["category"], a["name"].lower()))
    return animations


_PREFERRED_ANIM_RANK: Dict[str, tuple] = {
    "run": ("running", "standing run forward", "unarmed run forward"),
    "walk": ("walking", "unarmed walk forward", "standing walk forward", "female walk"),
    "idle": ("idle", "crouch idle"),
    "zombie_walk": ("zombie walk", "shambl", "drunk walk", "walking"),
    "zombie_idle": ("zombie idle",),
    "zombie_attack": ("zombie neck bite", "zombie attack", "bite"),
}


def _score_anim_candidate(item: Dict[str, Any], cat: str) -> tuple:
    norm = _normalize_anim_tokens(item.get("name") or "")
    tokens = set(norm.split())
    bad_penalty = 0
    if any(w in tokens for w in ("back", "backward", "backwards", "stop", "turn", "jump", "stand", "up", "left", "right")):
        if not any(pref in norm for pref in ("standing run forward", "standing walk forward")):
            bad_penalty += 2
    if "stand up" in norm:
        bad_penalty += 5
    prefs = _PREFERRED_ANIM_RANK.get(cat, ())
    pref_rank = len(prefs)
    for idx, p in enumerate(prefs):
        if norm == p or re.fullmatch(rf"{re.escape(p)}(?:\s*\d+)?", norm):
            pref_rank = idx
            break
        if p in norm:
            pref_rank = min(pref_rank, idx + 0.5)
    is_not_mixamo = 0 if item.get("is_mixamo") else 1
    return (is_not_mixamo, bad_penalty, pref_rank, len(norm), norm)


def pick_mixamo_animation(
    role: str,
    scene_spec: Optional[Dict[str, Any]] = None,
    animations: Optional[List[Dict[str, Any]]] = None,
    scene_index: int = 0,
) -> Optional[str]:
    """Escolhe o .fbx de animação mais natural (rankeado por qualidade, nunca só alfabético)."""
    pool = animations if animations is not None else scan_mixamo_animations()
    if not pool:
        return None
    role_low = str(role or "").strip().lower()
    scene = scene_spec or {}
    visual_type = str(scene.get("visual_type") or "").strip().lower()
    scene_mood = str(scene.get("scene_mood") or "").strip().lower()
    moodles = " ".join(str(m).lower() for m in (scene.get("moodles") or []))
    text_blob = " ".join(
        str(scene.get(k) or "").lower()
        for k in ("headline", "narration", "subtitle", "text")
    )
    ctx = f"{visual_type} {scene_mood} {moodles} {text_blob}"

    is_outro = visual_type in {"outro", "cta", "ending"}
    is_bite_attack = any(k in ctx for k in ("mord", "ataq", "agarra", "combate", "bite", "attack"))
    is_danger = (
        scene_mood in {"urgent", "tense"}
        or visual_type in {"alert", "danger", "combat", "chase"}
        or any(
            k in ctx
            for k in (
                "panic", "panico", "pânico", "exhaust", "exaustao", "exaustão",
                "bleed", "sangr", "alerta", "perigo", "horda", "corra", "corre",
            )
        )
    )
    is_combat = any(k in ctx for k in ("aim", "mira", "arma", "rifle", "pistol", "tiro"))
    is_stealth = any(k in ctx for k in ("crouch", "furtiv", "agach", "stealth", "silenc"))

    if role_low == "zombie":
        if is_outro:
            prefs = ["zombie_idle", "zombie_walk"]
        elif is_bite_attack:
            prefs = ["zombie_attack", "zombie_walk", "zombie_run", "zombie_idle"]
        elif is_danger:
            prefs = ["zombie_walk", "zombie_run", "zombie_scream", "zombie_idle", "zombie_attack"]
        else:
            prefs = ["zombie_walk", "zombie_idle", "zombie_run"]
    elif role_low == "survivor":
        if is_outro:
            prefs = ["idle", "walk"]
        elif is_danger:
            prefs = ["run", "panic", "walk", "idle"]
        elif is_combat:
            prefs = ["aim", "crouch", "walk", "idle"]
        elif is_stealth:
            prefs = ["crouch", "walk", "idle"]
        else:
            prefs = ["walk", "run", "idle"]
    else:
        return None

    for cat in prefs:
        cands = [a for a in pool if a.get("category") == cat and a.get("path")]
        if not cands:
            continue
        cands.sort(key=lambda item: _score_anim_candidate(item, cat))
        # Mantém apenas candidatos bons (sem penalidade alta) ao variar por cena
        best_penalty = _score_anim_candidate(cands[0], cat)[1]
        top_cands = [c for c in cands if _score_anim_candidate(c, cat)[1] == best_penalty][:3]
        chosen = top_cands[abs(int(scene_index)) % len(top_cands)]
        return str(chosen["path"])
    return None


def list_extra_assets_grouped() -> Dict[str, Any]:
    assets = scan_extra_library()
    characters = [a for a in assets if not _is_likely_animation_only_fbx(a)]
    characters.sort(key=lambda a: (_asset_priority_tier(a), a["rel_path"].lower()))
    animations = scan_mixamo_animations()
    root = get_extra_library_root()
    hdris: List[str] = []
    textures: List[str] = []
    if root:
        for dirpath, _d, files in os.walk(root):
            for fname in files:
                low = fname.lower()
                if low.endswith((".hdr", ".exr")):
                    hdris.append(os.path.join(dirpath, fname))
        tex_root = os.path.join(root, "polyhaven", "textures")
        if os.path.isdir(tex_root):
            textures = sorted(
                os.path.join(tex_root, d) for d in os.listdir(tex_root) if os.path.isdir(os.path.join(tex_root, d))
            )
    return {
        "root": root,
        "models": assets,
        "characters": characters,
        "animations": animations,
        "hdris": sorted(hdris),
        "textures": textures,
    }


# --- Sprites 2D isom\u00e9tricos estilo Project Zomboid ---------------------------------------
ISO_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "render_iso_sprites.py")


def _autocrop_sprite(path: str, pad: int = 2) -> Optional[Dict[str, int]]:
    """Recorta o PNG ao bounding box visível (alpha). Retorna dimensões recortadas e offsets."""
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        orig_w, orig_h = rgba.size
        bbox = rgba.getchannel("A").getbbox()
        if not bbox:
            return {"w": orig_w, "h": orig_h, "offX": 0, "offY": 0, "origW": orig_w, "origH": orig_h}
        left, top, right, bottom = bbox
        crop_left = max(0, left - pad)
        crop_top = max(0, top - pad)
        crop_right = min(orig_w, right + pad)
        crop_bottom = min(orig_h, bottom + pad)
        out = rgba.crop((crop_left, crop_top, crop_right, crop_bottom))
        out.save(path)
        return {
            "w": out.width,
            "h": out.height,
            "offX": crop_left,
            "offY": crop_top,
            "origW": orig_w,
            "origH": orig_h,
        }


def render_iso_sprites(
    items: List[Dict[str, Any]],
    out_dir: str,
    directions: Any = None,
    width: int = 960,
    height: int = 540,
    ortho_scale: float = 10.0,
    samples: int = 16,
    pixel_art: bool = True,
    autocrop: bool = True,
    light: Optional[Dict[str, Any]] = None,
    action: str = "",
    frames: int = 1,
    frame_step: int = 0,
    cell_width: int = DEFAULT_CELL_WIDTH,
    cell_height: int = DEFAULT_CELL_HEIGHT,
    columns: int = DEFAULT_COLUMNS,
    build_sheet: bool = True,
    anim_path: str = "",
    strip_root_motion: bool = True,
    timeout: Optional[int] = None,
) -> Dict[str, Any]:
    """Renderiza sprites isométricos (4 ou 8 direções, estático ou animado) em UM único processo Blender.

    `items`: `[{"name": "survivor", "path": "...fbx", "fit_height": 2.0, "action": "walk", "frames": 4}]`.
    Usa o lock global de GPU/Blender e, quando `build_sheet=True`, monta `sheet.png`,
    `atlas.json` e `contact_sheet.png` via Pillow no `.venv`.
    """
    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador.")
    resolved_dirs = normalize_iso_directions(directions)
    req_frames = max(1, int(frames or 1))
    req_step = max(0, int(frame_step or 0))
    clean_anim_path = str(anim_path or "").strip().strip('"')
    if clean_anim_path and not os.path.isfile(clean_anim_path):
        raise ValueError(f"Arquivo de animação Mixamo não encontrado: {clean_anim_path}")
    clean_items = []
    for it in items or []:
        p = str(it.get("path") or "").strip()
        if not p or not os.path.isfile(p):
            raise ValueError(f"Modelo não encontrado: {p or '(vazio)'}")
        item_entry: Dict[str, Any] = {
            "name": re.sub(r"[^a-zA-Z0-9_-]+", "_", str(it.get("name") or os.path.splitext(os.path.basename(p))[0])) or "sprite",
            "path": p,
            "fit_height": float(it.get("fit_height") or 0),
        }
        if it.get("action") is not None:
            item_entry["action"] = str(it.get("action") or "")
        if it.get("frames") is not None:
            item_entry["frames"] = max(1, int(it.get("frames") or 1))
        if it.get("frame_step") is not None:
            item_entry["frame_step"] = max(0, int(it.get("frame_step") or 0))
        if it.get("anim_path") is not None:
            item_anim = str(it.get("anim_path") or "").strip().strip('"')
            if item_anim and not os.path.isfile(item_anim):
                raise ValueError(f"Arquivo de animação Mixamo não encontrado: {item_anim}")
            item_entry["anim_path"] = item_anim
        if it.get("strip_root_motion") is not None:
            item_entry["strip_root_motion"] = bool(it.get("strip_root_motion"))
        clean_items.append(item_entry)
    if not clean_items:
        raise ValueError("Nenhum modelo informado para renderizar sprites.")
    os.makedirs(out_dir, exist_ok=True)
    spec = {
        "out_dir": out_dir,
        "items": clean_items,
        "directions": resolved_dirs,
        "action": str(action or ""),
        "anim_path": clean_anim_path,
        "strip_root_motion": bool(strip_root_motion),
        "frames": req_frames,
        "frame_step": req_step,
        "width": int(width),
        "height": int(height),
        "ortho_scale": float(ortho_scale),
        "samples": int(samples),
        "pixel_art": bool(pixel_art),
        "light": light or {},
    }
    spec_path = os.path.join(out_dir, "iso_spec.json")
    with open(spec_path, "w", encoding="utf-8") as handle:
        json.dump(spec, handle, ensure_ascii=False, indent=2)

    eff_timeout = get_blender_timeout_sec(timeout)
    with _BLENDER_RENDER_LOCK:
        res = subprocess.run(
            [blender_exe, "--background", "--factory-startup", "--python", ISO_SCRIPT_PATH, "--", spec_path],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=eff_timeout,
            check=False,
            **_blender_subprocess_kwargs(),
        )
    manifest_path = os.path.join(out_dir, "manifest.json")
    if res.returncode != 0 or not os.path.isfile(manifest_path):
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        raise RuntimeError(f"Blender falhou ao renderizar sprites isométricos: {detail}")
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    if autocrop:
        for entry in manifest:
            if not isinstance(entry, dict):
                continue
            item_entries = entry.get("entries")
            if isinstance(item_entries, list) and item_entries:
                for ent in item_entries:
                    fpath = ent.get("path") or ""
                    if fpath and os.path.isfile(fpath):
                        crop_info = _autocrop_sprite(fpath)
                        if crop_info:
                            ent.update(crop_info)
            else:
                for fpath in (entry.get("files") or {}).values():
                    if os.path.isfile(fpath):
                        _autocrop_sprite(fpath)
        tmp_manifest = f"{manifest_path}.tmp"
        with open(tmp_manifest, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_manifest, manifest_path)

    result: Dict[str, Any] = {
        "out_dir": out_dir,
        "directions": resolved_dirs,
        "sprites": manifest,
        "sheet": None,
    }
    if build_sheet:
        result["sheet"] = build_spritesheet(
            batch_dir=out_dir,
            cell_width=int(cell_width),
            cell_height=int(cell_height),
            columns=int(columns),
        )
    return result


def save_3d_model(role: str, source_path: str, filename: Optional[str] = None) -> Dict[str, Any]:
    safe_role = _validate_role(role)
    if not source_path or not os.path.isfile(source_path):
        raise ValueError("Arquivo 3D de origem não encontrado.")
    safe_name = _sanitize_3d_filename(filename or os.path.basename(source_path))
    role_dir = os.path.join(get_models_3d_root(), safe_role)
    os.makedirs(role_dir, exist_ok=True)
    dest_path = os.path.realpath(os.path.join(role_dir, safe_name))
    root_real = os.path.realpath(role_dir)
    if os.path.commonpath([dest_path, root_real]) != root_real or dest_path == root_real:
        raise ValueError("Acesso fora da pasta da Biblioteca 3D bloqueado.")
    if os.path.realpath(source_path) != dest_path:
        shutil.copyfile(source_path, dest_path)
    ext = os.path.splitext(safe_name)[1].lower()
    return {
        "role": safe_role,
        "filename": safe_name,
        "ext": ext,
        "size_bytes": os.path.getsize(dest_path),
        "path": dest_path,
        "threejs_compatible": ext in THREEJS_3D_EXTENSIONS,
        "blender_compatible": True,
    }


def delete_3d_model(role: str, filename: str) -> bool:
    safe_role = _validate_role(role)
    safe_name = _sanitize_3d_filename(filename)
    role_dir = os.path.realpath(os.path.join(get_models_3d_root(), safe_role))
    target = os.path.realpath(os.path.join(role_dir, safe_name))
    if os.path.commonpath([target, role_dir]) != role_dir or target == role_dir:
        raise ValueError("Acesso fora da pasta da Biblioteca 3D bloqueado.")
    if not os.path.isfile(target):
        return False
    os.remove(target)
    return True


def find_blender_executable() -> Optional[str]:
    env_path = str(os.environ.get("BLENDER_PATH") or "").strip().strip('"')
    if env_path and os.path.isfile(env_path):
        return env_path
    which_path = shutil.which("blender")
    if which_path and os.path.isfile(which_path):
        return which_path

    # Locais padrão no Windows
    if os.name == "nt":
        patterns = [
            r"C:\Program Files\Blender Foundation\Blender *\blender.exe",
            r"C:\Program Files (x86)\Blender Foundation\Blender *\blender.exe",
            r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe",
            os.path.expanduser(r"~\scoop\apps\blender\current\blender.exe"),
        ]
        found: List[str] = []
        for pat in patterns:
            found.extend(glob.glob(pat))
        found = [p for p in found if os.path.isfile(p)]
        if found:
            found.sort(reverse=True)
            return found[0]
    return None


def detect_blender_environment() -> Dict[str, Any]:
    blender_exe = find_blender_executable()
    version = ""
    if blender_exe:
        try:
            res = subprocess.run(
                [blender_exe, "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
            first_line = (res.stdout or "").splitlines()[0].strip() if res.stdout else ""
            version = first_line
        except Exception:
            version = "instalado"

    models_by_role = list_3d_models()
    total_models = sum(len(v) for v in models_by_role.values())
    glb_count = sum(1 for items in models_by_role.values() for it in items if it.get("threejs_compatible"))

    return {
        "blender_installed": bool(blender_exe),
        "blender_path": blender_exe or "",
        "blender_version": version,
        "recommended_engine": "blender_eevee" if blender_exe else "threejs_glb",
        "models_root": get_models_3d_root(),
        "total_models": total_models,
        "glb_models_count": glb_count,
        "models_by_role": models_by_role,
        "extra_library_root": get_extra_library_root(),
        "extra_models_count": len(scan_extra_library()),
        "valid_roles": list(VALID_3D_ROLES),
        "install_hint": (
            ""
            if blender_exe
            else "Instale o Blender 4.2+ gratuito (blender.org) para habilitar render 3D cinematográfico EEVEE Next com GPU. "
            "Enquanto não instalar, o modo Híbrido usa Three.js + modelos .glb automaticamente."
        ),
    }


def resolve_render_engine(requested_engine: Optional[str], template_type: str) -> str:
    req = str(requested_engine or "auto").strip().lower()
    if req not in VALID_RENDER_ENGINES:
        req = "auto"
    is_3d_template = str(template_type or "").strip().lower() == "pz_3d_isometric"
    if not is_3d_template:
        return "remotion_2d"
    blender_exe = find_blender_executable()
    if req == "blender_eevee":
        if not blender_exe:
            registrar_log("[VideoFactory] Motor 'blender_eevee' solicitado mas Blender não está instalado; usando fallback 'threejs_glb'.")
            return "threejs_glb"
        return "blender_eevee"
    if req == "threejs_glb":
        return "threejs_glb"
    # Modo automático (Híbrido): usa Blender se disponível, senão Three.js + .glb
    return "blender_eevee" if blender_exe else "threejs_glb"


def _resolve_cinematic_assets() -> Dict[str, Any]:
    """HDRI noturno + texturas PBR (Poly Haven CC0) da biblioteca externa, se existirem."""
    root = get_extra_library_root()
    if not root:
        return {}
    out: Dict[str, Any] = {}
    for name in ("dikhololo_night_2k.hdr", "satara_night_no_lamps_2k.hdr", "overcast_soil_puresky_2k.hdr"):
        p = os.path.join(root, "polyhaven", "hdri", name)
        if os.path.isfile(p):
            out["hdri_path"] = p
            break
    for key, tex in (("ground_texture_dir", "asphalt_02"), ("wall_texture_dir", "concrete_wall_008")):
        d = os.path.join(root, "polyhaven", "textures", tex)
        if os.path.isdir(d):
            out[key] = d
    return out


def _write_json_atomic(path: str, data: Dict[str, Any]) -> None:
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.flush()
    os.replace(tmp_path, path)


def _update_blender_scene_checkpoint(job_dir: str, scene_index: int, meta: Dict[str, Any]) -> None:
    """Integra status/cache da cena Blender ao checkpoint.json da Fase 6."""
    if not job_dir or not os.path.isdir(job_dir):
        return
    try:
        cp = load_checkpoint(job_dir)
        render_block = cp.setdefault("render", {})
        bl_scenes = render_block.get("blender_scenes")
        if not isinstance(bl_scenes, dict):
            bl_scenes = {}
        bl_scenes[str(scene_index)] = {
            "hash": meta.get("hash", ""),
            "clip_path": meta.get("clip_path", ""),
            "cached": bool(meta.get("cached", False)),
            "updated_at": meta.get("updated_at", _utc_now_iso()),
        }
        render_block["blender_scenes"] = bl_scenes
        save_checkpoint(job_dir, cp)
    except Exception:
        pass


# Ações do roteiro atendidas pelo catálogo completo -> item que a pessoa precisa ter na mão.
CATALOG_ACTION_ITEMS: Dict[str, str] = {
    "sneak": "none",
    "cook": "pan",
    "open_door": "none",
    "melee_swing": "crowbar",
    "firearm_aim": "handgun",
    "firearm_shoot": "handgun",
    "reload": "handgun",
    "carpentry_build": "hammer",
    "farm_dig": "shovel",
    "chop_tree": "axe",
    "eat_drink": "canned_soup",
    "panic": "none",
}


# Sempre o clipe canônico: o índice da cena nunca sorteia a forma de andar, correr ou pular a janela
_DETERMINISTIC_CATEGORIES = frozenset(
    {"walk", "run", "sprint", "climb_window", "climb_window_start", "climb_window_end"}
)

# Travessia da janela a 24 fps, no ritmo de `Bob_ClimbWindowStart` -> `Bob_ClimbWindowEnd` do jogo
_CLIMB_END_FRAME = 14
_CLIMB_LAND_FRAME = 29
_CLIMB_WALK_FRAME = 38
# Recuo extra (em tiles) atrás da parede enquanto o quadril não chega ao vão: vence o alcance de mãos e pés
# (~0,75) somado ao degrau do tile vizinho da parede, que é desenhado 1 tile mais fundo na janela dupla.
_CLIMB_HIDE_MARGIN = 1.55
_CLIMB_HIDE_UNTIL = 14
# No cruzamento, a perna que já passou sai inteira para a frente dos tijolos
_CLIMB_SHOW_MARGIN = 0.25


def build_window_traversal_waypoints(
    traversal: Dict[str, Any],
    frame_cap: int,
    fps: int = 24,
) -> Tuple[List[Dict[str, Any]], int]:
    """Trajeto contínuo de dentro para fora: sem pausas, facing fixo e profundidade medida do vão."""
    from blender_studio import iso_math

    w_in, w_out = traversal["inside_cell"], traversal["outside_cell"]
    plane = traversal["wall_plane"]
    facing = float(traversal["facing_deg"])
    cross_frame = (1 + _CLIMB_LAND_FRAME) // 2
    points = []
    for frame in (1, _CLIMB_HIDE_UNTIL, cross_frame, _CLIMB_LAND_FRAME):
        k = (frame - 1) / float(_CLIMB_LAND_FRAME - 1)
        points.append(
            {
                "frame": frame,
                "gx": round(float(w_in[0]) + (float(w_out[0]) - float(w_in[0])) * k, 4),
                "gy": round(float(w_in[1]) + (float(w_out[1]) - float(w_in[1])) * k, 4),
            }
        )
    landing = [c for c in (traversal.get("landing_cells") or []) if isinstance(c, (list, tuple)) and len(c) == 2]
    end_frame = _CLIMB_LAND_FRAME
    if len(landing) >= 2:
        steps, end_frame = build_path_waypoints(
            [list(c) for c in landing],
            fps=fps,
            tiles_per_sec=SURVIVOR_WALK_TPS,
            start_frame=_CLIMB_LAND_FRAME,
            end_frame_cap=max(_CLIMB_WALK_FRAME + 8, int(frame_cap)),
            fallback_facing=facing,
            truncate_at_cap=True,
        )
        points += [{k: s[k] for k in ("frame", "gx", "gy")} for s in steps[1:]]
    side = "gy" if plane["axis"] == "x" else "gx"
    # Janela de fundo (N/W): quem está dentro fica à frente da parede e o recuo se inverte
    out_sign = 1.0 if (w_out[0] + w_out[1]) > (w_in[0] + w_in[1]) else -1.0
    for p in points:
        depth = iso_math.depth_across_wall(plane, p["gx"], p["gy"])
        depth += iso_math.TILE_DEPTH_STEP * (p[side] - points[0][side])
        if p["frame"] <= _CLIMB_HIDE_UNTIL:
            depth -= iso_math.TILE_DEPTH_STEP * _CLIMB_HIDE_MARGIN * out_sign
        elif p["frame"] == cross_frame:
            depth += iso_math.TILE_DEPTH_STEP * _CLIMB_SHOW_MARGIN * out_sign
        p.update(facing_deg=facing, depth_override=round(depth, 4))
    return points, end_frame


def _pick_pz_anim_from_director_action(
    role: str,
    character_action: str,
    catalog: Optional[Dict[str, Any]],
    scene_index: int = 0,
    has_window: bool = False,
) -> Optional[Dict[str, Any]]:
    """Mapeia `director.character_action` diretamente para o catálogo nativo `Bip01` sem regex."""
    cats = (catalog or {}).get("categories") or {}
    if not cats:
        return None
    role_low = str(role or "survivor").strip().lower()
    if role_low == "zombie":
        act_z = str(character_action or "").strip().lower()
        if act_z == "zombie_idle":
            prefs = ("zombie_idle", "zombie_walk")
        elif act_z == "zombie_run":
            prefs = ("zombie_run", "zombie_walk")
        elif act_z == "zombie_bite":
            prefs = ("zombie_bite", "zombie_attack", "zombie_walk")
        elif act_z == "zombie_attack":
            prefs = ("zombie_attack", "zombie_bite", "zombie_walk")
        else:
            prefs = ("zombie_walk", "zombie_idle")
    else:
        act = str(character_action or "idle_alert").strip().lower()
        act_map = {
            "idle_alert": ("idle", "walk"),
            "look_around": ("look_around", "idle"),
            "loot_mid": ("loot_mid", "idle"),
            "loot_low": ("loot_low", "crouch", "idle"),
            "pour_water": ("pour_water", "loot_mid", "idle"),
            "extinguish": ("extinguish", "pour_water", "idle"),
            "walk": ("walk", "idle"),
            "run": ("run", "sprint", "walk"),
            "flee_door": ("run", "walk"),
            "climb_window": ("climb_window", "walk") if has_window else ("walk", "idle"),
            "climb_window_out": ("climb_window", "walk") if has_window else ("walk", "idle"),
            "climb_window_start": ("climb_window_start", "climb_window", "walk"),
            "climb_window_end": ("climb_window_end", "climb_window", "run"),
            "shove": ("push", "melee_swing", "idle"),
            "bandage": ("bandage", "idle"),
            "hit_react": ("hit_react", "idle"),
            "death": ("death", "hit_react", "idle"),
        }
        if act in CATALOG_ACTION_ITEMS and str((catalog or {}).get("game_dir") or "") == str(get_pz_game_dir() or ""):
            # Agachado sem trajeto usa o clipe parado, para não patinar no lugar
            wanted = ["sneak", "idle"] if act == "sneak" else act
            best = resolve_best_animation(wanted, actor_type="survivor", require_standing=True)
            if best and os.path.isfile(str(best.get("path") or "")):
                return {**best, "category": act}
        prefs = act_map.get(act, ("idle", "walk"))
    for cname in prefs:
        items = cats.get(cname) or []
        valid = [it for it in items if it.get("path") and os.path.isfile(str(it["path"]))]
        if not valid:
            continue
        if cname in _DETERMINISTIC_CATEGORIES:
            # Descarta clipes que pressupõem arma/bolsa na mão (ex.: `Bob_RunBat`) se houver opção livre
            valid = [it for it in valid if not required_prop(str(it.get("name") or "").lower())] or valid
            valid = [it for it in valid if not is_locomotion_variant(str(it.get("name") or ""))]
            if not valid:
                continue
        if cname in _DETERMINISTIC_CATEGORIES or cname in ("idle", "zombie_idle"):
            return dict(valid[0])
        return dict(valid[abs(int(scene_index)) % min(len(valid), 2)])
    return None


def _find_pz_hand_model_x(filenames: Sequence[str], game_dir: Optional[str] = None) -> str:
    """Localiza um modelo `.x`/`.X` estático de item na mão em `media/models_X` (somente leitura)."""
    eff_g = str(game_dir or get_pz_game_dir() or "").strip()
    if not eff_g:
        return ""
    mroot = os.path.join(eff_g, "media", "models_X")
    if not os.path.isdir(mroot):
        return ""
    rel_candidates = (
        "",
        os.path.join("weapons", "1handed"),
        os.path.join("weapons", "2handed"),
        os.path.join("weapons", "firearm"),
        "WorldItems",
    )
    for fname in filenames:
        for sub in rel_candidates:
            cand = os.path.join(mroot, sub, fname) if sub else os.path.join(mroot, fname)
            if os.path.isfile(cand):
                return cand
    return ""


def get_custom_props_dir(custom_props_dir: Optional[str] = None) -> str:
    """Pasta plug-and-play para props `.glb` externos (TRELLIS.2) fora do repositório."""
    if custom_props_dir:
        return str(custom_props_dir).strip().strip('"')
    env_dir = os.environ.get("VF_PZ_CUSTOM_PROPS_DIR", "").strip().strip('"')
    if env_dir:
        return env_dir
    try:
        from core.video_factory.pz_pack_reader import get_pz_cache_dir

        return os.path.join(get_pz_cache_dir(), "custom_props")
    except Exception:
        return os.path.join(r"I:\PZ-Assets-Blender", "custom_props")


def resolve_custom_glb_prop(prop_name: str, custom_props_dir: Optional[str] = None) -> str:
    """Localiza `<prop_name>.glb` (ou `.gltf`) em `custom_props/` com proteção anti-path-traversal."""
    raw = str(prop_name or "").strip()
    if not raw or ".." in raw or "/" in raw or "\\" in raw or ":" in raw:
        return ""
    clean = re.sub(r"[^a-z0-9_\-]", "", os.path.splitext(raw)[0].lower())
    if not clean:
        return ""
    base_dir = get_custom_props_dir(custom_props_dir)
    if not base_dir or not os.path.isdir(base_dir):
        return ""
    from pathlib import Path

    root = Path(base_dir).resolve()
    for ext in (".glb", ".gltf"):
        cand = (root / f"{clean}{ext}").resolve()
        try:
            if not cand.is_relative_to(root):
                continue
        except AttributeError:
            if not str(cand).startswith(str(root)):
                continue
        if cand.is_file() and cand.stat().st_size > 256:
            return str(cand)
    return ""


def _resolve_director_hand_item_gear(
    hand_item: str,
    existing_gear: Dict[str, Any],
    game_dir: Optional[str] = None,
    custom_props_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Acopla `director.hand_item` priorizando `.glb` customizado (TRELLIS.2) -> `.X` -> procedural."""
    updated = dict(existing_gear or {})
    hi = str(hand_item or "none").strip().lower()
    if hi in ("", "none"):
        updated.pop("hand_item", None)
        return updated

    # Prioridade 1: prop 3D externo .glb em I:\PZ-Assets-Blender\custom_props\<hand_item>.glb
    custom_glb = resolve_custom_glb_prop(hi, custom_props_dir=custom_props_dir)
    if custom_glb:
        updated["hand_item"] = {
            "id": hi,
            "custom_glb_path": custom_glb,
            "bone_slot": "right_hand",
            "target_size": 0.38,
        }
        return updated

    if hi == "extinguisher":
        updated["hand_item"] = {
            "id": "extinguisher",
            "procedural": "extinguisher",
            "bone_slot": "right_hand",
        }
        return updated

    direct_x_map = {
        "water_bottle": ("WaterBottle.X", "WaterBottle.x"),
        "canned_soup": ("CanClosed.X", "CanClosed.x"),
        "crowbar": ("Crowbar.X", "Crowbar.x"),
        "axe": ("FireAxe.X", "HandAxe.X", "WoodAxe.X"),
        "pan": ("FryingPan.X", "SaucePan.X"),
        "flashlight": ("FlashLight.X", "HandTorch.X"),
        "handgun": ("Handgun.X",),
        "hammer": ("Hammer.X",),
        "shovel": ("Shovel.X",),
    }
    x_names = direct_x_map.get(hi)
    if x_names:
        found_x = _find_pz_hand_model_x(x_names, game_dir=game_dir)
        if found_x:
            updated["hand_item"] = {
                "id": hi,
                "model_path": found_x,
                "texture_path": "",
                "is_skinned": False,
                "bone_slot": "right_hand",
            }
            return updated

    alias_map = {
        "crowbar": "crowbar",
        "axe": "axe",
        "pan": "frying_pan",
        "flashlight": "flashlight",
    }
    target_id = alias_map.get(hi)
    if not target_id:
        updated.pop("hand_item", None)
        return updated
    try:
        from core.video_factory.pz_character_studio import scan_pz_3d_character_assets

        cat_3d = scan_pz_3d_character_assets(game_dir=game_dir)
        for it in (cat_3d.get("hand_items") or []):
            if str(it.get("id") or "").lower() == target_id and os.path.isfile(it.get("path") or ""):
                updated["hand_item"] = {
                    "id": it["id"],
                    "model_path": it["path"],
                    "texture_path": it.get("texture_path") or "",
                    "is_skinned": False,
                    "bone_slot": "right_hand",
                }
                return updated
    except Exception:
        pass
    updated.pop("hand_item", None)
    return updated


_ZOMBIE_HAIR_TINTS: Tuple[Tuple[float, float, float, float], ...] = (
    (0.11, 0.08, 0.06, 1.0),  # castanho escuro
    (0.24, 0.16, 0.09, 1.0),  # castanho médio
    (0.06, 0.06, 0.07, 1.0),  # preto
    (0.38, 0.34, 0.28, 1.0),  # grisalho
    (0.46, 0.33, 0.16, 1.0),  # loiro sujo
    (0.32, 0.14, 0.08, 1.0),  # ruivo escuro
)


def _zombie_motion_beats(
    waypoints: Sequence[Dict[str, Any]],
    walk_path: str,
    idle_path: str,
    total_frames: int,
    min_hold_frames: int = 12,
) -> List[Dict[str, Any]]:
    """Alterna `zombie_walk`/`zombie_idle` conforme o deslocamento real (parado nunca anda no lugar)."""
    spans: List[List[Any]] = []
    for a, b in zip(waypoints, waypoints[1:]):
        moving = math.hypot(float(b["gx"]) - float(a["gx"]), float(b["gy"]) - float(a["gy"])) > 0.03
        if spans and spans[-1][2] == moving:
            spans[-1][1] = int(b["frame"])
        else:
            spans.append([int(a["frame"]), int(b["frame"]), moving])
    merged: List[List[Any]] = []
    for sp in spans:
        if merged and (sp[1] - sp[0] < min_hold_frames or merged[-1][2] == sp[2]):
            merged[-1][1] = sp[1]
        else:
            merged.append(list(sp))
    beats: List[Dict[str, Any]] = []
    for start, _end, moving in merged or [[1, total_frames, False]]:
        anim = walk_path if (moving or not idle_path) else idle_path
        beats.append(
            {
                "at": round((start - 1) / float(max(1, total_frames - 1)), 3),
                "start_frame": int(start),
                "action": "zombie_walk" if anim == walk_path else "zombie_idle",
                "facing_deg": float(waypoints[0].get("facing_deg") or -125.0),
                "native_anim_path": anim,
                "one_shot": False,
                "lock_standing_height": True,
                "cell_offset": [0, 0],
            }
        )
    return beats


def _build_varied_zombie_appearance(
    z_idx: int,
    scene_idx: int,
    game_dir: Optional[str] = None,
    environment: str = "city_street",
) -> Dict[str, Any]:
    """Gera aparência contextual de zumbi via outfits oficiais do PZ (fallback civil variado)."""
    try:
        from core.video_factory.pz_outfit_catalog import pick_zombie_outfit_for_environment

        official = pick_zombie_outfit_for_environment(
            environment=environment,
            seed_idx=(int(scene_idx) * 3 + int(z_idx)),
            gender="male",
            game_dir=game_dir,
            scene_idx=int(scene_idx),
        )
        if official and official.get("skin_png_path"):
            return official
    except Exception:
        pass

    variant_idx = (int(scene_idx) * 3 + int(z_idx)) % 8
    z_skin = build_pz_character_skin(role="zombie", variant=variant_idx, bloody=True, dirty=True) or ""
    z_gear: Dict[str, Any] = {}
    z_clothes: List[Dict[str, Any]] = []
    try:
        from core.video_factory.pz_character_studio import scan_pz_3d_character_assets

        cat_3d = scan_pz_3d_character_assets(game_dir=game_dir)
        hairs = [
            h for h in (cat_3d.get("hairs") or [])
            if h.get("path")
            and os.path.isfile(h["path"])
            and str(h.get("gender") or "male").lower() == "male"
            and "bald" not in str(h.get("id") or "").lower()
        ]
        if hairs:
            chosen_hair = hairs[(int(scene_idx) * 5 + int(z_idx) * 7) % len(hairs)]
            z_gear["hair"] = {
                "id": str(chosen_hair.get("id") or "hair"),
                "model_path": str(chosen_hair["path"]),
                "texture_path": str(chosen_hair.get("texture_path") or ""),
                "tint_color": list(_ZOMBIE_HAIR_TINTS[variant_idx % len(_ZOMBIE_HAIR_TINTS)]),
                "is_skinned": bool(chosen_hair.get("is_skinned", False)),
                "bone_slot": "head",
            }
    except Exception:
        pass
    # Se houver jaqueta civil opcional (NUNCA Bob_BoilerSuit.X nem Bob_JacketPadded.X)
    eff_g = str(game_dir or get_pz_game_dir() or "").strip()
    if eff_g and variant_idx % 2 == 1:
        civ_candidates = (
            ("Bob_Jacket.x", os.path.join("JacketLong", "JacketLong_BrownLeather.png")),
            ("Bob_HoodieDOWN.x", os.path.join("Hoodie", "HoodieDOWN.png")),
        )
        c_model, c_tex = civ_candidates[variant_idx % len(civ_candidates)]
        m_full = os.path.join(eff_g, "media", "models_X", "Skinned", "Clothes", c_model)
        t_full = os.path.join(eff_g, "media", "textures", "Clothes", c_tex)
        if os.path.isfile(m_full) and os.path.isfile(t_full):
            z_clothes.append({"model_path": m_full, "texture_path": t_full})
    return {
        "skin_png_path": z_skin,
        "gear": z_gear,
        "skinned_clothes": z_clothes,
        "frame_offset": (int(z_idx) * 13 + int(scene_idx) * 5) % 24,
    }


def build_scene_render_cmd(blender_exe: str, script_path: str, target_path: str, batch: bool = False) -> List[str]:
    """Linha de comando do Blender para uma cena (`--spec`) ou para o lote (`--batch-manifest`)."""
    cmd = [blender_exe, "--background", "--factory-startup", "--python", script_path, "--"]
    if batch:
        return [*cmd, "--batch-manifest", target_path]
    if os.path.basename(script_path) == os.path.basename(BLENDER_DIORAMA_SCRIPT_PATH):
        cmd.append("--spec")
    return [*cmd, target_path]


def write_batch_manifest(clips_dir: str, spec_paths: Sequence[str]) -> str:
    """Grava o manifesto das cenas do job a renderizar em uma única instância do Blender."""
    manifest_path = os.path.join(clips_dir, "batch_manifest.json")
    _write_json_atomic(
        manifest_path,
        {
            "version": 1,
            "specs": [os.path.abspath(p) for p in spec_paths],
            "report_path": os.path.join(os.path.abspath(clips_dir), "batch_report.json"),
        },
    )
    return manifest_path


def run_blender_spec(blender_exe: str, script_path: str, spec_path: str, timeout_sec: float) -> "subprocess.CompletedProcess[str]":
    """Renderiza uma única cena a partir do spec (cena isolada, capa ou nova tentativa)."""
    with _BLENDER_RENDER_LOCK:
        return subprocess.run(
            build_scene_render_cmd(blender_exe, script_path, spec_path),
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
            **_blender_subprocess_kwargs(),
        )


def run_blender_batch(
    blender_exe: str,
    script_path: str,
    clips_dir: str,
    jobs: Sequence[Dict[str, Any]],
    on_scene_done: Optional[Callable[[int, bool], None]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Renderiza `jobs` (`spec_path`, `timeout_sec`) em um só Blender.

    Devolve `{spec_path absoluto: linha do relatório}`. Se o processo travar em uma cena ou cair, as
    cenas já concluídas permanecem válidas e as demais ficam de fora para o chamador refazer.
    """
    manifest_path = write_batch_manifest(clips_dir, [str(j["spec_path"]) for j in jobs])
    report_path = os.path.join(os.path.abspath(clips_dir), "batch_report.json")
    if os.path.isfile(report_path):
        os.remove(report_path)

    lines: "queue.Queue[Optional[str]]" = queue.Queue()

    def _pump(stream: Any) -> None:
        for raw in stream:
            lines.put(raw)
        lines.put(None)

    with _BLENDER_RENDER_LOCK:
        proc = subprocess.Popen(
            build_scene_render_cmd(blender_exe, script_path, manifest_path, batch=True),
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_blender_subprocess_kwargs(),
        )
        reader = threading.Thread(target=_pump, args=(proc.stdout,), daemon=True)
        reader.start()
        done = 0
        # O prazo é por cena: cada conclusão reinicia o relógio com o limite da próxima
        deadline = time.monotonic() + float(jobs[0]["timeout_sec"])
        try:
            while True:
                try:
                    line = lines.get(timeout=max(0.05, deadline - time.monotonic()))
                except queue.Empty:
                    registrar_log(f"[VideoFactory] Lote do Blender excedeu o tempo na cena {done + 1}/{len(jobs)}.")
                    break
                if line is None:
                    break
                mark = _BATCH_LINE_RE.search(line)
                if mark:
                    done += 1
                    if on_scene_done:
                        on_scene_done(done, mark.group(1) == "OK")
                    if done < len(jobs):
                        deadline = time.monotonic() + float(jobs[done]["timeout_sec"])
        finally:
            if done < len(jobs) and proc.poll() is None:
                proc.kill()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
            reader.join(timeout=5)
            if proc.stdout:
                proc.stdout.close()

    try:
        with open(report_path, "r", encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {os.path.abspath(str(r.get("spec_path"))): r for r in (report.get("scenes") or []) if isinstance(r, dict)}


def render_scenes_with_blender(
    scenes: List[Dict[str, Any]],
    job_dir: str,
    width: int,
    height: int,
    fps: int = 30,
    visual_preset: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    timeout_per_scene: Optional[int] = None,
    scene_mode: Optional[str] = "realistic",
    force_blender: bool = False,
    protagonist_character_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Renderiza clipes cena por cena no Blender Headless (EEVEE) com suporte a `realistic` e `diorama_pz`."""
    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador para renderização headless.")

    eff_mode = normalize_scene_mode(scene_mode)
    use_diorama = is_diorama_scene_mode(eff_mode)
    is_cutscene = eff_mode == "pz_cutscene"
    diorama_tiles: Dict[str, Any] = {}
    if use_diorama:
        try:
            if not os.path.isfile(BLENDER_DIORAMA_SCRIPT_PATH):
                raise RuntimeError(f"Script Diorama não encontrado: {BLENDER_DIORAMA_SCRIPT_PATH}")
            diorama_tiles = prepare_diorama_tile_kit()
        except Exception as dio_exc:
            registrar_log(
                f"[VideoFactory] Modo '{eff_mode}' indisponível ({dio_exc}); usando fallback limpo para 'realistic'."
            )
            eff_mode = "realistic"
            use_diorama = False
            is_cutscene = False
            diorama_tiles = {}

    active_script = BLENDER_DIORAMA_SCRIPT_PATH if use_diorama else BLENDER_SCRIPT_PATH
    if not os.path.isfile(active_script):
        raise RuntimeError(f"Script Blender não encontrado: {active_script}")

    clips_dir = os.path.join(job_dir, "blender_clips")
    os.makedirs(clips_dir, exist_ok=True)
    model_paths = resolve_active_3d_models(for_threejs=False)
    mixamo_anims = scan_mixamo_animations()
    pz_rigged = detect_pz_rigged_meshes() if is_cutscene else {"male": "", "female": "", "any": ""}
    cinematic_assets = _resolve_cinematic_assets()
    hdri_path = str(cinematic_assets.get("hdri_path") or "")
    script_version = get_blender_script_version(active_script)
    eff_timeout = get_blender_timeout_sec(timeout_per_scene)
    hash_extras = dict(cinematic_assets)
    if use_diorama:
        hash_extras["diorama_tiles"] = {
            k: v for k, v in diorama_tiles.items() if k in {"floor_interior", "floor_street", "wall_w", "wall_n", "wall_corner", "furniture", "appliances", "vegetation", "street"}
        }

    scene_video_map: Dict[str, str] = {}
    scene_clip_frames_map: Dict[str, int] = {}
    scene_no_loop_map: Dict[str, bool] = {}
    all_scene_ids = {str(sc.get("id") or f"cena_{i + 1}") for i, sc in enumerate(scenes)}
    scenes_meta: List[Dict[str, Any]] = []
    blender_warnings: List[str] = []
    failed_scenes: List[int] = []
    clean_cover_path = ""
    cover_scene_idx = len(scenes) // 2 if scenes else 0
    cached_count = 0
    rendered_count = 0

    def _register_scene_clip(idx_val: int, sid_val: str, artifact_val: str, loop_30fps: int, no_loop: bool = False) -> None:
        # Chaves canônicas sem colisão entre scene_id e índice
        scene_video_map[f"idx_{idx_val}"] = artifact_val
        scene_video_map[f"id_{sid_val}"] = artifact_val
        scene_clip_frames_map[f"idx_{idx_val}"] = int(loop_30fps)
        scene_clip_frames_map[f"id_{sid_val}"] = int(loop_30fps)
        if no_loop:
            scene_no_loop_map[f"idx_{idx_val}"] = True
            scene_no_loop_map[f"id_{sid_val}"] = True
        # Retrocompatibilidade segura: nunca sobrescreve o scene_id de outra cena com str(idx)
        scene_video_map[sid_val] = artifact_val
        scene_clip_frames_map[sid_val] = int(loop_30fps)
        if no_loop:
            scene_no_loop_map[sid_val] = True
        idx_str = str(idx_val)
        if idx_str not in all_scene_ids and idx_str not in scene_video_map:
            scene_video_map[idx_str] = artifact_val
            scene_clip_frames_map[idx_str] = int(loop_30fps)
            if no_loop:
                scene_no_loop_map[idx_str] = True

    def _read_no_loop_meta(artifact_val: str, fallback: bool = False) -> bool:
        meta_file = f"{artifact_val}.loop_meta.json"
        if os.path.isfile(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as fh:
                    lm = json.load(fh)
                if "no_loop" in lm:
                    return bool(lm.get("no_loop"))
            except (OSError, ValueError):
                pass
        return bool(fallback)

    def _read_loop_frames_30fps(artifact_val: str, fallback_frames: int, fallback_fps: int) -> int:
        meta_file = f"{artifact_val}.loop_meta.json"
        no_lp = _read_no_loop_meta(artifact_val, False)
        cap = 360 if no_lp else 120
        if os.path.isfile(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as fh:
                    lm = json.load(fh)
                val = int(lm.get("loop_frames_30fps") or 0)
                if 18 <= val <= cap:
                    return val
            except (OSError, ValueError):
                pass
        max_fb = 360 if no_lp else 90
        return max(24, min(max_fb, int(round(max(12, fallback_frames) * 30.0 / max(1, fallback_fps)))))

    diorama_world_state: Optional[Dict[str, Any]] = None
    pz_anim_catalog: Optional[Dict[str, Any]] = None
    has_pz_male_x = False
    has_pz_female_x = False
    surv_archetype: Dict[str, Any] = {"clothes_3d": []}
    zom_archetype: Dict[str, Any] = {"clothes_3d": []}
    custom_protagonist_id = str(protagonist_character_id or "").strip().lower()
    custom_protagonist_profile: Optional[Dict[str, Any]] = None
    custom_protagonist_spec: Optional[Dict[str, Any]] = None
    custom_protagonist_bloody_spec: Optional[Dict[str, Any]] = None
    fire_sprite_paths_cache: Optional[List[str]] = None

    def _get_pz_fire_sprites() -> List[str]:
        nonlocal fire_sprite_paths_cache
        if fire_sprite_paths_cache is not None:
            return fire_sprite_paths_cache
        out_sprites: List[str] = []
        try:
            tile_names = [f"Fire_01_{i}" for i in range(12)]
            extracted = extract_tiles_by_prefixes(tile_names=tile_names)
            tiles_map = extracted.get("tiles") or {}
            for tn in tile_names:
                p = str(tiles_map.get(tn) or "")
                if p and os.path.isfile(p):
                    out_sprites.append(p)
        except Exception:
            out_sprites = []
        if not out_sprites:
            eff_g = get_pz_game_dir()
            if eff_g:
                fb_flame = os.path.join(eff_g, "media", "textures", "FireFlame.png")
                if os.path.isfile(fb_flame):
                    out_sprites.append(fb_flame)
        fire_sprite_paths_cache = out_sprites
        return out_sprites

    if use_diorama:
        try:
            pz_idx = build_or_load_pz_index()
            diorama_world_state = build_video_director_bible(scenes=scenes, index=pz_idx)
        except Exception:
            diorama_world_state = None
        if is_cutscene:
            try:
                eff_pz_game = get_pz_game_dir()
                loaded_prof = resolve_character_tolerant(
                    custom_protagonist_id or None,
                    fallback_to_first=True,
                )
                if loaded_prof:
                    custom_protagonist_profile = loaded_prof
                    custom_protagonist_id = str(loaded_prof.get("id") or "")
                    custom_protagonist_spec = resolve_character_render_spec(loaded_prof, game_dir=eff_pz_game)
                has_pz_male_x = bool(
                    eff_pz_game
                    and os.path.isfile(os.path.join(eff_pz_game, "media", "models_X", "Skinned", "MaleBody.x"))
                )
                has_pz_female_x = bool(
                    eff_pz_game
                    and os.path.isfile(os.path.join(eff_pz_game, "media", "models_X", "Skinned", "FemaleBody.x"))
                )
                if has_pz_male_x or has_pz_female_x:
                    pz_anim_catalog = build_or_load_pz_anim_catalog(game_dir=eff_pz_game)
                    if not custom_protagonist_spec:
                        surv_archetype = resolve_pz_archetype(scenes, role="survivor", game_dir=eff_pz_game)
                    zom_archetype = resolve_pz_archetype(scenes, role="zombie", game_dir=eff_pz_game)
            except Exception:
                pz_anim_catalog = None
                has_pz_male_x = False
                has_pz_female_x = False

    # Estado cumulativo de sangue/sujeira do protagonista (nunca desaparece em cenas seguintes!)
    cumulative_bloody = bool(custom_protagonist_profile.get("bloody")) if custom_protagonist_profile else False
    collected_plans: List[Dict[str, Any]] = []
    collected_specs: List[Dict[str, Any]] = []
    pre_gate_report: Dict[str, Any] = {}
    pending: List[Dict[str, Any]] = []

    for idx, scene in enumerate(scenes):
        scene_id = str(scene.get("id") or f"cena_{idx + 1}")
        dur_frames = max(15, int(scene.get("duration_frames") or 90))
        cover_jpg = os.path.join(clips_dir, "clean_cover.jpg") if idx == cover_scene_idx else ""
        meta_path = os.path.join(clips_dir, f"scene_{idx + 1:02d}.meta.json")

        survivor_anim_path = ""
        zombie_anim_path = ""
        char_model_path = ""
        char_anim_path = ""
        char_cell = [2, 2]
        characters_spec: List[Dict[str, Any]] = []
        scene_effects: Dict[str, Any] = {}
        render_mode = "loop"
        eff_fps = min(24, max(12, int(fps)))
        eff_loop_frames = min(dur_frames, 48)

        if use_diorama:
            try:
                scene_plan = build_diorama_plan(
                    scene=scene,
                    world_state=diorama_world_state,
                    scene_index=idx,
                    width=int(width),
                    height=int(height),
                    cutscene=is_cutscene,
                )
            except Exception as dio_exc:
                registrar_log(
                    f"[VideoFactory] Plano espacial '{eff_mode}' falhou na cena {idx + 1} ({dio_exc}); usando kit base."
                )
                scene_plan = {
                    "theme": "fallback",
                    "placements": [],
                    "effects": {},
                    "character_cell": [2, 2],
                    "zombie_cells": [],
                    "layout_hash": "fallback",
                }
            scene_director = scene.get("director") if isinstance(scene.get("director"), dict) else None
            scene_effects = dict(scene_plan.get("effects") or {})
            if scene_effects.get("fire"):
                scene_effects["fire_sprite_paths"] = _get_pz_fire_sprites()
            scene_theme = str(scene_plan.get("theme") or "")
            scene_room_id = str(scene_plan.get("room_id") or scene_theme)
            scene_lighting = str(scene_plan.get("lighting") or "")
            scene_time_of_day = str(scene_plan.get("time_of_day") or "")
            scene_camera_framing = str(scene_plan.get("camera_framing") or "")
            scene_hand_item = str(scene_plan.get("hand_item") or (scene_director.get("hand_item") if scene_director else "none") or "none")
            scene_has_window = bool(scene_plan.get("has_window", False))
            scene_window_cell = scene_plan.get("window_cell")
            scene_is_interior = bool(scene_plan.get("is_interior", True))
            surv_facing_deg = float(scene_plan.get("character_facing_deg", DEFAULT_CHARACTER_FACING_DEG))
            char_cell = list(scene_plan.get("character_cell") or [2, 2])
            zombie_cells = list(scene_plan.get("zombie_cells") or [])
            protagonist_variant = int((diorama_world_state or {}).get("protagonist_variant", 0))

            # Coerência semântica em runtime (corrige inclusive jobs antigos em visual_only)
            from core.video_factory.script_guard import (
                enforce_semantic_item_and_escape_coherence,
                infer_zombie_behavior,
            )

            scene_zombie_behavior = str(scene_plan.get("zombie_behavior") or "").strip().lower()
            if scene_zombie_behavior not in ("ambient", "converge", "surround_attack"):
                scene_zombie_behavior = infer_zombie_behavior(scene, scene_director)
            scene_power_out = bool(scene_plan.get("power_out", False))
            scene_camera_follow = bool(scene_plan.get("camera_follow_enabled", False))

            eff_action_in = str((scene_director or {}).get("character_action") or "idle_alert")
            eff_facing_in = str((scene_director or {}).get("character_facing") or "camera_3_4")
            eff_action, eff_facing_mode, scene_hand_item = enforce_semantic_item_and_escape_coherence(
                scene_obj=scene,
                env=scene_theme,
                action=eff_action_in,
                facing=eff_facing_in,
                hand_item=scene_hand_item,
                hazard=str(scene_effects.get("hazard_state") or ("fire_small" if scene_effects.get("fire") else "none")),
            )
            if not scene_is_interior and scene_effects.get("fire") and eff_action_in == "climb_window" and not scene_plan.get("escape_window_traversal"):
                eff_action = "run"
                eff_facing_mode = "camera_3_4"
                surv_facing_deg = -135.0
                if not scene_plan.get("region_id") and isinstance(scene_window_cell, (list, tuple)) and len(scene_window_cell) == 2:
                    char_cell = [int(scene_window_cell[0]), min(5, int(scene_window_cell[1]) + 2)]
            elif not scene_plan.get("region_id"):
                if eff_facing_mode == "focal_object":
                    surv_facing_deg = -35.0
                elif eff_facing_mode == "camera_3_4":
                    surv_facing_deg = DEFAULT_CHARACTER_FACING_DEG
            # Respeita rebaixamento seguro determinado pelo NavGrid (sem ponto de uso acessível)
            action_was_downgraded = False
            if scene_plan.get("action_effective"):
                if str(scene_plan["action_effective"]) != eff_action:
                    action_was_downgraded = True
                eff_action = str(scene_plan["action_effective"])
                if scene_plan.get("action_downgraded_reason"):
                    action_was_downgraded = True
                    registrar_log(f"[VideoFactory] Cena {idx + 1}: {scene_plan['action_downgraded_reason']}")

            if scene_hand_item == "none":
                scene_hand_item = CATALOG_ACTION_ITEMS.get(eff_action, "none")

            if is_cutscene:
                moodles_str = " ".join(str(m).lower() for m in (scene.get("moodles") or []))
                if "sangr" in moodles_str or "bleed" in moodles_str:
                    cumulative_bloody = True
                surv_bloody = cumulative_bloody
                if custom_protagonist_spec and custom_protagonist_profile:
                    surv_gender = str(custom_protagonist_spec.get("gender") or "male")
                    surv_role = str(custom_protagonist_spec.get("role") or "survivor")
                    has_surv_body_x = has_pz_female_x if surv_gender == "female" else has_pz_male_x
                    native_mesh = str(pz_rigged.get(surv_gender) or pz_rigged.get("any") or "")
                    surv_model = native_mesh or str(model_paths.get("survivor") or "")
                    active_prot_spec = custom_protagonist_spec
                    if surv_bloody and not custom_protagonist_profile.get("bloody"):
                        if custom_protagonist_bloody_spec is None:
                            custom_protagonist_bloody_spec = resolve_character_render_spec(
                                custom_protagonist_profile,
                                force_bloody=True,
                            )
                        active_prot_spec = custom_protagonist_bloody_spec
                    surv_skin = str(active_prot_spec.get("skin_png_path") or "")
                    surv_gear = _resolve_director_hand_item_gear(scene_hand_item, dict(active_prot_spec.get("gear") or {}))
                    surv_clothes_3d: List[Dict[str, Any]] = []
                    if has_surv_body_x and pz_anim_catalog:
                        if scene_director and eff_action:
                            surv_native_anim = _pick_pz_anim_from_director_action(
                                surv_role,
                                eff_action,
                                pz_anim_catalog,
                                scene_index=idx,
                                has_window=(scene_has_window and scene_is_interior),
                            )
                        else:
                            surv_native_anim = pick_pz_native_animation(
                                surv_role,
                                scene,
                                pz_anim_catalog,
                                scene_index=idx,
                                theme=scene_theme,
                                has_window=(scene_has_window and scene_is_interior),
                            )
                    else:
                        surv_native_anim = None
                    use_bip01_surv = bool(has_surv_body_x and surv_native_anim and surv_native_anim.get("path"))
                else:
                    surv_gender = "male"
                    surv_role = "survivor"
                    native_mesh = str(pz_rigged.get("any") or "")
                    surv_model = native_mesh or str(model_paths.get("survivor") or "")
                    if has_pz_male_x and pz_anim_catalog:
                        if scene_director and eff_action:
                            surv_native_anim = _pick_pz_anim_from_director_action(
                                "survivor",
                                eff_action,
                                pz_anim_catalog,
                                scene_index=idx,
                                has_window=(scene_has_window and scene_is_interior),
                            )
                        else:
                            surv_native_anim = pick_pz_native_animation(
                                "survivor",
                                scene,
                                pz_anim_catalog,
                                scene_index=idx,
                                theme=scene_theme,
                                has_window=(scene_has_window and scene_is_interior),
                            )
                    else:
                        surv_native_anim = None
                    use_bip01_surv = bool(has_pz_male_x and surv_native_anim and surv_native_anim.get("path"))
                    surv_skin = build_pz_character_skin(role="survivor", variant=protagonist_variant, bloody=surv_bloody) or ""
                    surv_gear = _resolve_director_hand_item_gear(scene_hand_item, {})
                    surv_clothes_3d = list(surv_archetype.get("clothes_3d") or []) if use_bip01_surv else []

                if (
                    use_bip01_surv
                    and scene_is_interior
                    and surv_native_anim
                    and str(surv_native_anim.get("category") or "") == "climb_window"
                    and isinstance(scene_window_cell, (list, tuple))
                    and len(scene_window_cell) == 2
                ):
                    char_cell = [int(scene_window_cell[0]), int(scene_window_cell[1]) + 1]
                    surv_facing_deg = WINDOW_ACTION_FACING_DEG

                if (surv_model and os.path.isfile(surv_model)) or use_bip01_surv:
                    surv_anim = pick_mixamo_animation(surv_role, scene, mixamo_anims, scene_index=idx) or ""
                    characters_spec.append(
                        {
                            "role": surv_role,
                            "gender": surv_gender,
                            "rig_backend": "pz_bip01" if use_bip01_surv else "mixamo",
                            "native_anim_path": str(surv_native_anim["path"]) if use_bip01_surv else "",
                            "native_anim_category": str(surv_native_anim.get("category") or "") if use_bip01_surv else "",
                            "skinned_clothes": surv_clothes_3d,
                            "gear": surv_gear,
                            "character_id": custom_protagonist_id if custom_protagonist_spec else "",
                            "profile_hash": str(custom_protagonist_spec.get("profile_hash") or "") if custom_protagonist_spec else "",
                            "model_path": surv_model,
                            "anim_path": surv_anim,
                            "cell": char_cell,
                            "facing_deg": surv_facing_deg,
                            "skin_png_path": surv_skin,
                            "is_pz_native_mesh": bool(native_mesh) or use_bip01_surv,
                        }
                    )
                    char_model_path = surv_model
                    char_anim_path = surv_anim

                z_model = native_mesh or str(model_paths.get("zombie") or model_paths.get("survivor") or "")
                zombie_paths_plan = list(scene_plan.get("zombie_paths") or [])
                zombie_pursuit_plan = list(scene_plan.get("zombie_pursuit_waypoints") or [])
                if ((z_model and os.path.isfile(z_model)) or has_pz_male_x) and zombie_cells:
                    z_anim = pick_mixamo_animation("zombie", scene, mixamo_anims, scene_index=idx) or ""
                    max_zombies = 6 if scene_zombie_behavior in ("converge", "surround_attack") else 2
                    for z_idx, z_cell in enumerate(zombie_cells[:max_zombies]):
                        zp = list(zombie_paths_plan[z_idx]) if z_idx < len(zombie_paths_plan) else []
                        z_pwps = list(zombie_pursuit_plan[z_idx]) if z_idx < len(zombie_pursuit_plan) else []
                        z_has_path = len(z_pwps) >= 2 or len(zp) >= 2
                        z_action_pref = "zombie_walk" if z_has_path else "zombie_idle"
                        zom_native_anim = (
                            _pick_pz_anim_from_director_action(
                                "zombie",
                                z_action_pref,
                                pz_anim_catalog,
                                scene_index=idx + z_idx,
                            )
                            if (has_pz_male_x and pz_anim_catalog)
                            else None
                        )
                        use_bip01_zom = bool(has_pz_male_x and zom_native_anim and zom_native_anim.get("path"))
                        z_app = _build_varied_zombie_appearance(
                            z_idx=z_idx,
                            scene_idx=idx,
                            environment=scene_theme,
                        )
                        z_facing_init = -150.0 if z_idx == 0 else -100.0
                        if z_has_path:
                            try:
                                from blender_studio import iso_math as _im_z

                                z_facing_init = float(_im_z.facing_deg_between(zp[0], zp[1], default=z_facing_init))
                            except Exception:
                                pass
                        characters_spec.append(
                            {
                                "role": "zombie",
                                "gender": "male",
                                "rig_backend": "pz_bip01" if use_bip01_zom else "mixamo",
                                "native_anim_path": str(zom_native_anim["path"]) if use_bip01_zom else "",
                                "native_anim_category": str(zom_native_anim.get("category") or z_action_pref) if use_bip01_zom else "",
                                "skinned_clothes": z_app["skinned_clothes"] if use_bip01_zom else [],
                                "gear": z_app["gear"],
                                "frame_offset": z_app["frame_offset"],
                                "model_path": z_model,
                                "anim_path": z_anim,
                                "cell": list(z_cell),
                                "facing_deg": z_facing_init,
                                "skin_png_path": z_app["skin_png_path"],
                                "is_pz_native_mesh": bool(native_mesh) or use_bip01_zom,
                                "_planned_path": zp,
                                "_pursuit_waypoints": z_pwps,
                            }
                        )
            else:
                cand_char = str(model_paths.get("survivor") or "")
                if cand_char and os.path.isfile(cand_char):
                    char_model_path = cand_char
                    char_anim_path = pick_mixamo_animation("survivor", scene, mixamo_anims, scene_index=idx) or ""

            has_fire = bool(scene_effects.get("fire"))
            has_char = bool(characters_spec) or bool(char_model_path)
            raw_beats = (scene_director or {}).get("beats") if isinstance(scene_director, dict) else None
            # Frente 5: waypoints lineares no NavGrid (travessia de janela, approach_path ou locomotion_path)
            esc_trav = scene_plan.get("escape_window_traversal") if isinstance(scene_plan.get("escape_window_traversal"), dict) else None
            loco_path = list(scene_plan.get("locomotion_path") or [])
            approach_path = list(scene_plan.get("approach_path") or [])
            # Descarta beats antigos do script.json quando o NavGrid rebaixou a ação ou em travessia de janela
            if action_was_downgraded or (esc_trav is not None and eff_action in ("climb_window_out", "climb_window")):
                raw_beats = None
            if is_cutscene and has_char and not (isinstance(raw_beats, list) and len(raw_beats) >= 2):
                try:
                    from core.video_factory.script_guard import synthesize_director_beats

                    eff_dir_for_beats = dict(scene_director or {})
                    eff_dir_for_beats.pop("beats", None)
                    eff_dir_for_beats["character_action"] = eff_action
                    eff_dir_for_beats["character_facing"] = eff_facing_mode
                    eff_dir_for_beats["hand_item"] = scene_hand_item
                    eff_dir_for_beats["hazard_state"] = str(scene_effects.get("hazard_state") or "none")
                    raw_beats = synthesize_director_beats(
                        eff_dir_for_beats,
                        scene,
                        has_approach_path=(len(approach_path) >= 2),
                    )
                except Exception:
                    raw_beats = None

            scene_path_waypoints: List[Dict[str, Any]] = []
            path_end_frame = 0
            eff_fps = 24
            audio_sec = dur_frames / float(max(1, fps))
            target_proc_frames = process_frames_for_audio(audio_sec, eff_fps)
            if is_cutscene and has_char:
                if esc_trav is not None and eff_action in ("climb_window_out", "climb_window"):
                    scene_path_waypoints, path_end_frame = build_window_traversal_waypoints(
                        esc_trav, frame_cap=target_proc_frames - 10, fps=eff_fps
                    )
                    characters_spec[0]["wall_plane"] = esc_trav["wall_plane"]
                elif len(loco_path) >= 2 and eff_action in ("walk", "run", "flee_door"):
                    scene_path_waypoints, path_end_frame = build_path_waypoints(
                        loco_path,
                        fps=eff_fps,
                        tiles_per_sec=survivor_speed_for_action(eff_action),
                        start_frame=1,
                        end_frame_cap=max(60, target_proc_frames - 10),
                        fallback_facing=surv_facing_deg,
                        truncate_at_cap=True,
                    )
                elif len(approach_path) >= 2:
                    scene_path_waypoints, path_end_frame = build_path_waypoints(
                        approach_path,
                        fps=eff_fps,
                        tiles_per_sec=SURVIVOR_WALK_TPS,
                        start_frame=1,
                        end_frame_cap=max(40, int(0.36 * target_proc_frames)),
                        fallback_facing=surv_facing_deg,
                    )

            any_zombie_moving = any(
                (len(c.get("_pursuit_waypoints") or ()) >= 2 or len(c.get("_planned_path") or ()) >= 2)
                for c in characters_spec
                if c.get("role") == "zombie"
            )
            _SURFACE_INTERACT_ACTIONS = {
                "loot_mid", "loot_low", "pour_water", "extinguish", "cook", "carpentry_build", "farm_dig", "chop_tree", "eat_drink",
            }
            _ONE_SHOT_ACTIONS = {
                "climb_window_start",
                "climb_window",
                "climb_window_end",
                "climb_window_out",
                "shove",
                "bandage",
                "melee_swing",
                "firearm_shoot",
                "reload",
                "open_door",
            }
            _NON_STANDING_ACTIONS = {
                "sneak",
                "climb_window_start",
                "climb_window",
                "climb_window_end",
                "climb_window_out",
                "crouch",
                "loot_low",
                "fall",
                "death",
            }
            _LOCO_ACTIONS = {"walk", "run", "sprint", "flee_door"}

            is_process_scene = bool(
                is_cutscene
                and has_char
                and (
                    (isinstance(raw_beats, list) and len(raw_beats) >= 2)
                    or len(scene_path_waypoints) >= 2
                    or any_zombie_moving
                    or eff_action in _ONE_SHOT_ACTIONS
                    or eff_action in _SURFACE_INTERACT_ACTIONS
                )
            )
            scene_no_loop = False
            custom_scene_props: List[Dict[str, Any]] = []
            if isinstance(scene_director, dict):
                for pt_idx, ptag in enumerate(scene_director.get("props_tags") or ()):
                    glb_p = resolve_custom_glb_prop(str(ptag))
                    if glb_p:
                        custom_scene_props.append(
                            {
                                "name": f"CustomProp_{ptag}_{pt_idx}",
                                "prop_name": str(ptag),
                                "glb_path": glb_p,
                                "gx": min(4, 1 + pt_idx),
                                "gy": 1,
                                "target_size": 0.65,
                                "facing_deg": -125.0,
                            }
                        )

            if is_process_scene:
                scene_no_loop = True
                render_mode = "process"
                eff_fps = 24
                # Duração cobre 100% do áudio da cena + caminho (sem corte nem freeze no Remotion!)
                eff_loop_frames = max(target_proc_frames, path_end_frame + 6 if path_end_frame > 0 else target_proc_frames)
                eff_loop_frames = max(48, min(216, eff_loop_frames))
                resolved_beats: List[Dict[str, Any]] = []
                hazard_timeline: List[Dict[str, Any]] = []
                prev_haz = "none"
                prev_fac = "camera_3_4"

                if esc_trav is not None and eff_action in ("climb_window_out", "climb_window"):
                    # Sequência única one-shot de janela (0 repetição): abre -> atravessa -> aterrissa -> afasta -> idle
                    w_deg = float(esc_trav.get("facing_deg", surv_facing_deg))
                    w_land = [list(c) for c in (esc_trav.get("landing_cells") or []) if isinstance(c, (list, tuple)) and len(c) == 2]
                    win_seq: List[Tuple[int, str, str, float]] = [
                        (1, "climb_window_start", "window", w_deg),
                        (_CLIMB_END_FRAME, "climb_window_end", "window", w_deg),
                    ]
                    if len(w_land) >= 2 and path_end_frame > _CLIMB_WALK_FRAME + 2:
                        win_seq.append((_CLIMB_WALK_FRAME, "walk", "forward", w_deg))
                        win_seq.append((min(eff_loop_frames - 2, path_end_frame), "idle_alert", "forward", w_deg))
                    else:
                        win_seq.append((_CLIMB_WALK_FRAME, "idle_alert", "forward", w_deg))
                    base_haz = str(scene_effects.get("hazard_state") or ("fire_small" if scene_effects.get("fire") else "none"))
                    for b_idx, (sf, b_act, b_fac, b_deg) in enumerate(win_seq):
                        b_anim_info = (
                            _pick_pz_anim_from_director_action(
                                str(characters_spec[0].get("role") or "survivor"),
                                b_act,
                                pz_anim_catalog,
                                scene_index=idx + b_idx,
                                has_window=True,
                            )
                            if (pz_anim_catalog and characters_spec)
                            else None
                        )
                        resolved_beats.append(
                            {
                                "at": round((sf - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                "start_frame": sf,
                                "action": b_act,
                                "facing": b_fac,
                                "facing_deg": b_deg,
                                "hazard": base_haz,
                                "hand_item": scene_hand_item,
                                "hand_item_gear": _resolve_director_hand_item_gear(scene_hand_item, {}).get("hand_item"),
                                "native_anim_path": str((b_anim_info or {}).get("path") or ""),
                                "one_shot": b_act in _ONE_SHOT_ACTIONS,
                                "lock_standing_height": b_act not in _NON_STANDING_ACTIONS,
                                "cell_offset": [0, 0],
                            }
                        )
                        hazard_timeline.append({"start_frame": sf, "hazard": base_haz})
                else:
                    for b_idx, beat in enumerate((raw_beats or [])[:3]):
                        if not isinstance(beat, dict):
                            continue
                        b_at = max(0.0, min(0.95, float(beat.get("at", 0.0))))
                        b_act = str(beat.get("action") or "idle_alert").strip().lower()
                        b_fac = str(beat.get("facing") or "camera_3_4").strip().lower()
                        b_haz = str(beat.get("hazard") or "none").strip().lower()
                        b_hi = str(beat.get("hand_item") or "none").strip().lower()
                        if b_hi == "none":
                            b_hi = CATALOG_ACTION_ITEMS.get(b_act, "none")
                        b_off = list(beat.get("cell_offset") or [0, 0])
                        if len(b_off) != 2:
                            b_off = [0, 0]
                        # Anti-esteira: proíbe `walk`/`run`/`sprint`/`flee_door` sem caminho real
                        if b_act in _LOCO_ACTIONS and len(scene_path_waypoints) < 2:
                            b_act = "idle_alert" if b_idx == 0 else "look_around"
                        # Anti-repetição: colapsa beats consecutivos idênticos de ações one-shot (ex.: roteiros antigos)
                        if resolved_beats and b_act in _ONE_SHOT_ACTIONS and b_act == resolved_beats[-1]["action"]:
                            b_act = "look_around"
                        if b_fac == "camera_3_4":
                            b_facing_deg = -125.0
                        else:
                            b_facing_deg = surv_facing_deg
                        b_anim_info = (
                            _pick_pz_anim_from_director_action(
                                str(characters_spec[0].get("role") or "survivor"),
                                b_act,
                                pz_anim_catalog,
                                scene_index=idx + b_idx,
                                has_window=(scene_has_window and (scene_is_interior or esc_trav is not None)),
                            )
                            if (pz_anim_catalog and characters_spec)
                            else None
                        )
                        b_gear = _resolve_director_hand_item_gear(b_hi, {})
                        start_f = max(1, min(eff_loop_frames - 2, 1 + int(round(b_at * (eff_loop_frames - 1)))))
                        resolved_beats.append(
                            {
                                "at": round(b_at, 3),
                                "start_frame": start_f,
                                "action": b_act,
                                "facing": b_fac,
                                "facing_deg": b_facing_deg,
                                "hazard": b_haz,
                                "hand_item": b_hi,
                                "hand_item_gear": b_gear.get("hand_item"),
                                "native_anim_path": str((b_anim_info or {}).get("path") or ""),
                                "one_shot": b_act in _ONE_SHOT_ACTIONS,
                                "lock_standing_height": b_act not in _NON_STANDING_ACTIONS,
                                "cell_offset": [int(b_off[0]), int(b_off[1])],
                            }
                        )
                        hazard_timeline.append({"start_frame": start_f, "hazard": b_haz})
                        prev_haz = b_haz
                        prev_fac = b_fac

                    # Se há caminho real que termina antes do fim do clipe, transita p/ idle_alert no frame exato de chegada!
                    if len(scene_path_waypoints) >= 2 and path_end_frame > 0 and path_end_frame < eff_loop_frames - 4:
                        last_deg = float(scene_path_waypoints[-1]["facing_deg"])
                        resolved_beats = [b for b in resolved_beats if int(b["start_frame"]) < path_end_frame]
                        resolved_beats = [
                            b
                            for i, b in enumerate(resolved_beats)
                            if i == 0
                            or b["action"] not in _LOCO_ACTIONS
                            or any(b[k] != resolved_beats[i - 1][k] for k in ("action", "hazard", "hand_item"))
                        ]
                        if not resolved_beats:
                            b_loco_anim = (
                                _pick_pz_anim_from_director_action(
                                    str(characters_spec[0].get("role") or "survivor"),
                                    eff_action if eff_action in _LOCO_ACTIONS else "walk",
                                    pz_anim_catalog,
                                    scene_index=idx,
                                )
                                if (pz_anim_catalog and characters_spec)
                                else None
                            )
                            resolved_beats.append(
                                {
                                    "at": 0.0,
                                    "start_frame": 1,
                                    "action": eff_action if eff_action in _LOCO_ACTIONS else "walk",
                                    "facing": eff_facing_mode,
                                    "facing_deg": last_deg,
                                    "hazard": str(scene_effects.get("hazard_state") or "none"),
                                    "hand_item": scene_hand_item,
                                    "hand_item_gear": _resolve_director_hand_item_gear(scene_hand_item, {}).get("hand_item"),
                                    "native_anim_path": str((b_loco_anim or {}).get("path") or ""),
                                    "one_shot": False,
                                    "lock_standing_height": True,
                                    "cell_offset": [0, 0],
                                }
                            )
                        idle_anim_info = (
                            _pick_pz_anim_from_director_action(
                                str(characters_spec[0].get("role") or "survivor"),
                                "idle_alert",
                                pz_anim_catalog,
                                scene_index=idx,
                            )
                            if (pz_anim_catalog and characters_spec)
                            else None
                        )
                        resolved_beats.append(
                            {
                                "at": round((path_end_frame - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                "start_frame": int(path_end_frame),
                                "action": "idle_alert",
                                "facing": "camera_3_4",
                                "facing_deg": last_deg,
                                "hazard": resolved_beats[-1]["hazard"],
                                "hand_item": resolved_beats[-1]["hand_item"],
                                "hand_item_gear": resolved_beats[-1]["hand_item_gear"],
                                "native_anim_path": str((idle_anim_info or {}).get("path") or ""),
                                "one_shot": False,
                                "lock_standing_height": True,
                                "cell_offset": [0, 0],
                            }
                        )
                        hazard_timeline.append({"start_frame": int(path_end_frame), "hazard": resolved_beats[-1]["hazard"]})

                    if scene_zombie_behavior == "surround_attack" and characters_spec:
                        hr_start = max(12, min(eff_loop_frames - 16, (path_end_frame if path_end_frame > 0 else eff_loop_frames - 28)))
                        hr_anim = (
                            _pick_pz_anim_from_director_action(
                                str(characters_spec[0].get("role") or "survivor"),
                                "hit_react",
                                pz_anim_catalog,
                                scene_index=idx,
                            )
                            if pz_anim_catalog
                            else None
                        )
                        dt_anim = (
                            _pick_pz_anim_from_director_action(
                                str(characters_spec[0].get("role") or "survivor"),
                                "death",
                                pz_anim_catalog,
                                scene_index=idx,
                            )
                            if pz_anim_catalog
                            else None
                        )
                        last_deg_sa = float(scene_path_waypoints[-1]["facing_deg"]) if scene_path_waypoints else surv_facing_deg
                        resolved_beats = [b for b in resolved_beats if int(b["start_frame"]) < hr_start]
                        if hr_anim and hr_anim.get("path"):
                            resolved_beats.append(
                                {
                                    "at": round((hr_start - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                    "start_frame": int(hr_start),
                                    "action": "hit_react",
                                    "facing": "camera_3_4",
                                    "facing_deg": last_deg_sa,
                                    "hazard": resolved_beats[-1]["hazard"] if resolved_beats else "none",
                                    "hand_item": resolved_beats[-1]["hand_item"] if resolved_beats else scene_hand_item,
                                    "hand_item_gear": resolved_beats[-1]["hand_item_gear"] if resolved_beats else None,
                                    "native_anim_path": str(hr_anim["path"]),
                                    "one_shot": True,
                                    "lock_standing_height": True,
                                    "cell_offset": [0, 0],
                                }
                            )
                        dt_start = min(eff_loop_frames - 6, hr_start + 18)
                        if dt_anim and dt_anim.get("path") and dt_start > hr_start + 6:
                            resolved_beats.append(
                                {
                                    "at": round((dt_start - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                    "start_frame": int(dt_start),
                                    "action": "death",
                                    "facing": "camera_3_4",
                                    "facing_deg": last_deg_sa,
                                    "hazard": resolved_beats[-1]["hazard"] if resolved_beats else "none",
                                    "hand_item": "none",
                                    "hand_item_gear": None,
                                    "native_anim_path": str(dt_anim["path"]),
                                    "one_shot": True,
                                    "lock_standing_height": False,
                                    "cell_offset": [0, 0],
                                }
                            )

                    if eff_action in _SURFACE_INTERACT_ACTIONS and resolved_beats:
                        # Garante que a ação principal de manipulação em bancada ocupe >= 60% da duração
                        act_sf = 1 if len(approach_path) < 2 else min(max(1, path_end_frame), max(1, int(0.36 * eff_loop_frames)))
                        act_beat = next((b for b in resolved_beats if str(b.get("action") or "") == eff_action), None)
                        if act_beat is None:
                            act_anim_i = (
                                _pick_pz_anim_from_director_action(
                                    str(characters_spec[0].get("role") or "survivor"),
                                    eff_action,
                                    pz_anim_catalog,
                                    scene_index=idx,
                                )
                                if (pz_anim_catalog and characters_spec)
                                else None
                            )
                            act_beat = {
                                "at": round((act_sf - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                "start_frame": int(act_sf),
                                "action": eff_action,
                                "facing": "focal_object",
                                "facing_deg": surv_facing_deg,
                                "hazard": str(scene_effects.get("hazard_state") or "none"),
                                "hand_item": scene_hand_item,
                                "hand_item_gear": _resolve_director_hand_item_gear(scene_hand_item, {}).get("hand_item"),
                                "native_anim_path": str((act_anim_i or {}).get("path") or ""),
                                "one_shot": False,
                                "lock_standing_height": True,
                                "cell_offset": [0, 0],
                            }
                        else:
                            act_beat["start_frame"] = int(act_sf)
                            act_beat["at"] = round((act_sf - 1) / float(max(1, eff_loop_frames - 1)), 3)
                            act_beat["one_shot"] = False
                            act_beat["facing_deg"] = surv_facing_deg
                        min_end_sf = min(eff_loop_frames - 4, max(act_sf + int(eff_loop_frames * 0.60), int(eff_loop_frames * 0.72)))
                        new_rbeats: List[Dict[str, Any]] = []
                        if act_sf > 1 and len(approach_path) >= 2:
                            walk_i = _pick_pz_anim_from_director_action(str(characters_spec[0].get("role") or "survivor"), "walk", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                            new_rbeats.append(
                                {
                                    "at": 0.0,
                                    "start_frame": 1,
                                    "action": "walk",
                                    "facing": "focal_object",
                                    "facing_deg": surv_facing_deg,
                                    "hazard": act_beat["hazard"],
                                    "hand_item": scene_hand_item,
                                    "hand_item_gear": act_beat["hand_item_gear"],
                                    "native_anim_path": str((walk_i or {}).get("path") or ""),
                                    "one_shot": False,
                                    "lock_standing_height": True,
                                    "cell_offset": [0, 0],
                                }
                            )
                        new_rbeats.append(act_beat)
                        trailing = [b for b in resolved_beats if b is not act_beat and str(b.get("action") or "") not in _LOCO_ACTIONS and str(b.get("action") or "") != eff_action]
                        if trailing and min_end_sf < eff_loop_frames - 6:
                            tb = dict(trailing[-1])
                            tb["start_frame"] = int(min_end_sf)
                            tb["at"] = round((min_end_sf - 1) / float(max(1, eff_loop_frames - 1)), 3)
                            new_rbeats.append(tb)
                        resolved_beats = new_rbeats

                        if eff_action == "pour_water":
                            scene_effects["pour_water_fx"] = {
                                "start_frame": int(act_sf),
                                "end_frame": int(min(eff_loop_frames, min_end_sf)),
                                "actor_cell": list(char_cell),
                                "target_cell": list(scene_plan.get("focal_object_cell") or [scene_effects.get("focal_gx", 1), scene_effects.get("focal_gy", 0)]),
                            }

                if characters_spec and resolved_beats:
                    characters_spec[0]["beats"] = resolved_beats
                if characters_spec and len(scene_path_waypoints) >= 2:
                    characters_spec[0]["path_waypoints"] = scene_path_waypoints
                    characters_spec[0]["cell"] = [scene_path_waypoints[0]["gx"], scene_path_waypoints[0]["gy"]]
                    characters_spec[0]["facing_deg"] = scene_path_waypoints[0]["facing_deg"]

                # Configura movimento real, convergência/ataque ou idle para cada zumbi (zero esteira!)
                prot_end_xy = (
                    (float(scene_path_waypoints[-1]["gx"]), float(scene_path_waypoints[-1]["gy"]))
                    if scene_path_waypoints
                    else (float(char_cell[0]), float(char_cell[1]))
                )
                z_chars_list = [c for c in characters_spec if c.get("role") == "zombie"]
                z_attackers: set = set()
                if scene_zombie_behavior == "surround_attack" and z_chars_list:
                    z_dists = []
                    for zi_k, z_c in enumerate(z_chars_list):
                        zp_k = list(z_c.get("_planned_path") or [])
                        z_end_pt = zp_k[-1] if zp_k else z_c.get("cell") or [0, 0]
                        dx = float(z_end_pt[0]) - prot_end_xy[0]
                        dy = float(z_end_pt[1]) - prot_end_xy[1]
                        z_dists.append((dx * dx + dy * dy, id(z_c)))
                    z_dists.sort(key=lambda t: t[0])
                    z_attackers = {t[1] for t in z_dists[:2]}
                z_order = {id(c): k for k, c in enumerate(z_chars_list)}
                for z_ch in characters_spec:
                    if z_ch.get("role") != "zombie":
                        continue
                    zp = list(z_ch.pop("_planned_path", []) or [])
                    z_pwps = list(z_ch.pop("_pursuit_waypoints", []) or [])
                    if len(z_pwps) >= 2:
                        # Preserva relógio exato da simulação (sem rescaling que tiraria zumbi e protagonista de fase!)
                        scaled_wps: List[Dict[str, Any]] = []
                        for zw in z_pwps:
                            sf_new = max(1, min(eff_loop_frames, int(zw.get("frame") or 1)))
                            entry_w = {
                                "frame": sf_new,
                                "gx": float(zw["gx"]),
                                "gy": float(zw["gy"]),
                                "facing_deg": float(zw.get("facing_deg") or z_ch.get("facing_deg") or -125.0),
                            }
                            if scaled_wps and scaled_wps[-1]["frame"] == sf_new:
                                scaled_wps[-1] = entry_w
                            else:
                                scaled_wps.append(entry_w)
                        if scaled_wps and scaled_wps[-1]["frame"] < eff_loop_frames:
                            scaled_wps.append({**scaled_wps[-1], "frame": eff_loop_frames})
                        z_ch["path_waypoints"] = scaled_wps
                        z_ch["cell"] = [scaled_wps[0]["gx"], scaled_wps[0]["gy"]]
                        z_ch["facing_deg"] = scaled_wps[0]["facing_deg"]
                        z_walk_anim = _pick_pz_anim_from_director_action("zombie", "zombie_walk", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                        z_hold_anim = _pick_pz_anim_from_director_action("zombie", "zombie_idle", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                        z_beats = _zombie_motion_beats(
                            scaled_wps,
                            walk_path=str((z_walk_anim or {}).get("path") or z_ch.get("native_anim_path") or ""),
                            idle_path=str((z_hold_anim or {}).get("path") or ""),
                            total_frames=eff_loop_frames,
                        )
                        if scene_zombie_behavior == "surround_attack" and id(z_ch) in z_attackers:
                            z_atk_start = max(12, eff_loop_frames - 28)
                            z_beats = [zb for zb in z_beats if int(zb["start_frame"]) < z_atk_start]
                            z_atk_pref = "zombie_bite"
                            z_atk_anim = _pick_pz_anim_from_director_action("zombie", z_atk_pref, pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                            if z_atk_anim and z_atk_anim.get("path"):
                                z_beats.append(
                                    {
                                        "at": round((z_atk_start - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                        "start_frame": int(z_atk_start),
                                        "action": z_atk_pref,
                                        "facing_deg": scaled_wps[-1]["facing_deg"],
                                        "native_anim_path": str(z_atk_anim["path"]),
                                        "one_shot": True,
                                        "lock_standing_height": True,
                                        "cell_offset": [0, 0],
                                    }
                                )
                        z_ch["beats"] = z_beats
                    elif len(zp) >= 2:
                        z_wps, z_end = build_path_waypoints(
                            zp,
                            fps=eff_fps,
                            tiles_per_sec=zombie_speed_for_index(z_order[id(z_ch)]),
                            start_frame=1,
                            end_frame_cap=max(24, eff_loop_frames - 4),
                            fallback_facing=float(z_ch.get("facing_deg") or -125.0),
                            truncate_at_cap=True,
                        )
                        z_ch["path_waypoints"] = z_wps
                        z_ch["cell"] = [z_wps[0]["gx"], z_wps[0]["gy"]]
                        z_ch["facing_deg"] = z_wps[0]["facing_deg"]
                        z_walk_anim = _pick_pz_anim_from_director_action("zombie", "zombie_walk", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                        z_idle_anim = _pick_pz_anim_from_director_action("zombie", "zombie_idle", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                        z_beats = [
                            {
                                "at": 0.0,
                                "start_frame": 1,
                                "action": "zombie_walk",
                                "facing_deg": z_wps[0]["facing_deg"],
                                "native_anim_path": str((z_walk_anim or {}).get("path") or z_ch.get("native_anim_path") or ""),
                                "one_shot": False,
                                "lock_standing_height": True,
                                "cell_offset": [0, 0],
                            }
                        ]
                        if id(z_ch) in z_attackers:
                            z_atk_start = max(12, min(eff_loop_frames - 16, z_end - 8))
                            z_atk_pref = "zombie_bite" if z_atk_start >= eff_loop_frames - 30 else "zombie_attack"
                            z_atk_anim = _pick_pz_anim_from_director_action("zombie", z_atk_pref, pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                            if z_atk_anim and z_atk_anim.get("path"):
                                z_beats.append(
                                    {
                                        "at": round((z_atk_start - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                        "start_frame": int(z_atk_start),
                                        "action": z_atk_pref,
                                        "facing_deg": z_wps[-1]["facing_deg"],
                                        "native_anim_path": str(z_atk_anim["path"]),
                                        "one_shot": True,
                                        "lock_standing_height": True,
                                        "cell_offset": [0, 0],
                                    }
                                )
                        elif scene_zombie_behavior not in ("converge", "surround_attack") and z_end < eff_loop_frames - 4 and z_idle_anim:
                            z_beats.append(
                                {
                                    "at": round((z_end - 1) / float(max(1, eff_loop_frames - 1)), 3),
                                    "start_frame": int(z_end),
                                    "action": "zombie_idle",
                                    "facing_deg": z_wps[-1]["facing_deg"],
                                    "native_anim_path": str(z_idle_anim.get("path") or ""),
                                    "one_shot": False,
                                    "lock_standing_height": True,
                                    "cell_offset": [0, 0],
                                }
                            )
                        z_ch["beats"] = z_beats
                    else:
                        z_idle_anim = _pick_pz_anim_from_director_action("zombie", "zombie_idle", pz_anim_catalog, scene_index=idx) if pz_anim_catalog else None
                        if z_idle_anim and z_idle_anim.get("path"):
                            z_ch["native_anim_path"] = str(z_idle_anim["path"])
                            z_ch["native_anim_category"] = "zombie_idle"
                        z_ch["path_waypoints"] = []

                _fire_hazards = {"fire_small", "fire_spreading", "fire_large", "burning"}
                if any(h["hazard"] != "none" for h in hazard_timeline):
                    scene_effects["hazard_timeline"] = hazard_timeline
                    if any(str(h["hazard"]).lower() in _fire_hazards for h in hazard_timeline):
                        scene_effects["fire"] = True
                        scene_effects["fire_sprite_paths"] = _get_pz_fire_sprites()
                        if str(scene_effects.get("fire_anchor_type") or "none") == "none":
                            scene_effects["fire_anchor_type"] = "countertop"
            else:
                for z_ch in characters_spec:
                    z_ch.pop("_planned_path", None)
                    z_ch.pop("_pursuit_waypoints", None)
                render_mode = "loop" if (has_char or has_fire) else "still"
                eff_loop_frames = 36 if render_mode == "loop" else 1
        else:
            scene_plan = {}
            scene_no_loop = False
            scene_is_interior = True
            scene_power_out = False
            scene_camera_follow = False
            scene_zombie_behavior = "ambient"
            custom_scene_props = []
            survivor_anim_path = pick_mixamo_animation("survivor", scene, mixamo_anims, scene_index=idx) or ""
            zombie_anim_path = pick_mixamo_animation("zombie", scene, mixamo_anims, scene_index=idx) or ""

        scene_fx_list: List[Dict[str, Any]] = []
        if use_diorama:
            clip_frames = eff_loop_frames if render_mode in ("loop", "process") else 2
            lead_spec = characters_spec[0] if characters_spec else {}
            lead_cell = lead_spec.get("cell") or char_cell
            declared_fx = scene.get("scene_fx") or ((scene.get("director") or {}).get("scene_fx") if isinstance(scene.get("director"), dict) else None)
            scene_fx_list = normalize_scene_fx(
                [*(declared_fx if isinstance(declared_fx, (list, tuple)) else ([declared_fx] if declared_fx else [])),
                 *fx_from_beats(lead_spec.get("beats"), lead_cell, clip_frames)],
                clip_frames,
                default_cell=lead_cell,
            )
            for fx_item in scene_fx_list:
                if fx_item["type"] == "fire":
                    fx_item["params"] = {"anchor_type": "floor", "sprite_paths": _get_pz_fire_sprites(), **(fx_item.get("params") or {})}

        out_artifact = os.path.join(
            clips_dir,
            f"scene_{idx + 1:02d}.jpg" if (use_diorama and render_mode == "still") else f"scene_{idx + 1:02d}.mp4",
        )
        out_mp4 = out_artifact if out_artifact.endswith(".mp4") else ""
        out_image = out_artifact if out_artifact.endswith(".jpg") else ""

        environment_val = str((scene_plan.get("theme") if use_diorama else None) or scene.get("environment") or "auto").strip().lower()
        scene_mood_val = str(scene.get("scene_mood") or "calm").strip().lower()
        spec = {
            "scene_mode": eff_mode,
            "cutscene_style": is_cutscene,
            "render_mode": render_mode,
            "environment": environment_val,
            "room_id": str(scene_plan.get("room_id") or environment_val) if use_diorama else "",
            "lighting": str(scene_plan.get("lighting") or "") if use_diorama else "",
            "time_of_day": str(scene_plan.get("time_of_day") or "") if use_diorama else "",
            "camera_framing": str(scene_plan.get("camera_framing") or "") if use_diorama else "",
            "hand_item": str(scene_plan.get("hand_item") or "none") if use_diorama else "none",
            "hazard_state": str(scene_effects.get("hazard_state") or "none") if use_diorama else "none",
            "scene_mood": scene_mood_val,
            "width": int(width),
            "height": int(height),
            "fps": eff_fps,
            "duration_frames": eff_loop_frames if render_mode in ("loop", "process") else 2,
            "loop_frames": eff_loop_frames,
            "no_loop": bool(scene_no_loop),
            "custom_scene_props": custom_scene_props,
            "output_mp4": out_mp4 or os.path.join(clips_dir, f"scene_{idx + 1:02d}.mp4"),
            "output_image": out_image,
            "clean_cover_jpg": cover_jpg,
            "scene": scene,
            "preset": visual_preset or {},
            "model_paths": model_paths if eff_mode == "realistic" else {},
            "survivor_anim_path": survivor_anim_path,
            "zombie_anim_path": zombie_anim_path,
            "character_model_path": char_model_path,
            "character_anim_path": char_anim_path,
            "character_cell": char_cell,
            "characters": characters_spec,
            "effects": scene_effects,
            "scene_fx": scene_fx_list,
            "render_scale_720p": render_mode in ("loop", "process"),
            "strip_root_motion": True,
            "diorama_tiles": diorama_tiles if use_diorama else {},
            "diorama_placements": scene_plan.get("placements") or [] if use_diorama else [],
            "camera_focus_cell": scene_plan.get("camera_focus_cell") if use_diorama else None,
            "camera_zoom_mult": float(scene_plan.get("camera_zoom_mult") or 1.0) if use_diorama else 1.0,
            "region_id": str(scene_plan.get("region_id") or "") if use_diorama else "",
            "world_map_hash": str(scene_plan.get("world_map_hash") or "") if use_diorama else "",
            "render_window": scene_plan.get("render_window") if use_diorama else None,
            "character_target_height": scene_plan.get("character_target_height") if use_diorama else None,
            "door_height_px": scene_plan.get("door_height_px") if use_diorama else None,
            "hazard_world_cell": scene_plan.get("hazard_world_cell") if use_diorama else None,
            "window_state_swap": scene_plan.get("window_state_swap") if use_diorama else None,
            "focal_object_cell": scene_plan.get("focal_object_cell") if use_diorama else None,
            "is_interior": bool(scene_is_interior) if use_diorama else True,
            "power_out": bool(scene_power_out) if use_diorama else False,
            "camera_follow_enabled": bool(scene_camera_follow) if use_diorama else False,
            "zombie_behavior": scene_zombie_behavior if use_diorama else "ambient",
            "scene_audio_sec": round(dur_frames / float(max(1, fps)), 3),
            **cinematic_assets,
        }
        scene_hash_extras = dict(hash_extras)
        scene_hash_extras["environment"] = environment_val
        scene_hash_extras["scene_mood"] = scene_mood_val
        scene_hash_extras["render_mode"] = render_mode
        scene_hash_extras["loop_frames"] = eff_loop_frames
        scene_hash_extras["no_loop"] = bool(scene_no_loop)
        scene_hash_extras["is_interior"] = bool(scene_is_interior)
        scene_hash_extras["power_out"] = bool(scene_power_out)
        scene_hash_extras["camera_follow_enabled"] = bool(scene_camera_follow)
        scene_hash_extras["zombie_behavior"] = scene_zombie_behavior
        if scene_fx_list:
            scene_hash_extras["scene_fx"] = scene_fx_list
        if use_diorama and scene_plan.get("zombie_pursuit_waypoints"):
            scene_hash_extras["zombie_pursuit_sig"] = scene_plan.get("zombie_pursuit_waypoints")
        if use_diorama and characters_spec and characters_spec[0].get("beats"):
            scene_hash_extras["beats_sig"] = characters_spec[0]["beats"]
            scene_hash_extras["path_sig"] = characters_spec[0].get("path_waypoints")
        if custom_scene_props:
            scene_hash_extras["custom_scene_props"] = [
                (cp.get("name"), _file_sig(str(cp.get("glb_path") or ""))) for cp in custom_scene_props
            ]
        if eff_mode == "realistic":
            scene_hash_extras["survivor_anim_path"] = survivor_anim_path
            scene_hash_extras["zombie_anim_path"] = zombie_anim_path
            scene_hash_extras["strip_root_motion"] = True
        if use_diorama and scene_plan:
            scene_hash_extras["diorama_theme"] = scene_plan.get("theme") or ""
            scene_hash_extras["diorama_room_id"] = scene_plan.get("room_id") or ""
            scene_hash_extras["region_id"] = scene_plan.get("region_id") or ""
            scene_hash_extras["render_window"] = scene_plan.get("render_window")
            scene_hash_extras["character_target_height"] = scene_plan.get("character_target_height")
            scene_hash_extras["lighting"] = scene_plan.get("lighting") or ""
            scene_hash_extras["time_of_day"] = scene_plan.get("time_of_day") or ""
            scene_hash_extras["camera_framing"] = scene_plan.get("camera_framing") or ""
            scene_hash_extras["hand_item"] = scene_plan.get("hand_item") or "none"
            scene_hash_extras["diorama_layout_hash"] = scene_plan.get("layout_hash") or ""
            scene_hash_extras["effects"] = scene_effects
            scene_hash_extras["character_model_path"] = char_model_path
            scene_hash_extras["character_anim_path"] = char_anim_path
            scene_hash_extras["cutscene_style"] = is_cutscene
            if is_cutscene:
                scene_hash_extras["protagonist_character_id"] = custom_protagonist_id
                scene_hash_extras["protagonist_profile_hash"] = (
                    str(custom_protagonist_spec.get("profile_hash") or "") if custom_protagonist_spec else ""
                )
                scene_hash_extras["characters_sig"] = [
                    {
                        "role": c["role"],
                        "gender": c.get("gender") or "male",
                        "character_id": c.get("character_id") or "",
                        "profile_hash": c.get("profile_hash") or "",
                        "rig_backend": c.get("rig_backend") or "mixamo",
                        "native_anim": _file_sig(c.get("native_anim_path") or ""),
                        "skinned_clothes": [
                            _file_sig(cl.get("model_path") or "")
                            for cl in (c.get("skinned_clothes") or [])
                            if isinstance(cl, dict)
                        ],
                        "gear": {
                            slot: (
                                _file_sig(str(entry.get("model_path") or "")),
                                _file_sig(str(entry.get("texture_path") or "")),
                                entry.get("tint_color"),
                            )
                            for slot, entry in sorted((c.get("gear") or {}).items())
                            if isinstance(entry, dict)
                        },
                        "model": _file_sig(c["model_path"]),
                        "anim": _file_sig(c["anim_path"]),
                        "cell": c["cell"],
                        "skin": _file_sig(c["skin_png_path"]),
                        "native": c["is_pz_native_mesh"],
                    }
                    for c in characters_spec
                ]
            scene_hash_extras["diorama_placements"] = [
                (
                    p.get("name"), p.get("sprite"), p.get("gx"), p.get("gy"), p.get("depth_bias"),
                    p.get("wall_cut"), p.get("hidden"),
                )
                for p in (scene_plan.get("placements") or [])
            ]
        scene_hash = compute_blender_scene_hash(
            scene_spec={**scene, "duration_frames": eff_loop_frames},
            preset=visual_preset,
            model_paths=model_paths if eff_mode == "realistic" else {},
            hdri_path=hdri_path,
            width=int(width),
            height=int(height),
            fps=eff_fps,
            script_version=script_version,
            extra_assets=scene_hash_extras,
            scene_mode=eff_mode,
        )

        # Verifica cache granular da cena (ignorado quando force_blender=True)
        cache_hit = False
        cached_qa: Any = None
        if not force_blender and os.path.isfile(out_artifact) and os.path.getsize(out_artifact) > 0 and os.path.isfile(meta_path):
            cover_ok = (not cover_jpg) or (os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0)
            if cover_ok:
                try:
                    with open(meta_path, "r", encoding="utf-8") as handle:
                        existing_meta = json.load(handle)
                    if isinstance(existing_meta, dict) and existing_meta.get("hash") == scene_hash:
                        cache_hit = True
                        cached_qa = existing_meta.get("auto_qa")
                except (OSError, ValueError):
                    cache_hit = False

        if cache_hit:
            cached_count += 1
            registrar_log(f"[VideoFactory] Blender cache HIT cena {idx + 1}/{len(scenes)} ({scene_id}, mode={eff_mode}/{render_mode}).")
            if progress_callback:
                progress_callback(idx, len(scenes), f"Blender EEVEE ({eff_mode}): cache reutilizado na cena {idx + 1}/{len(scenes)}.")
            meta_info = {
                "hash": scene_hash,
                "scene_mode": eff_mode,
                "render_mode": render_mode,
                "scene_id": scene_id,
                "scene_index": idx,
                "clip_path": out_artifact,
                "cover_path": cover_jpg,
                "script_version": script_version,
                "zombie_behavior": scene_zombie_behavior if use_diorama else "ambient",
                "scene_audio_sec": round(dur_frames / float(max(1, fps)), 3),
                "cached": True,
                "updated_at": _utc_now_iso(),
            }
            if isinstance(cached_qa, dict):
                meta_info["auto_qa"] = cached_qa
            _update_blender_scene_checkpoint(job_dir, idx, meta_info)
            scenes_meta.append(meta_info)
            loop_30 = _read_loop_frames_30fps(out_artifact, eff_loop_frames, eff_fps)
            _register_scene_clip(idx, scene_id, out_artifact, loop_30, no_loop=_read_no_loop_meta(out_artifact, scene_no_loop))
            if cover_jpg and os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0:
                clean_cover_path = cover_jpg
            continue

        collected_plans.append(scene_plan if use_diorama else {})
        collected_specs.append(spec)
        if use_diorama and scene_plan.get("region_id"):
            try:
                from core.video_factory.scene_gates import validate_pre_render_scenes

                sc_gate = validate_pre_render_scenes([scene_plan], [scene], [spec])
                if not sc_gate.get("passed"):
                    for b_err in sc_gate.get("blocking_errors") or ():
                        registrar_log(f"[VideoFactory] Gate Pré-Render BLOQUEIO: {b_err}")
                        blender_warnings.append(f"Gate pré-render: {b_err}")
            except Exception:
                pass

        spec_path = os.path.join(clips_dir, f"spec_{idx + 1:02d}.json")
        _write_json_atomic(spec_path, spec)

        eff_scene_timeout = (
            max(eff_timeout, min(720, 90 + int(eff_loop_frames * 4.0)))
            if (render_mode == "process" and timeout_per_scene is None)
            else eff_timeout
        )
        if is_cutscene:
            label = f"PZ Cutscene · {render_mode}"
        elif use_diorama:
            label = f"Diorama 2.5D PZ · {render_mode}"
        else:
            label = "3D Realista"
        pending.append(
            {
                "idx": idx,
                "scene_id": scene_id,
                "spec_path": spec_path,
                "timeout_sec": eff_scene_timeout,
                "label": label,
                "render_mode": render_mode,
                "out_artifact": out_artifact,
                "cover_jpg": cover_jpg,
                "meta_path": meta_path,
                "hash": scene_hash,
                "zombie_behavior": scene_zombie_behavior if use_diorama else "ambient",
                "scene_audio_sec": round(dur_frames / float(max(1, fps)), 3),
                "loop_frames": eff_loop_frames,
                "fps": eff_fps,
                "no_loop": scene_no_loop,
            }
        )

    # Lote: todas as cenas pendentes em uma única instância do Blender (cenas que falharem vão ao --spec)
    batch_rows: Dict[str, Dict[str, Any]] = {}
    if use_diorama and len(pending) >= 2:
        def _announce(pos: int) -> None:
            if progress_callback and pos < len(pending):
                pj = pending[pos]
                progress_callback(
                    pj["idx"], len(scenes),
                    f"Blender EEVEE ({pj['label']}): renderizando cena {pj['idx'] + 1}/{len(scenes)} em lote...",
                )

        # Artefatos antigos não podem se passar por resultado novo se o lote cair no meio
        for pj in pending:
            if os.path.isfile(pj["out_artifact"]):
                os.remove(pj["out_artifact"])
        _announce(0)
        try:
            batch_rows = run_blender_batch(
                blender_exe, active_script, clips_dir, pending, on_scene_done=lambda done, _ok: _announce(done)
            )
        except OSError as batch_exc:
            registrar_log(f"[VideoFactory] Lote do Blender indisponível ({batch_exc}); renderizando cena por cena.")

    qa_active = auto_qa_enabled()
    idle_anim = resolve_best_animation("idle") if qa_active and use_diorama and pending else None
    idle_anim_path = str((idle_anim or {}).get("path") or "")

    for pj in pending:
        idx, scene_id, out_artifact, cover_jpg = pj["idx"], pj["scene_id"], pj["out_artifact"], pj["cover_jpg"]
        row = batch_rows.get(os.path.abspath(pj["spec_path"])) or {}
        in_batch = bool(row.get("ok")) and os.path.isfile(out_artifact) and os.path.getsize(out_artifact) > 0
        _sc_dt = float(row.get("render_time_sec") or 0.0)
        if not in_batch:
            if row.get("error"):
                registrar_log(f"[VideoFactory] Cena {idx + 1} falhou no lote ({row['error']}); tentando isolada.")
            if progress_callback:
                progress_callback(idx, len(scenes), f"Blender EEVEE ({pj['label']}): renderizando cena {idx + 1}/{len(scenes)}...")
            _sc_t0 = time.monotonic()
            try:
                res = run_blender_spec(blender_exe, active_script, pj["spec_path"], pj["timeout_sec"])
                if res.returncode != 0 or not os.path.isfile(out_artifact) or os.path.getsize(out_artifact) <= 0:
                    detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
                    raise RuntimeError(f"Blender falhou ao renderizar cena {idx + 1} ({eff_mode}): {detail}")
            except (subprocess.TimeoutExpired, RuntimeError, OSError) as sc_exc:
                warn_msg = f"Cena {idx + 1} ({scene_id}) falhou no Blender ({eff_mode}/{pj['render_mode']}): {sc_exc}"
                registrar_log(f"[VideoFactory] AVISO: {warn_msg}")
                blender_warnings.append(warn_msg)
                failed_scenes.append(idx)
                continue
            _sc_dt = round(time.monotonic() - _sc_t0, 2)

        # Auto-QA: confere todos os quadros e refaz somente esta cena, no máximo uma vez
        qa_row: Dict[str, Any] = {}
        if qa_active and out_artifact.lower().endswith(".mp4"):
            def _rerender(fixed_spec_path: str, _pj: Dict[str, Any] = pj) -> bool:
                if progress_callback:
                    progress_callback(_pj["idx"], len(scenes), f"Auto-QA: corrigindo e refazendo a cena {_pj['idx'] + 1}/{len(scenes)}...")
                os.remove(_pj["out_artifact"])
                redo = run_blender_spec(blender_exe, active_script, fixed_spec_path, _pj["timeout_sec"])
                return redo.returncode == 0 and os.path.isfile(_pj["out_artifact"]) and os.path.getsize(_pj["out_artifact"]) > 0

            _qa_t0 = time.monotonic()
            qa_row = {"scene_id": scene_id, "scene_index": idx, **audit_and_fix_scene(out_artifact, pj["spec_path"], _rerender, idle_anim_path)}
            if qa_row["retries"]:
                _sc_dt = round(_sc_dt + time.monotonic() - _qa_t0, 2)
            if qa_row["issues"]:
                found = ", ".join(i["label"] for i in qa_row["issues"])
                registrar_log(f"[VideoFactory] Auto-QA cena {idx + 1}: {found} -> {qa_row['status']}.")

        rendered_count += 1
        meta_info = {
            "hash": pj["hash"],
            "scene_mode": eff_mode,
            "render_mode": pj["render_mode"],
            "scene_id": scene_id,
            "scene_index": idx,
            "clip_path": out_artifact,
            "cover_path": cover_jpg,
            "script_version": script_version,
            "zombie_behavior": pj["zombie_behavior"],
            "render_time_sec": _sc_dt,
            "rendered_in_batch": in_batch,
            "scene_audio_sec": pj["scene_audio_sec"],
            "cached": False,
            "updated_at": _utc_now_iso(),
        }
        if qa_row:
            meta_info["auto_qa"] = qa_row
        _write_json_atomic(pj["meta_path"], meta_info)
        _update_blender_scene_checkpoint(job_dir, idx, meta_info)
        scenes_meta.append(meta_info)

        loop_30 = _read_loop_frames_30fps(out_artifact, pj["loop_frames"], pj["fps"])
        _register_scene_clip(idx, scene_id, out_artifact, loop_30, no_loop=_read_no_loop_meta(out_artifact, pj["no_loop"]))
        if cover_jpg and os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0:
            clean_cover_path = cover_jpg

    scenes_meta.sort(key=lambda m: int(m.get("scene_index") or 0))

    if not scene_video_map and scenes:
        raise RuntimeError(
            f"Nenhuma cena foi renderizada no Blender ({eff_mode}). "
            + (blender_warnings[0] if blender_warnings else "Sem detalhes.")
        )

    physics_validation_report: Dict[str, Any] = {}
    if use_diorama:
        try:
            from core.video_factory.scene_gates import (
                build_physics_validation_report,
                validate_post_render_anchors,
                validate_pre_render_scenes,
            )

            pre_gate_report = validate_pre_render_scenes(collected_plans, scenes, collected_specs)
            post_gate_report = validate_post_render_anchors(scenes_meta)
            physics_validation_report = build_physics_validation_report(pre_gate_report, post_gate_report)
        except Exception:
            physics_validation_report = {}

    return {
        "engine_used": "blender_eevee",
        "scene_mode_used": eff_mode,
        "scene_video_map": scene_video_map,
        "scene_clip_frames_map": scene_clip_frames_map,
        "scene_no_loop_map": scene_no_loop_map,
        "clean_cover_path": clean_cover_path,
        "clips_count": len(scenes),
        "cached_scenes": cached_count,
        "rendered_scenes": rendered_count,
        "failed_scenes": failed_scenes,
        "blender_warnings": blender_warnings,
        "scenes_meta": scenes_meta,
        "physics_validation_report": physics_validation_report,
        "auto_qa_report": build_auto_qa_report([m["auto_qa"] for m in scenes_meta if m.get("auto_qa")]) if qa_active else {"enabled": False},
    }
