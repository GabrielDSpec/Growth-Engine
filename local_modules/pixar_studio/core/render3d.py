"""Lado do host para o Blender: personagens, catálogo de morphs, render e registro na galeria do estúdio."""

import json
import os
import random
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from local_modules.pixar_studio import MODULE_ROOT
from local_modules.pixar_studio.core import paths, safety
from local_modules.pixar_studio.core.bank_loader import ensure_tier
from local_modules.pixar_studio.core.studio import write_output

SCRIPTS = MODULE_ROOT / "blender"
CHARACTERS_DIR = MODULE_ROOT / "assets" / "3d" / "characters"
ASSEMBLED_DIR = MODULE_ROOT / "assets" / "3d" / "assembled"
CHARACTER_SUFFIXES = (".blend", ".glb", ".gltf", ".fbx")


def find_blender(settings):
    """`blender.executable`, `PIXAR_BLENDER` ou a instalação mais nova em Program Files."""
    chosen = settings.get("blender", {}).get("executable") or os.environ.get("PIXAR_BLENDER")
    if chosen:
        if not Path(chosen).is_file():
            raise ValueError(f"Blender não encontrado em {chosen}")
        return chosen
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"

    def version(path):
        return [int(n) for n in re.findall(r"\d+", path.parent.name)]

    found = sorted((p for p in base.glob("Blender 5*/blender.exe")), key=version)
    if not found:
        raise ValueError("Blender 5.x não encontrado. Defina blender.executable nas configurações.")
    return str(found[-1])


def studio_root(settings):
    """`I:\\VideoFactoryRender\\pixar-studio` com o HD montado; senão o equivalente no `C:`."""
    cfg = settings["blender"]
    if paths.require_external(settings):
        Path(cfg["external_root"]).mkdir(parents=True, exist_ok=True)
        return Path(cfg["external_root"])
    if os.path.isdir(settings["external_drive"]):
        try:
            Path(cfg["external_root"]).mkdir(parents=True, exist_ok=True)
            return Path(cfg["external_root"])
        except OSError:
            pass
    Path(cfg["local_root"]).mkdir(parents=True, exist_ok=True)
    return Path(cfg["local_root"])


def require_adult(persona):
    """Personagem 3D pode trazer anatomia completa no arquivo: vale para qualquer tier."""
    age = persona.get("declared_age")
    text = f"{persona.get('name', '')}, {persona.get('visual_profile', '')}"
    if not isinstance(age, int) or age < 18 or safety.has_minor_terms(text):
        raise safety.SafetyError('Bloqueado: o 3D exige persona adulta ("declared_age" 18 ou mais, sem termos de menoridade).')


class Render3D:
    def __init__(self, studio, runner=subprocess.run, characters_dir=None, catalog_dir=None, poses_dir=None,
                 assembled_dir=None):
        self.studio, self.runner = studio, runner
        self.settings = studio.settings
        self.characters_dir = Path(characters_dir or CHARACTERS_DIR)
        # `assets_3d_root` (HD externo) soma os personagens baixados pela Biblioteca aos do módulo
        assets_root = None if characters_dir else self.settings.get("assets_3d_root")
        self.character_dirs = [self.characters_dir, *([Path(assets_root) / "characters"] if assets_root else [])]
        self.catalog_dir = Path(catalog_dir or paths.CONFIG_DIR / "morph_catalog")
        self.poses_dir = Path(poses_dir or paths.CONFIG_DIR / "poses")
        self.assembled_dir = Path(assembled_dir or (Path(assets_root) / "assembled" if assets_root else ASSEMBLED_DIR))

    # ---------------------------------------------------------------- Blender
    def run_blender(self, script, job):
        cfg = self.settings["blender"]
        with tempfile.TemporaryDirectory(prefix="pixar_job_") as tmp:
            job_file, result_file = Path(tmp) / "job.json", Path(tmp) / "result.json"
            job_file.write_text(json.dumps({**job, "result": str(result_file)}), encoding="utf-8")
            command = [find_blender(self.settings), "--background", "--python-exit-code", "1"]
            if cfg.get("factory_startup"):
                command.append("--factory-startup")
            # .blend de terceiros pode trazer scripts; só roda se o usuário liberar
            command.append("--enable-autoexec" if cfg.get("allow_autoexec") else "--disable-autoexec")
            command += ["--python", str(SCRIPTS / script), "--", "--job", str(job_file)]
            try:
                done = self.runner(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=cfg.get("timeout", 900))
            except subprocess.TimeoutExpired as exc:
                raise ValueError("O Blender passou do tempo limite (blender.timeout).") from exc
            if done.returncode != 0 or not result_file.is_file():
                raise ValueError(f"Blender falhou ({done.returncode}): {(done.stdout or '')[-1500:]}{(done.stderr or '')[-500:]}")
            return json.loads(result_file.read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- personagens
    def characters(self):
        return sorted({f.name for d in self.character_dirs if d.is_dir() for f in d.iterdir()
                       if f.suffix.lower() in CHARACTER_SUFFIXES})

    def character_path(self, name):
        if not name or name not in self.characters():
            raise ValueError(f"Personagem 3D não encontrado em assets/3d/characters: {name}")
        return next(d / name for d in self.character_dirs if (d / name).is_file())

    def _catalog_file(self, name):
        stem = Path(name).stem if name.lower().endswith(".blend") else name.replace(".", "_")
        return self.catalog_dir / f"{stem}.json"

    def _save_catalog(self, name, catalog):
        data = {"character": name, "source_mtime": self.character_path(name).stat().st_mtime, **catalog}
        self.catalog_dir.mkdir(parents=True, exist_ok=True)
        self._catalog_file(name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data

    def scan(self, name):
        result = self.run_blender("rig_controller.py", {"character": str(self.character_path(name))})
        return self._save_catalog(name, result["catalog"])

    def catalog(self, name):
        """Catálogo em disco; reescaneia se não existir ou se o arquivo do personagem mudou."""
        path = self.character_path(name)
        try:
            data = paths.read_json(self._catalog_file(name))
            if data.get("source_mtime") == path.stat().st_mtime:
                return data
        except (OSError, ValueError):
            pass
        return self.scan(name)

    def poses(self):
        out = []
        for file in sorted(self.poses_dir.glob("*.json")):
            try:
                data = paths.read_json(file)
                out.append({**data, "id": data.get("id") or file.stem})
            except (OSError, ValueError):
                continue
        return out

    def pose(self, pose_id):
        if not pose_id:
            return {}
        for pose in self.poses():
            if pose["id"] == pose_id:
                return pose
        raise ValueError(f"Pose desconhecida: {pose_id}")

    # ---------------------------------------------------------------- render
    def render(self, request, progress=lambda done, total: None):
        """Renderiza os 4 passes e registra cada beauty na galeria com o mesmo metadado da Trilha A."""
        persona = self.studio.persona(request["persona_id"])
        require_adult(persona)
        tier = request.get("preset_tier", "tier_0")
        ensure_tier(self.settings, tier)
        positive = persona.get("visual_profile", "")
        safety.check(persona, tier, [positive, request.get("prompt", "")])
        name = request.get("character") or persona.get("character_model")
        character = self.character_path(name)
        morphs = {str(k): float(v) for k, v in (request.get("morphs") or {}).items()}
        seed = int(request["seed"]) if request.get("seed") not in (None, "") else random.randrange(2**32)

        stem = f"{time.strftime('%Y%m%d_%H%M%S')}_3d_{uuid.uuid4().hex[:6]}"
        root = studio_root(self.settings)
        folder = re.sub(r"[^A-Za-z0-9_-]+", "", str(request.get("output_name") or ""))[:60]
        target = root / folder if folder else root / "renders3d" / paths.slugify(persona["id"]) / stem
        started = time.time()
        result = self.run_blender("render_passes.py", {
            "character": str(character), "persona": persona, "pose": self.pose(request.get("pose")), "morphs": morphs,
            "camera": request.get("camera") or {}, "frames": request.get("frames", 1), "output_dir": str(target),
            "save_blend": str(self.assembled_dir / f"{paths.slugify(persona['id'])}.blend"),
            "samples": self.settings["blender"].get("samples", 32),
        })
        total_seconds = round(time.time() - started, 2)
        self._save_catalog(name, result["catalog"])

        warnings = [f"{label}: {', '.join(result['applied'][key])}" for key, label in (
            ("missing_morphs", "Morphs ausentes no personagem"), ("missing_properties", "Propriedades ausentes"),
            ("missing_bones", "Ossos ausentes")) if result["applied"][key]]
        gallery = paths.output_dir(self.settings, persona["id"])
        files, frames = [], result["frames"]
        for index, frame in enumerate(frames):
            beauty = Path(frame["passes"]["beauty"])
            meta = {
                "persona_id": persona["id"], "model_family": persona["model_family"], "preset_tier": tier, "seed": seed,
                "positive": positive, "negative": "", "loras": [], "regions": [], "missing": [], "warnings": warnings,
                "checkpoint": "blender", "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "workflow": None,
                "source": "blender", "blender_version": result["blender_version"], "character_model": name,
                "camera": frame["camera"], "pose": request.get("pose") or "", "morphs": morphs, "passes": frame["passes"],
            }
            registered = write_output(gallery, f"{stem}_{index}", ".png", beauty.read_bytes(), meta)
            # o mesmo manifesto ao lado do beauty.png na pasta dos passes
            beauty.with_suffix(".json").write_text(json.dumps(
                {**meta, "file": beauty.name, "sha256": safety.file_sha256(beauty), "approved": False},
                ensure_ascii=False, indent=2), encoding="utf-8")
            files.append(str(registered))
        manifest = {"persona_id": persona["id"], "character_model": name, "render_dir": str(target),
                    "total_seconds": total_seconds, "script_seconds": result["script_seconds"],
                    "engine": result["engine"], "blender_version": result["blender_version"], "frames": frames,
                    "gallery_files": files, "warnings": warnings}
        (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        progress(1, 1)
        return {"files": files, "seed": seed, "render_dir": str(target), "frames": frames,
                "total_seconds": total_seconds, "missing": [], "warnings": warnings}
