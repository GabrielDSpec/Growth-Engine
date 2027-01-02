"""Image-to-video: Wan 2.2 (ComfyUI ou WanGP) e trilha de áudio opcional com LTX-2.3."""

import json
import random
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from local_modules.pixar_studio.core import ollama, paths, safety, workflows
from local_modules.pixar_studio.core.bank_loader import ensure_tier
from local_modules.pixar_studio.core.studio import write_output

DURATIONS = {5: 81, 8: 129}  # frames a 16 fps, no formato 8n+1 aceito por Wan e LTX
NEGATIVE = "blurry, distorted, flickering, jitter, low quality, watermark, text"


class VideoBridge:
    def __init__(self, studio, runner=subprocess.run):
        self.studio = studio
        self.settings = studio.settings
        self.client = studio.client
        self.runner = runner

    def _source(self, request):
        """Só anima imagem gerada pelo estúdio, herdando o tier dela."""
        persona = self.studio.persona(request["persona_id"])
        image = self.studio.resolve_output(persona["id"], request["image"])
        if not safety.is_studio_output(image, paths.output_roots(self.settings)):
            raise ValueError("A imagem não tem metadados válidos do estúdio.")
        meta = json.loads(image.with_suffix(".json").read_text(encoding="utf-8"))
        return persona, image, meta

    def animate(self, request, progress=lambda done, total: None):
        persona, image, source = self._source(request)
        duration = int(request.get("duration", 5))
        if duration not in DURATIONS:
            raise ValueError("Duração deve ser 5 ou 8 segundos.")
        tier = source.get("preset_tier", "tier_3")
        ensure_tier(self.settings, tier)
        seed = int(request["seed"]) if request.get("seed") is not None else random.randrange(2**32)
        library = self.studio.library
        motion = library.expand(request.get("prompt", ""), tier, seed)
        camera = request.get("camera", "")
        if camera and camera not in [i["tags"] for i in library.query(tier, "camera_motion")]:
            raise ValueError("Preset de câmera indisponível.")
        positive = ", ".join(x for x in (motion, camera) if x) or "subtle natural motion"
        audio_prompt = library.expand(request.get("audio_prompt", ""), tier, seed) or positive
        safety.check(persona, tier, [positive, audio_prompt, source.get("positive", "")])

        video_cfg = self.settings["video"]
        motion_loras = request.get("motion_loras", [])
        child = safety.check_child(library.config_dir, tier, [positive, audio_prompt], source=source,
                                   models=[l.get(k) for l in motion_loras for k in ("file", "high", "low")])
        meta = {"persona_id": persona["id"], "preset_tier": tier, "seed": seed, "positive": positive,
                "source_image": image.name, "duration": duration, "motion_loras": motion_loras, "child_model": child,
                "backend": video_cfg["backend"], "created_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if self.settings.get("unload_ollama_before_generation", True):
            ollama.unload_all(self.settings, self.client.session)
        stem = f"{image.stem}_wan_{uuid.uuid4().hex[:6]}"
        with_audio = bool(request.get("audio"))
        total = 2 if with_audio else 1

        if video_cfg["backend"] == "wangp":
            name, content = self._wangp(image, positive, DURATIONS[duration], seed, motion_loras)
            missing = []
        else:
            graph, missing = self._wan_graph(image, positive, DURATIONS[duration], seed, motion_loras)
            meta["workflow"] = graph
            self._free()
            name, content = self.client.run(graph)[0]
        meta["missing"] = missing
        video = write_output(image.parent, stem, Path(name).suffix, content, meta)
        progress(1, total)
        files = [str(video)]

        if with_audio:
            self._free()  # Wan e LTX não cabem juntos em 16 GB
            graph = self._ltx_graph(video, audio_prompt, DURATIONS[duration], seed)
            name, content = self.client.run(graph)[0]
            final = write_output(image.parent, f"{stem}_ltx", Path(name).suffix, content,
                                 {**meta, "audio_prompt": audio_prompt, "workflow": graph})
            progress(2, total)
            files.append(str(final))
        return {"files": files, "seed": seed, "missing": missing}

    def _free(self):
        self.client.free_vram()

    def _wan_graph(self, image, positive, length, seed, motion_loras):
        cfg = self.settings["video"]
        values = {**cfg, "image": self.client.upload(image), "positive": positive, "negative": NEGATIVE,
                  "length": length, "seed": seed}
        available = self.client.choices("LoraLoaderModelOnly", "lora_name")
        nodes, links, missing = {}, {"HIGH": ["high", 0], "LOW": ["low", 0]}, []
        # no Windows o ComfyUI lista subpastas com barra invertida; o pedido volta com o nome dele
        known = None if available is None else {str(a).replace("\\", "/").lower(): a for a in available}
        for side, link in (("high", "HIGH"), ("low", "LOW")):
            chain = [(cfg[f"lightx2v_{side}"], 1.0)]
            for lora in motion_loras:
                file = lora.get(side) or lora.get("file")
                if file:
                    chain.append((file, max(-2.0, min(2.0, float(lora.get("weight", 1.0))))))
            for index, (file, weight) in enumerate(chain):
                if not weight:
                    continue
                if known is not None:
                    real = known.get(file.replace("\\", "/").lower())
                    if real is None:
                        missing.append(file)
                        continue
                    file = real
                key = f"{side}_lora_{index}"
                nodes[key] = {"class_type": "LoraLoaderModelOnly", "inputs": {
                    "model": links[link], "lora_name": file, "strength_model": weight}}
                links[link] = [key, 0]
        if any(cfg[f"lightx2v_{s}"] in missing for s in ("high", "low")):
            raise ValueError("LoRA Lightx2v ausente: com 6 passos e CFG 1 o vídeo sairia inutilizável.")
        nodes.update(workflows.fill(workflows.template("wan22_i2v.json"), values, links))
        return nodes, missing

    def _ltx_graph(self, video, prompt, length, seed):
        cfg = self.settings["video"]
        values = {**cfg, "video_file": self.client.upload(video), "positive": prompt, "negative": NEGATIVE,
                  "length": length, "seed": seed, "width": cfg["width"] // 32 * 32, "height": cfg["height"] // 32 * 32}
        return workflows.fill(workflows.template("ltx23_audio.json"), values, {})

    def _wangp(self, image, positive, length, seed, motion_loras):
        """Headless do WanGP: parte de um settings exportado pela UI e troca só o que muda."""
        cfg = self.settings["video"]
        root, template = Path(cfg.get("wangp_dir") or "."), Path(cfg.get("wangp_settings_template") or "")
        if not (root / "wgp.py").is_file() or not template.is_file():
            raise ValueError("Configure video.wangp_dir e video.wangp_settings_template (Export Settings no WanGP).")
        task = paths.read_json(template)
        task.update({"prompt": positive, "image_start": str(image), "video_length": length, "seed": seed})
        if motion_loras:
            task["activated_loras"] = [*task.get("activated_loras", []), *(l.get("file") or l.get("high") for l in motion_loras)]
            weights = str(task.get("loras_multipliers", "")).split()
            task["loras_multipliers"] = " ".join(weights + [str(l.get("weight", 1.0)) for l in motion_loras])
        self._free_if_online()
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "task.json"
            job.write_text(json.dumps(task), encoding="utf-8")
            out = Path(tmp) / "out"
            python = cfg.get("wangp_python") or shutil.which("python")
            self.runner([python, "wgp.py", "--process", str(job), "--output-dir", str(out)],
                        cwd=str(root), check=True, timeout=7200)
            videos = sorted(out.rglob("*.mp4"), key=lambda p: p.stat().st_mtime)
            if not videos:
                raise ValueError("O WanGP terminou sem gerar vídeo.")
            return videos[-1].name, videos[-1].read_bytes()

    def _free_if_online(self):
        if self.client.online():
            self._free()
