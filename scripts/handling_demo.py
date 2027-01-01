"""Cena curta de manuseio (macaco cego com o tubo, cientista de jaleco, raposa e gato de quatro patas) pelo mesmo caminho do pipeline.

Palco bruto → contrato → trava (V1) → resolver de objetos → props do Remotion, sem voz nem música. Usada pelo benchmark
e pelas folhas de QA.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.video_factory import logic_gate  # noqa: E402
from core.video_factory.asset_resolver import prepare_places, prepare_props, write_credits  # noqa: E402
from core.video_factory.icon_resolver import icon_paths  # noqa: E402
from core.video_factory.remotion_renderer import build_remotion_props  # noqa: E402
from core.video_factory.stage_contract import normalize_stage  # noqa: E402
from core.video_factory.style_registry import UNIVERSAL_TEMPLATE_ID  # noqa: E402

NARRATIONS = (
    "O macaco cego segura o tubo de ensaio no laboratório.",
    "O cientista de jaleco anota no caderno enquanto a raposa e o gato observam.",
)
ACTORS = (
    {"id": "macaco", "role": "hero", "start_at": "center_left"},
    {"id": "cientista", "start_at": "center_right"},
    {"id": "raposa", "start_at": "right"},
    {"id": "gato", "start_at": "left"},
)
SUBMARINE = (
    "O macaco cego segura o tubo de ensaio dentro do submarino.",
    "O cientista de jaleco anota no caderno enquanto a raposa e o gato observam.",
)
PLACES = {"laboratorio": NARRATIONS, "submarino": SUBMARINE}
SCENE_SEC = 3.0


def demo_script(style_id: str, narrations=NARRATIONS, cast=ACTORS, shot: Dict[str, Any] = None) -> Dict[str, Any]:
    scenes: List[Dict[str, Any]] = []
    for index, narration in enumerate(narrations):
        raw = {
            "world": "room",
            "actors": [dict(a) for a in cast],
            "actions": [{"actor": a["id"], "do": a.get("do", "explain"), "at": 0.3} for a in cast],
            "camera": [shot or {"shot": "wide"}],
            "fx": [],
        }
        scenes.append({"id": f"cena_{index + 1}", "narration": narration, "visual_elements": {"stage": normalize_stage(raw, narration)}})
    return {"title": "Manuseio no laboratório", "template_type": UNIVERSAL_TEMPLATE_ID, "style_id": style_id, "scenes": scenes}


def demo_props(style_id: str, job_dir: str = "", **scene: Any) -> Dict[str, Any]:
    """Props prontas para o Remotion; com `job_dir`, grava também o `credits.txt` do que entrou."""
    script, report = logic_gate.run_gate(demo_script(style_id, **scene))
    if report["blocks"]:
        raise RuntimeError(logic_gate.describe(report["blocks"]))
    prepare_props(script["scenes"], style_id)
    prepare_places(script["scenes"], style_id)
    for scene in script["scenes"]:
        visual = scene["visual_elements"]
        stage = visual["stage"]
        names = [p["kind"] for p in stage.get("props") or []] + [a["prop_in_hand"] for a in stage["actors"] if a.get("prop_in_hand")]
        visual["icon_paths"] = icon_paths(names, visual.get("icon_paths"))
    if job_dir:
        write_credits(job_dir, script["scenes"])
    count = len(script["scenes"])
    total = SCENE_SEC * count
    timings = [{"start_sec": i * SCENE_SEC, "duration_sec": SCENE_SEC} for i in range(count)]
    tts = {"total_duration_sec": total, "scenes_timing": timings, "captions": []}
    return build_remotion_props({"nome": "QA", "slug": "qa"}, script, tts, "", video_format="short_9_16")
