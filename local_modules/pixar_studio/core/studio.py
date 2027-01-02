"""Orquestra um pedido: bancos -> prompt -> travas -> workflow -> ComfyUI -> disco."""

import json
import random
import shutil
import time
import uuid
from pathlib import Path

from local_modules.pixar_studio.core import paths, prompt_composer, safety, workflows
from local_modules.pixar_studio.core.bank_loader import BankLibrary, ensure_tier
from local_modules.pixar_studio.core.comfy_client import ComfyClient
from local_modules.pixar_studio.core.persona import get_persona

BATCHES = (1, 4, 8)


def write_output(directory, stem, suffix, content, meta):
    file = Path(directory) / f"{stem}{suffix}"
    file.write_bytes(content)
    meta = {**meta, "file": file.name, "sha256": safety.file_sha256(file), "approved": False}
    file.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return file


class Studio:
    def __init__(self, settings=None, library=None, client=None, persona_dir=None):
        self.settings = settings or paths.load_settings()
        self.library = library or BankLibrary(settings=self.settings)
        self.client = client or ComfyClient(self.settings)
        self.persona_dir = persona_dir

    def persona(self, persona_id):
        return get_persona(persona_id, self.persona_dir)

    def _selections(self, request, tier):
        """Só aceita itens que existem no tier pedido; o cliente não consegue forçar outro."""
        chosen = []
        for pick in request.get("selections", []):
            match = next((i for i in self.library.query(tier, pick["category"]) if i["tags"] == pick["tags"]), None)
            if not match:
                raise ValueError(f"Item indisponível no {tier}: {pick['category']} / {pick['tags']}")
            chosen.append(match)
        return chosen

    def _preset(self, persona, family, request):
        """Preset da família, depois o que a persona salvou, depois o pedido."""
        preset = dict(self.settings["families"][family])
        saved = persona.get("generation") or {}
        for key, low, high in (("width", 256, 2048), ("height", 256, 2048), ("steps", 1, 150), ("cfg", 0.0, 30.0)):
            value = request.get(key) if request.get(key) not in (None, "") else saved.get(key)
            if value not in (None, ""):
                preset[key] = max(low, min(high, type(low)(value)))
        preset["width"], preset["height"] = preset["width"] // 8 * 8, preset["height"] // 8 * 8
        return preset

    def _seed(self, request):
        seed = request.get("seed")
        if seed is None and "seed" not in request:
            seed = (self.persona(request["persona_id"]).get("generation") or {}).get("seed")
        return int(seed) if seed not in (None, "") else random.randrange(2**32)

    def plan(self, request, seed):
        persona = self.persona(request["persona_id"])
        family = request.get("model_family") or persona["model_family"]
        preset = self._preset(persona, family, request)
        saved = persona.get("generation") or {}
        tier = request.get("preset_tier", "tier_0")
        ensure_tier(self.settings, tier)
        selections = self._selections(request, tier)
        warnings = []
        user_prompt = self.library.expand(request.get("prompt", saved.get("prompt", "")), tier, seed, warnings)
        positive = prompt_composer.compose(persona, family, selections, user_prompt, preset.get("quality_prefix", ""))
        if request.get("refine"):
            terms = [s["tags"] for s in selections] + [user_prompt]
            positive = prompt_composer.refine(positive, family, terms, self.settings)
        negative = ", ".join(i["tags"] for i in self.library.query("tier_0", "negative"))
        extra = self.library.expand(request.get("negative", saved.get("negative", "")), tier, seed, warnings)
        negative = ", ".join(x for x in (negative, extra) if x)

        enabled = request.get("regions")
        regions = []
        for region in persona["region_detailers"]:
            if region["id"] in enabled if enabled is not None else region.get("enabled"):
                override = self.library.expand(region.get("prompt_override") or "", tier, seed, warnings)
                regions.append({**region, "prompt_override": override})
        safety.check(persona, tier, [positive, *(r["prompt_override"] for r in regions)])
        return {"persona": persona, "family": family, "preset": preset, "tier": tier, "seed": seed,
                "positive": positive, "negative": negative, "regions": regions, "warnings": warnings}

    def _graph(self, plan, request, consistency_values=None, template_name="t2i_character_sliders.json",
               extra_values=None):
        persona, preset = plan["persona"], plan["preset"]
        family = plan["family"]
        checkpoint = persona["base_checkpoint"]
        values = {
            "checkpoint": checkpoint, "clip": preset.get("clip", ""), "clip2": preset.get("clip2", ""),
            "vae": preset.get("vae", ""), "guidance": preset.get("guidance", 3.5),
            "positive": plan["positive"], "negative": plan["negative"], "seed": plan["seed"],
            **{k: preset[k] for k in ("width", "height", "steps", "cfg", "sampler", "scheduler")},
        }
        values.update(extra_values or {})
        missing = []
        loras, missing_loras = workflows.resolve_loras(
            persona, self.settings, request.get("sliders"), self.client.choices("LoraLoader", "lora_name"))
        missing += missing_loras

        detectors = self.client.choices("UltralyticsDetectorProvider", "model_name")
        backend = self.settings.get("detailer_backend", "zenface")
        adapter = workflows.template("detailers.json").get(backend)
        nodes = self.client.node_classes()
        regions = plan["regions"]
        if not adapter or (nodes is not None and adapter["detailer"]["class_type"] not in nodes):
            if regions:
                plan["warnings"].append(f"Detailer '{backend}' indisponível; etapa pulada.")
            regions = []
        elif detectors is not None:
            missing += [r["detector_model"] for r in regions if r["detector_model"] not in detectors]
            regions = [r for r in regions if r["detector_model"] in detectors]

        consistency = None
        if consistency_values:
            consistency = next((c for c in workflows.template("i2i_consistency.json").values()
                                if family in c["families"]), None)
            if not consistency:
                raise ValueError(f"Consistência facial não suportada para {family}; use Character LoRA.")
            values.update(consistency_values)

        child = safety.check_child(self.library.config_dir, plan["tier"],
                                   [plan["positive"], *(r["prompt_override"] for r in regions)],
                                   [checkpoint, *(file for file, _ in loras)])
        upscale = self.settings.get("upscale_model", "")
        graph = workflows.build_t2i(family, values, loras, regions, consistency, upscale, backend, template_name)
        meta = {
            "persona_id": persona["id"], "model_family": family, "preset_tier": plan["tier"], "seed": plan["seed"],
            "positive": plan["positive"], "negative": plan["negative"], "loras": loras,
            "regions": [r["id"] for r in regions], "missing": missing, "warnings": plan["warnings"],
            "checkpoint": checkpoint, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "workflow": graph,
            "child_model": child,
        }
        return graph, meta

    def _render(self, graph, meta, directory, stem):
        saved = []
        for index, (name, content) in enumerate(self.client.run(graph)):
            saved.append(write_output(directory, f"{stem}_{index}", Path(name).suffix, content, meta))
        return saved

    def generate(self, request, progress=lambda done, total: None):
        batch = int(request.get("batch", 1))
        if batch not in BATCHES:
            raise ValueError("Lote deve ser 1, 4 ou 8.")
        seed = self._seed(request)
        files, missing, warnings = [], set(), set()
        for index in range(batch):
            plan = self.plan(request, seed + index)
            graph, meta = self._graph(plan, request)
            directory = paths.output_dir(self.settings, plan["persona"]["id"])
            files += self._render(graph, meta, directory, f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}")
            missing |= set(meta["missing"])
            warnings |= set(meta["warnings"])
            progress(index + 1, batch)
        return {"files": [str(f) for f in files], "seed": seed, "missing": sorted(missing), "warnings": sorted(warnings)}

    def consistency(self, request, progress=lambda done, total: None):
        """Nova imagem com o rosto de referência (IP-Adapter FaceID ou PuLID)."""
        persona = self.persona(request["persona_id"])
        reference = request.get("face_image") and self.resolve_output(persona["id"], request["face_image"])
        reference = reference or persona.get("face_reference_image")
        if not reference or not Path(reference).is_file():
            raise ValueError("Escolha uma imagem da galeria ou defina face_reference_image na persona.")
        seed = int(request["seed"]) if request.get("seed") is not None else random.randrange(2**32)
        plan = self.plan(request, seed)
        safety.check(persona, plan["tier"], [plan["positive"]], reference, paths.output_roots(self.settings))
        try:
            origin = json.loads(Path(reference).with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            origin = {}
        from_child = safety.check_child(self.library.config_dir, plan["tier"], [plan["positive"]], source=origin)
        cfg = self.settings["consistency"]
        graph, meta = self._graph(plan, request, {**cfg, "face_image": self.client.upload(Path(reference))})
        meta["face_reference"] = str(reference)
        meta["child_model"] = meta["child_model"] or from_child
        files = self._render(graph, meta, paths.output_dir(self.settings, persona["id"]),
                             f"{time.strftime('%Y%m%d_%H%M%S')}_face_{uuid.uuid4().hex[:6]}")
        progress(1, 1)
        return {"files": [str(f) for f in files], "seed": seed, "missing": meta["missing"], "warnings": meta["warnings"]}

    def dataset(self, request, progress=lambda done, total: None):
        """Lote de turnaround no layout do kohya_ss (`<repeats>_<trigger> <classe>`)."""
        persona = self.persona(request["persona_id"])
        shots = self.library.query("tier_0", "turnaround")[:20]
        if len(shots) < 16:
            raise ValueError("O banco turnaround precisa de ao menos 16 entradas.")
        seed = int(request["seed"]) if request.get("seed") is not None else random.randrange(2**32)
        trigger = paths.slugify(persona.get("trigger") or persona["id"])
        root = paths.output_dir(self.settings, persona["id"]) / f"dataset_{time.strftime('%Y%m%d_%H%M%S')}"
        folder = root / f"10_{trigger} character"
        folder.mkdir(parents=True, exist_ok=True)
        missing = set()
        for index, shot in enumerate(shots):
            plan = self.plan({**request, "selections": [], "prompt": shot["tags"]}, seed)
            graph, meta = self._graph(plan, request, template_name="dataset_turnaround.json")
            files = self._render(graph, meta, folder, f"{index:02d}_{paths.slugify(shot['label'])}")
            for file in files:
                file.with_suffix(".txt").write_text(f"{trigger}, {shot['tags']}", encoding="utf-8")
            missing |= set(meta["missing"])
            progress(index + 1, len(shots))
        return {"dataset_dir": str(root), "count": len(shots), "seed": seed, "missing": sorted(missing)}

    # ---------------------------------------------------------------- galeria
    def resolve_output(self, persona_id, name):
        """Caminho de um arquivo da galeria, sem permitir sair da pasta da persona."""
        slug = paths.slugify(persona_id)
        for root in paths.output_roots(self.settings):
            base = (root / slug).resolve()
            file = (base / name).resolve()
            if slug and file.is_relative_to(base) and file.is_file():
                return file
        raise ValueError("Arquivo não encontrado na galeria.")

    def gallery(self, persona_id, limit=100):
        slug, entries = paths.slugify(persona_id), []
        for root in dict.fromkeys(paths.output_roots(self.settings)):  # as duas podem ser a mesma pasta
            base = root / slug
            if not slug or not base.is_dir():
                continue
            for file in base.iterdir():
                if file.suffix.lower() in (".png", ".mp4"):
                    entries.append((file.stat().st_mtime, base, file))
        out = []
        for _, base, file in sorted(entries, reverse=True, key=lambda e: e[0])[:limit]:
            try:
                meta = json.loads(file.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            out.append({"name": file.name, "video": file.suffix.lower() == ".mp4", "approved": meta.get("approved", False),
                        "seed": meta.get("seed"), "preset_tier": meta.get("preset_tier"), "dir": str(base)})
        return out

    def approve(self, persona_id, name, approved):
        file = self.resolve_output(persona_id, name)
        sidecar = file.with_suffix(".json")
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        meta["approved"] = bool(approved)
        sidecar.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        if approved:
            target = file.parent / "approved"
            target.mkdir(exist_ok=True)
            shutil.copy2(file, target / file.name)
        else:
            (file.parent / "approved" / file.name).unlink(missing_ok=True)
