"""Motor 3D Híbrido (Blender Headless EEVEE Next + Biblioteca Global de Modelos 3D .glb/.fbx).

Gerencia:
- Detecção automática do Blender no Windows/Linux (`BLENDER_PATH`, `PATH`, `C:\\Program Files\\Blender Foundation`).
- Biblioteca global de modelos 3D (`media/video_factory/models_3d/<role>/`) usada tanto pelo Blender quanto pelo Three.js (`GLTFLoader`).
- Orquestração híbrida (`auto` | `blender_eevee` | `threejs_glb`) que renderiza cenas 3D cinematográficas no Blender quando disponível, com fallback transparente para Three.js + `.glb`.
"""

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from core.utils import registrar_log
from core.video_factory import storage as vf_storage
from core.video_factory.checkpoints import load_checkpoint, save_checkpoint
from core.video_factory.diorama_layout import build_diorama_plan
from core.video_factory.pz_pack_reader import prepare_diorama_tile_kit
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
_SCRIPT_VERSION_RE = re.compile(r'SCRIPT_VERSION\s*=\s*["\']([^"\']+)["\']')

VALID_3D_ROLES = ("survivor", "zombie", "vehicle", "building", "prop", "environment")
ALLOWED_3D_EXTENSIONS = {".glb", ".gltf", ".fbx", ".blend", ".obj"}
THREEJS_3D_EXTENSIONS = {".glb", ".gltf"}
VALID_RENDER_ENGINES = {"auto", "blender_eevee", "threejs_glb"}
VALID_SCENE_MODES = {"realistic", "diorama_pz"}


def normalize_scene_mode(scene_mode: Optional[str]) -> str:
    clean = str(scene_mode or "realistic").strip().lower()
    if clean in VALID_SCENE_MODES:
        return clean
    return "realistic"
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
    extras_sig = {k: _file_sig(str(v)) if isinstance(v, str) else v for k, v in sorted(extras.items())}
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
    """Retorna o primeiro modelo compatível por papel `{role: caminho_absoluto}`."""
    catalog = list_3d_models()
    chosen: Dict[str, str] = {}
    for role, items in catalog.items():
        for item in items:
            if for_threejs and not item.get("threejs_compatible"):
                continue
            chosen[role] = item["path"]
            break
    # Fallback: biblioteca externa (ex.: I:\modelos3d) para pap\u00e9is ainda sem modelo cadastrado.
    missing = [r for r in VALID_3D_ROLES if r not in chosen]
    if missing:
        extra = scan_extra_library()
        for role in missing:
            for hint in ROLE_EXTRA_HINTS.get(role, ()):
                match = next(
                    (a for a in extra if hint in a["name"].lower() and (a["threejs_compatible"] or not for_threejs)),
                    None,
                )
                if match:
                    chosen[role] = match["path"]
                    break
    return chosen


# --- Biblioteca externa (pasta do usu\u00e1rio, ex.: I:\modelos3d) -------------------------------
EXTRA_LIBRARY_DEFAULT = r"I:\modelos3d"
EXTRA_LIB_EXTENSIONS = {".glb", ".gltf", ".fbx", ".obj", ".blend"}
ROLE_EXTRA_HINTS: Dict[str, tuple] = {
    "survivor": ("survivor",),
    "zombie": ("zombie",),
    "vehicle": ("covered_car", "car"),
    "building": ("shelf", "cabinet"),
    "prop": ("barrel_01", "barrel", "cardboard"),
    "environment": ("dead_tree", "fir_tree"),
}


def get_extra_library_root() -> str:
    """Pasta externa de modelos (env `VF_MODELS_3D_DIR`; vazio desativa). Padr\u00e3o: I:\\modelos3d."""
    raw = os.environ.get("VF_MODELS_3D_DIR")
    root = EXTRA_LIBRARY_DEFAULT if raw is None else str(raw).strip().strip('"')
    return root if root and os.path.isdir(root) else ""


def scan_extra_library() -> List[Dict[str, Any]]:
    """Varre recursivamente a biblioteca externa. Um .gltf conta uma vez; .bin/texturas s\u00e3o ignorados."""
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
            rel = os.path.relpath(full, root)
            assets.append(
                {
                    "name": os.path.splitext(fname)[0],
                    "path": full,
                    "rel_path": rel.replace("\\", "/"),
                    "group": rel.replace("\\", "/").split("/")[0],
                    "ext": ext,
                    "size_bytes": os.path.getsize(full),
                    "threejs_compatible": ext in THREEJS_3D_EXTENSIONS,
                }
            )
    return assets


def list_extra_assets_grouped() -> Dict[str, Any]:
    assets = scan_extra_library()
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
    return {"root": root, "models": assets, "hdris": sorted(hdris), "textures": textures}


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
        clean_items.append(item_entry)
    if not clean_items:
        raise ValueError("Nenhum modelo informado para renderizar sprites.")
    os.makedirs(out_dir, exist_ok=True)
    spec = {
        "out_dir": out_dir,
        "items": clean_items,
        "directions": resolved_dirs,
        "action": str(action or ""),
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
) -> Dict[str, Any]:
    """Renderiza clipes cena por cena no Blender Headless (EEVEE) com suporte a `realistic` e `diorama_pz`."""
    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador para renderização headless.")

    eff_mode = normalize_scene_mode(scene_mode)
    diorama_tiles: Dict[str, Any] = {}
    if eff_mode == "diorama_pz":
        try:
            if not os.path.isfile(BLENDER_DIORAMA_SCRIPT_PATH):
                raise RuntimeError(f"Script Diorama não encontrado: {BLENDER_DIORAMA_SCRIPT_PATH}")
            diorama_tiles = prepare_diorama_tile_kit()
        except Exception as dio_exc:
            registrar_log(
                f"[VideoFactory] Modo 'diorama_pz' indisponível ({dio_exc}); usando fallback limpo para 'realistic'."
            )
            eff_mode = "realistic"
            diorama_tiles = {}

    active_script = BLENDER_DIORAMA_SCRIPT_PATH if eff_mode == "diorama_pz" else BLENDER_SCRIPT_PATH
    if not os.path.isfile(active_script):
        raise RuntimeError(f"Script Blender não encontrado: {active_script}")

    clips_dir = os.path.join(job_dir, "blender_clips")
    os.makedirs(clips_dir, exist_ok=True)
    model_paths = resolve_active_3d_models(for_threejs=False) if eff_mode == "realistic" else {}
    cinematic_assets = _resolve_cinematic_assets()
    hdri_path = str(cinematic_assets.get("hdri_path") or "")
    script_version = get_blender_script_version(active_script)
    eff_timeout = get_blender_timeout_sec(timeout_per_scene)
    hash_extras = dict(cinematic_assets)
    if eff_mode == "diorama_pz":
        hash_extras["diorama_tiles"] = {
            k: v for k, v in diorama_tiles.items() if k in {"floor_interior", "floor_street", "wall_w", "wall_n", "wall_corner", "furniture", "appliances", "vegetation", "street"}
        }

    scene_video_map: Dict[str, str] = {}
    scenes_meta: List[Dict[str, Any]] = []
    clean_cover_path = ""
    cover_scene_idx = len(scenes) // 2 if scenes else 0
    cached_count = 0
    rendered_count = 0

    for idx, scene in enumerate(scenes):
        scene_id = str(scene.get("id") or f"cena_{idx + 1}")
        dur_frames = max(15, int(scene.get("duration_frames") or 90))
        out_mp4 = os.path.join(clips_dir, f"scene_{idx + 1:02d}.mp4")
        cover_jpg = os.path.join(clips_dir, "clean_cover.jpg") if idx == cover_scene_idx else ""
        meta_path = os.path.join(clips_dir, f"scene_{idx + 1:02d}.meta.json")

        if eff_mode == "diorama_pz":
            try:
                scene_plan = build_diorama_plan(scene=scene)
            except Exception as dio_exc:
                registrar_log(
                    f"[VideoFactory] Plano espacial 'diorama_pz' falhou na cena {idx + 1} ({dio_exc}); usando kit base."
                )
                scene_plan = {"theme": "fallback", "placements": []}
        else:
            scene_plan = {}

        spec = {
            "scene_mode": eff_mode,
            "width": int(width),
            "height": int(height),
            "fps": int(fps),
            "duration_frames": dur_frames,
            "output_mp4": out_mp4,
            "clean_cover_jpg": cover_jpg,
            "scene": scene,
            "preset": visual_preset or {},
            "model_paths": model_paths,
            "diorama_tiles": diorama_tiles if eff_mode == "diorama_pz" else {},
            "diorama_placements": scene_plan.get("placements") or [] if eff_mode == "diorama_pz" else [],
            **cinematic_assets,
        }
        scene_hash_extras = dict(hash_extras)
        if eff_mode == "diorama_pz" and scene_plan:
            scene_hash_extras["diorama_theme"] = scene_plan.get("theme") or ""
            scene_hash_extras["diorama_placements"] = [
                (p.get("name"), p.get("sprite"), p.get("gx"), p.get("gy"), p.get("depth_bias"))
                for p in (scene_plan.get("placements") or [])
            ]
        scene_hash = compute_blender_scene_hash(
            scene_spec={**scene, "duration_frames": dur_frames},
            preset=visual_preset,
            model_paths=model_paths,
            hdri_path=hdri_path,
            width=int(width),
            height=int(height),
            fps=int(fps),
            script_version=script_version,
            extra_assets=scene_hash_extras,
            scene_mode=eff_mode,
        )

        # Verifica cache granular da cena
        cache_hit = False
        if os.path.isfile(out_mp4) and os.path.getsize(out_mp4) > 0 and os.path.isfile(meta_path):
            cover_ok = (not cover_jpg) or (os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0)
            if cover_ok:
                try:
                    with open(meta_path, "r", encoding="utf-8") as handle:
                        existing_meta = json.load(handle)
                    if isinstance(existing_meta, dict) and existing_meta.get("hash") == scene_hash:
                        cache_hit = True
                except (OSError, ValueError):
                    cache_hit = False

        if cache_hit:
            cached_count += 1
            registrar_log(f"[VideoFactory] Blender cache HIT cena {idx + 1}/{len(scenes)} ({scene_id}, mode={eff_mode}).")
            if progress_callback:
                progress_callback(idx, len(scenes), f"Blender EEVEE ({eff_mode}): cache reutilizado na cena {idx + 1}/{len(scenes)}.")
            meta_info = {
                "hash": scene_hash,
                "scene_mode": eff_mode,
                "scene_id": scene_id,
                "scene_index": idx,
                "clip_path": out_mp4,
                "cover_path": cover_jpg,
                "script_version": script_version,
                "cached": True,
                "updated_at": _utc_now_iso(),
            }
            _update_blender_scene_checkpoint(job_dir, idx, meta_info)
            scenes_meta.append(meta_info)
            scene_video_map[scene_id] = out_mp4
            scene_video_map[str(idx)] = out_mp4
            if cover_jpg and os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0:
                clean_cover_path = cover_jpg
            continue

        if progress_callback:
            label = "Diorama 2.5D PZ" if eff_mode == "diorama_pz" else "3D Realista"
            progress_callback(idx, len(scenes), f"Blender EEVEE ({label}): renderizando cena {idx + 1}/{len(scenes)}...")

        spec_path = os.path.join(clips_dir, f"spec_{idx + 1:02d}.json")
        _write_json_atomic(spec_path, spec)

        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python",
            active_script,
            "--",
            spec_path,
        ]
        with _BLENDER_RENDER_LOCK:
            res = subprocess.run(
                cmd,
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=eff_timeout,
                check=False,
                **_blender_subprocess_kwargs(),
            )
        if res.returncode != 0 or not os.path.isfile(out_mp4) or os.path.getsize(out_mp4) <= 0:
            detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
            raise RuntimeError(f"Blender falhou ao renderizar cena {idx + 1} ({eff_mode}): {detail}")

        rendered_count += 1
        meta_info = {
            "hash": scene_hash,
            "scene_mode": eff_mode,
            "scene_id": scene_id,
            "scene_index": idx,
            "clip_path": out_mp4,
            "cover_path": cover_jpg,
            "script_version": script_version,
            "cached": False,
            "updated_at": _utc_now_iso(),
        }
        _write_json_atomic(meta_path, meta_info)
        _update_blender_scene_checkpoint(job_dir, idx, meta_info)
        scenes_meta.append(meta_info)

        scene_video_map[scene_id] = out_mp4
        scene_video_map[str(idx)] = out_mp4
        if cover_jpg and os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0:
            clean_cover_path = cover_jpg

    return {
        "engine_used": "blender_eevee",
        "scene_mode_used": eff_mode,
        "scene_video_map": scene_video_map,
        "clean_cover_path": clean_cover_path,
        "clips_count": len(scenes),
        "cached_scenes": cached_count,
        "rendered_scenes": rendered_count,
        "scenes_meta": scenes_meta,
    }
