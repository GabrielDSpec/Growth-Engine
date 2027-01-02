"""3D -> ComfyUI: img2img sobre o beauty, guiado por ControlNet Depth/Normal, com LoRAs e detailers da Trilha A."""

import random
import time
import uuid
from pathlib import Path

from local_modules.pixar_studio.core import paths
from local_modules.pixar_studio.core.comfy_client import ComfyError

TEMPLATE = "hybrid_controlnet_character.json"
DENOISE_RANGE = (0.25, 0.65)
NORMAL_NODES = ("normal_image", "normal_net", "normal_apply")


def _number(value, default, low, high):
    return max(low, min(high, float(default if value in (None, "") else value)))


class HybridPipeline:
    def __init__(self, studio, render3d):
        self.studio, self.render3d = studio, render3d
        self.settings, self.client = studio.settings, studio.client

    def _controlnet(self, wanted, available):
        """Nome exato na lista do ComfyUI, ou None. Lista indisponível: usa o configurado."""
        if not wanted:
            return None
        if available is None:
            return wanted
        known = {str(a).replace("\\", "/").lower(): a for a in available}
        return known.get(wanted.replace("\\", "/").lower())

    def run(self, request, progress=lambda done, total: None):
        if not self.client.online():
            raise ComfyError("ComfyUI offline. Use \"Render 3D Puro\" ou inicie o ComfyUI.")
        persona = self.studio.persona(request["persona_id"])
        family = request.get("model_family") or persona["model_family"]
        cfg = self.settings["hybrid"]
        nets = cfg.get("controlnet", {}).get(family)
        if not nets:
            raise ValueError(f"Sem ControlNet configurado para {family} (hybrid.controlnet em settings.json).")
        available = self.client.choices("ControlNetLoader", "control_net_name")
        depth_net = self._controlnet(nets.get("depth"), available)
        if not depth_net:
            raise ValueError(f"ControlNet Depth ausente no ComfyUI: {nets.get('depth')}")
        use_normal = request.get("use_normal", True)
        normal_net = self._controlnet(nets.get("normal"), available) if use_normal else None

        # o prompt passa pelas travas antes de gastar um render
        seed = int(request["seed"]) if request.get("seed") not in (None, "") else random.randrange(2**32)
        plan = self.studio.plan(request, seed)
        if use_normal and nets.get("normal") and not normal_net:
            plan["warnings"].append(f"ControlNet Normal ausente ({nets['normal']}); seguindo só com Depth.")
        render = self.render3d.render({**request, "seed": seed, "frames": 1})
        progress(1, 2)
        frame = render["frames"][0]
        passes = {k: Path(v) for k, v in frame["passes"].items()}
        values = {
            # o img2img mantém o enquadramento do render, não o do preset da família
            "width": frame["camera"]["width"], "height": frame["camera"]["height"],
            "beauty_image": self.client.upload(passes["beauty"]), "depth_image": self.client.upload(passes["depth"]),
            "normal_image": self.client.upload(passes["normal"]) if normal_net else "",
            "depth_net": depth_net, "normal_net": normal_net or "",
            "denoise": _number(request.get("denoise"), cfg.get("denoise", 0.45), *DENOISE_RANGE),
            "depth_strength": _number(request.get("depth_strength"), cfg.get("depth_strength", 0.7), 0.0, 2.0),
            "normal_strength": _number(request.get("normal_strength"), cfg.get("normal_strength", 0.4), 0.0, 2.0),
        }
        graph, meta = self.studio._graph(plan, request, template_name=TEMPLATE, extra_values=values)
        if not normal_net:
            for key in NORMAL_NODES:
                graph.pop(key)
            graph["sampler"]["inputs"].update(positive=["depth_apply", 0], negative=["depth_apply", 1])
        meta.update(source="hybrid", denoise=values["denoise"], passes=frame["passes"], render_dir=render["render_dir"],
                    character_model=request.get("character") or persona.get("character_model"))

        directory = paths.output_dir(self.settings, persona["id"])
        try:
            saved = self.studio._render(graph, meta, directory,
                                        f"{time.strftime('%Y%m%d_%H%M%S')}_hybrid_{uuid.uuid4().hex[:6]}")
        finally:
            try:
                self.client.free_vram()
            except ComfyError:
                pass  # não esconder o erro original da geração
        progress(2, 2)
        return {"files": [str(f) for f in saved], "seed": seed, "render_dir": render["render_dir"],
                "missing": meta["missing"], "warnings": sorted(set(meta["warnings"] + render["warnings"]))}
