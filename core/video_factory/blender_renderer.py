"""Motor 3D Híbrido (Blender Headless EEVEE Next + Biblioteca Global de Modelos 3D .glb/.fbx).

Gerencia:
- Detecção automática do Blender no Windows/Linux (`BLENDER_PATH`, `PATH`, `C:\\Program Files\\Blender Foundation`).
- Biblioteca global de modelos 3D (`media/video_factory/models_3d/<role>/`) usada tanto pelo Blender quanto pelo Three.js (`GLTFLoader`).
- Orquestração híbrida (`auto` | `blender_eevee` | `threejs_glb`) que renderiza cenas 3D cinematográficas no Blender quando disponível, com fallback transparente para Three.js + `.glb`.
"""

import glob
import json
import os
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional

from core.utils import registrar_log
from core.video_factory import storage as vf_storage

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BLENDER_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "render_scene.py")

VALID_3D_ROLES = ("survivor", "zombie", "vehicle", "building", "prop", "environment")
ALLOWED_3D_EXTENSIONS = {".glb", ".gltf", ".fbx", ".blend", ".obj"}
THREEJS_3D_EXTENSIONS = {".glb", ".gltf"}
VALID_RENDER_ENGINES = {"auto", "blender_eevee", "threejs_glb"}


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
    return chosen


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


def render_scenes_with_blender(
    scenes: List[Dict[str, Any]],
    job_dir: str,
    width: int,
    height: int,
    fps: int = 30,
    visual_preset: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    timeout_per_scene: int = 240,
) -> Dict[str, Any]:
    """Renderiza clipes 3D cinematográficos cena por cena no Blender Headless (EEVEE Next)."""
    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador para renderização headless.")
    if not os.path.isfile(BLENDER_SCRIPT_PATH):
        raise RuntimeError(f"Script Blender não encontrado: {BLENDER_SCRIPT_PATH}")

    clips_dir = os.path.join(job_dir, "blender_clips")
    os.makedirs(clips_dir, exist_ok=True)
    model_paths = resolve_active_3d_models(for_threejs=False)

    scene_video_map: Dict[str, str] = {}
    clean_cover_path = ""
    cover_scene_idx = len(scenes) // 2 if scenes else 0

    for idx, scene in enumerate(scenes):
        scene_id = str(scene.get("id") or f"cena_{idx + 1}")
        dur_frames = max(15, int(scene.get("duration_frames") or 90))
        out_mp4 = os.path.join(clips_dir, f"scene_{idx + 1:02d}.mp4")
        cover_jpg = os.path.join(clips_dir, "clean_cover.jpg") if idx == cover_scene_idx else ""

        if progress_callback:
            progress_callback(idx, len(scenes), f"Blender EEVEE Next: renderizando cena 3D {idx + 1}/{len(scenes)}...")

        spec = {
            "width": int(width),
            "height": int(height),
            "fps": int(fps),
            "duration_frames": dur_frames,
            "output_mp4": out_mp4,
            "clean_cover_jpg": cover_jpg,
            "scene": scene,
            "preset": visual_preset or {},
            "model_paths": model_paths,
        }
        spec_path = os.path.join(clips_dir, f"spec_{idx + 1:02d}.json")
        with open(spec_path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle, ensure_ascii=False, indent=2)

        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python",
            BLENDER_SCRIPT_PATH,
            "--",
            spec_path,
        ]
        res = subprocess.run(
            cmd,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_per_scene,
            check=False,
        )
        if res.returncode != 0 or not os.path.isfile(out_mp4) or os.path.getsize(out_mp4) <= 0:
            detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
            raise RuntimeError(f"Blender falhou ao renderizar cena {idx + 1}: {detail}")

        scene_video_map[scene_id] = out_mp4
        scene_video_map[str(idx)] = out_mp4
        if cover_jpg and os.path.isfile(cover_jpg) and os.path.getsize(cover_jpg) > 0:
            clean_cover_path = cover_jpg

    return {
        "engine_used": "blender_eevee",
        "scene_video_map": scene_video_map,
        "clean_cover_path": clean_cover_path,
        "clips_count": len(scenes),
    }
