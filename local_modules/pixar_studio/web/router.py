"""App FastAPI do estúdio. Caminhos relativos: funciona montado em `/pixar-studio` ou isolado."""

import queue
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from local_modules.pixar_studio import MODULE_ROOT
from local_modules.pixar_studio.core import hub_apply, model_hub, paths, workflows
from local_modules.pixar_studio.core.bank_loader import ensure_tier
from local_modules.pixar_studio.core.comfy_client import ComfyError
from local_modules.pixar_studio.core.config_editor import ConfigEditor
from local_modules.pixar_studio.core.download_manager import DownloadManager
from local_modules.pixar_studio.core.hybrid_pipeline import HybridPipeline
from local_modules.pixar_studio.core.persona import list_personas
from local_modules.pixar_studio.core.render3d import Render3D, find_blender, studio_root
from local_modules.pixar_studio.core.studio import Studio
from local_modules.pixar_studio.core.video_bridge import VideoBridge

STATIC = MODULE_ROOT / "web" / "static"
LOCAL_HOSTS = ("127.0.0.1", "localhost")
# "testclient" é o nome que o TestClient usa; não é um endereço possível na rede
LOCAL_CLIENTS = ("127.0.0.1", "::1", "testclient")


class Jobs:
    """Fila de um só trabalhador: a GPU é uma."""

    def __init__(self, inline=False):
        self.jobs, self.inline = {}, inline
        self.queue = queue.Queue()
        if not inline:
            threading.Thread(target=self._work, daemon=True).start()

    def submit(self, kind, func, payload):
        job = {"id": uuid.uuid4().hex, "kind": kind, "status": "queued", "done": 0, "total": 0,
               "result": None, "error": None, "created": time.time()}
        self.jobs[job["id"]] = job
        if self.inline:
            self._run(job, func, payload)
        else:
            self.queue.put((job, func, payload))
        return job

    def _work(self):
        while True:
            self._run(*self.queue.get())

    def _run(self, job, func, payload):
        job["status"] = "running"
        try:
            job["result"] = func(payload, lambda done, total: job.update(done=done, total=total))
            job["status"] = "done"
        except Exception as exc:  # o erro vai para a UI; o trabalhador não pode morrer
            job.update(status="error", error=str(exc) or exc.__class__.__name__)


def create_app(studio=None, bridge=None, inline_jobs=False, allowed_hosts=LOCAL_HOSTS, render3d=None,
               downloads=None):
    studio = studio or Studio()
    bridge = bridge or VideoBridge(studio)
    render3d = render3d or Render3D(studio)
    hybrid = HybridPipeline(studio, render3d)
    editor = ConfigEditor(studio)
    jobs = Jobs(inline_jobs)
    config_dir = Path(studio.library.config_dir)
    downloads = downloads or DownloadManager(model_hub.Hub(studio.settings, config_dir), inline=inline_jobs)
    model_hub.write_extra_model_paths(studio.settings, config_dir)
    app = FastAPI(title="Pixar Studio", docs_url=None, redoc_url=None, openapi_url=None)
    api = APIRouter(prefix="/api")

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Barra DNS rebinding (Host) e páginas de terceiros disparando geração (Origin).
        host = urlparse(f"//{request.headers.get('host', '')}").hostname
        origin = request.headers.get("origin")
        # configurações apontam para executáveis: só esta máquina fala com a API
        if (request.client and request.client.host not in LOCAL_CLIENTS) or host not in allowed_hosts or (origin and urlparse(origin).netloc != request.headers.get("host")):
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
        return await call_next(request)

    @app.exception_handler(ValueError)
    async def bad_request(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(ComfyError)
    async def comfy_down(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @api.get("/personas")
    def personas():
        return list_personas(studio.persona_dir)

    @api.get("/banks")
    def banks(tier: str = "tier_0"):
        ensure_tier(studio.settings, tier)
        return studio.library.categories(tier)

    @api.post("/banks/reload")
    def reload_banks():
        studio.library.reload()
        return {"items": len(studio.library.items), "errors": studio.library.errors}

    @api.get("/tags")
    def tags(q: str = "", tier: str = "tier_0", limit: int = 20):
        ensure_tier(studio.settings, tier)
        return studio.library.search_tags(q, tier, max(1, min(limit, 50)))

    @api.post("/compose")
    def compose(payload: dict):
        plan = studio.plan(payload, int(payload.get("seed") or 0))
        return {k: plan[k] for k in ("positive", "negative", "warnings", "seed")}

    def submit(kind, func, payload):
        if not payload.get("persona_id"):
            raise HTTPException(400, "persona_id é obrigatório.")
        studio.persona(payload["persona_id"])
        return jobs.submit(kind, func, payload)

    @api.post("/generate", status_code=202)
    def generate(payload: dict):
        return submit("generate", studio.generate, payload)

    @api.post("/consistency", status_code=202)
    def consistency(payload: dict):
        return submit("consistency", studio.consistency, payload)

    @api.post("/dataset", status_code=202)
    def dataset(payload: dict):
        return submit("dataset", studio.dataset, payload)

    @api.post("/animate", status_code=202)
    def animate(payload: dict):
        return submit("animate", bridge.animate, payload)

    @api.get("/jobs/{job_id}")
    def job(job_id: str):
        if job_id not in jobs.jobs:
            raise HTTPException(404, "Job não encontrado.")
        return jobs.jobs[job_id]

    @api.get("/gallery")
    def gallery(persona: str):
        return studio.gallery(persona)

    @api.post("/gallery/approve")
    def approve(payload: dict):
        studio.approve(payload["persona_id"], payload["name"], payload.get("approved", True))
        return {"ok": True}

    @api.get("/file")
    def file(persona: str, name: str):
        path = studio.resolve_output(persona, name)
        if path.suffix.lower() not in (".png", ".mp4"):
            raise HTTPException(404, "Tipo não servido.")
        return FileResponse(path)

    @api.post("/free-vram")
    def free_vram():
        studio.client.free_vram()
        return {"ok": True}

    @api.get("/diagnostics")
    def diagnostics():
        return diagnose(studio)

    @api.get("/3d/options")
    def options_3d():
        return {"characters": render3d.characters(), "poses": render3d.poses(),
                "cameras": ["portrait_85mm", "medium_50mm", "full_body_35mm", "low_angle", "over_shoulder", "orbit_turntable"],
                "aspects": ["9:16", "4:5", "16:9"], "hybrid": studio.settings["hybrid"]}

    @api.get("/3d/catalog")
    def catalog(character: str):
        return render3d.catalog(character)

    @api.get("/3d/pass")
    def render_pass(path: str):
        target = Path(path).resolve()
        if (target.suffix.lower() != ".png" or not target.is_file()
                or not target.is_relative_to(studio_root(studio.settings).resolve())):
            raise HTTPException(404, "Passe não encontrado.")
        return FileResponse(target)

    @api.post("/3d/scan")
    def scan(payload: dict):
        return render3d.scan(payload.get("character", ""))

    @api.post("/3d/render", status_code=202)
    def render_3d(payload: dict):
        return submit("render3d", render3d.render, payload)

    @api.post("/3d/hybrid", status_code=202)
    def render_hybrid(payload: dict):
        return submit("hybrid", hybrid.run, payload)

    @api.get("/persona")
    def persona(id: str):
        return studio.persona(id)

    @api.post("/persona/save")
    def persona_save(payload: dict):
        return editor.save_persona(payload.get("persona") or {}, payload.get("original_id"))

    @api.post("/persona/duplicate")
    def persona_duplicate(payload: dict):
        return editor.duplicate_persona(payload.get("source_id", ""), payload.get("new_id", ""), payload.get("name", ""))

    @api.get("/face-candidates")
    def face_candidates(persona: str = ""):
        return editor.face_candidates(persona)

    @api.get("/settings")
    def settings_get():
        return studio.settings

    @api.post("/settings")
    def settings_save(payload: dict):
        saved = editor.save_settings(payload)
        model_hub.write_extra_model_paths(saved, config_dir)
        return saved

    hub_apply.add_routes(api, studio, editor, downloads)
    app.include_router(api)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def diagnose(studio):
    settings, client, library = studio.settings, studio.client, studio.library
    online = client.online()
    nodes = client.node_classes() if online else None
    wanted = set()
    for name in ("loaders.json",):
        for family in workflows.template(name).values():
            wanted |= {n["class_type"] for n in family["nodes"].values()}
    for name in ("wan22_i2v.json", "ltx23_audio.json", "hybrid_controlnet_character.json"):
        wanted |= {n["class_type"] for n in workflows.template(name).values()}
    for group in workflows.template("i2i_consistency.json").values():
        wanted |= {n["class_type"] for n in group["nodes"].values()}
    adapter = workflows.template("detailers.json").get(settings.get("detailer_backend"), {})
    wanted |= {adapter[k]["class_type"] for k in ("detector", "detailer") if k in adapter}

    missing_models = []
    if online:
        loras = client.choices("LoraLoader", "lora_name")
        detectors = client.choices("UltralyticsDetectorProvider", "model_name") or []
        for persona in list_personas(studio.persona_dir):
            if "error" in persona:
                continue
            probe = {**persona, "proportion_sliders": dict.fromkeys(persona["proportion_sliders"], 1.0),
                     "custom_lora_sliders": [{**s, "default": 1.0, "min": -2, "max": 2} for s in persona["custom_lora_sliders"]]}
            missing_models += workflows.resolve_loras(probe, settings, available=loras)[1]
            missing_models += [r["detector_model"] for r in persona["region_detailers"] if r["detector_model"] not in detectors]

    on_external = False
    try:
        probe_dir = paths.output_dir(settings, "diagnostico")
        on_external = probe_dir.is_relative_to(settings["external_output_root"])
        probe_dir.rmdir()
    except OSError:
        pass
    try:
        blender = find_blender(settings)
    except ValueError as exc:
        blender = str(exc)
    return {
        "blender": blender,
        "comfy_online": online,
        "missing_nodes": sorted(wanted - nodes) if nodes is not None else None,
        "missing_models": sorted(set(missing_models)),
        "bank_errors": library.errors,
        "unmapped_packs": library.unmapped,
        "bank_items": len(library.items),
        "tag_count": len(library.tags),
        "persona_errors": [p["error"] for p in list_personas(studio.persona_dir) if "error" in p],
        "active_disk": "I:" if on_external else "C:",
        "output_root": str(paths.output_roots(settings)[0 if on_external else 1]),
    }
